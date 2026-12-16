"""
* SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
* SPDX-License-Identifier: Apache-2.0
*
* Licensed under the Apache License, Version 2.0 (the "License");
* you may not use this file except in compliance with the License.
* You may obtain a copy of the License at
*
* https://www.apache.org/licenses/LICENSE-2.0
*
* Unless required by applicable law or agreed to in writing, software
* distributed under the License is distributed on an "AS IS" BASIS,
* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
* See the License for the specific language governing permissions and
* limitations under the License.
"""

from __future__ import annotations

from collections.abc import Callable

import omni.ui as ui
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.utils.common import weak_callback
from pxr import Sdf, Usd

__all__ = ["UsdPrimNameField"]


class UsdPrimNameField(ui.Frame):
    """Show a prim name with inline nickname editing."""

    _LEFT_MOUSE_BUTTON = 0
    _ROW_HEIGHT = ui.Pixel(24)
    _LABEL_TOP_PADDING = ui.Pixel(4)
    _INDICATOR_GAP = ui.Pixel(2)
    _INDICATOR_WIDTH = ui.Pixel(12)
    _INDICATOR_TOP_PADDING = ui.Pixel(6)
    _INDICATOR_BOTTOM_PADDING = ui.Pixel(4)
    _INDICATOR_SPACING = ui.Pixel(4)
    _PREFIX_SPACING = ui.Pixel(4)

    def __init__(
        self,
        prim_path: Sdf.Path | str,
        display_text_fn: Callable[[Sdf.Path], str] | None = None,
        context_name: str = "",
        prefix_depth: int = 0,
        horizontal_clipping: bool = True,
        **kwargs,
    ):
        """Create a name field for a prim.

        Args:
            prim_path: Path of the prim that the field represents.
            display_text_fn: Optional fallback name resolver. The default is the USD prim name.
            context_name: The name of the USD context that holds the stage of the prim.
            prefix_depth: The number of ancestor names before the prim name, such as 1 for `mesh_AAA/mesh`. The prefix
                stops at the root. The default 0 shows no prefix.
            horizontal_clipping: Clip the frame at the width of its parent, so that a long name can elide.
            **kwargs: Other frame arguments. The name label and the editor use the identifier of the frame. Set
                enabled to False to prevent editing.
        """
        self._prim_path = Sdf.Path(prim_path)
        self._prim_path_string = str(self._prim_path)
        self._core = _get_prim_name_core_instance(context_name)
        self._display_text_fn = display_text_fn
        self._prefix_depth = prefix_depth
        # The field also redraws when the nickname of one of these prefix prims changes.
        self._prefix_paths = frozenset(str(path) for path in self._core.get_prefix_paths(self._prim_path, prefix_depth))
        self._is_editing = False
        # The stage and nickname at the start of an edit. A change to either cancels the edit. Each exit from edit mode
        # clears it.
        self._edit_source: tuple[Usd.Stage | None, str | None] | None = None
        self._indicator: ui.Widget | None = None
        self._name_stack: ui.HStack | None = None
        self._name_label: ui.Label | None = None
        self._prefix_label: ui.Label | None = None
        # The widths of the name and prefix texts without elision.
        self._name_text_width = 0.0
        self._prefix_text_width = 0.0
        # What the last build drew. A broadcast skips the rebuild if it is the same. See `_get_drawn_state()`.
        self._drawn_state: tuple[str, bool, str, bool, str | None] | None = None

        # The native frame retains this callback until it discards the cell.
        super().__init__(build_fn=self._build_ui, horizontal_clipping=horizontal_clipping, **kwargs)
        self.set_computed_content_size_changed_fn(weak_callback(self._fit_labels))

        # The core holds the callback while the subscription exists. A weak callback lets the field be released.
        self._subscription = self._core.subscribe_prim_name_changed(weak_callback(self._on_prim_name_changed))

    @property
    def prim_path(self) -> Sdf.Path:
        """Return the path of the prim that this field represents."""
        return self._prim_path

    def _get_indicator_tooltip(self, name: str, nickname: str | None, uses_nickname: bool) -> str | None:
        """Return the nickname status text for the drawn name, or None if the prim has no nickname."""
        if not nickname:
            return None
        if uses_nickname:
            return f'Nickname shown: "{name}". Click the dot to show the prim name "{self._get_prim_name()}".'
        if not self._core.is_global_display_on():
            return "Nicknames are hidden for all prims."
        return f'Prim name shown: "{name}". Click the dot to show the nickname "{nickname}".'

    def _get_prim_name(self) -> str:
        """Return the fallback name of the prim: the `display_text_fn` result or the USD prim name."""
        return self._display_text_fn(self._prim_path) if self._display_text_fn is not None else self._prim_path.name

    def destroy(self) -> None:
        """Release the nickname subscription and UI callbacks."""
        self._stop_editing()
        self._subscription = None
        self._indicator = None
        self._name_stack = None
        self._name_label = None
        self._prefix_label = None
        super().destroy()

    def _on_prim_name_changed(self, prim_paths: frozenset[str] | None, edit: bool) -> None:
        """Update the field if the name or the prefix changes."""
        if prim_paths is None:
            if self._is_editing and not self._is_edit_source_current():
                self._stop_editing()
                self._drawn_state = None
            if self._drawn_state != self._get_drawn_state():
                self._on_nickname_event(edit=False)
        elif self._prim_path_string in prim_paths:
            self._on_nickname_event(edit)
        elif not edit and not self._prefix_paths.isdisjoint(prim_paths):
            self._on_nickname_event(edit=False)

    def _get_drawn_state(self) -> tuple[str, bool, str, bool, str | None]:
        """Return what the field draws.

        The tuple holds the prefix, whether the prefix shows a nickname, the name, whether the name is the nickname,
        and the indicator tooltip, or None if the prim has no nickname.
        """
        core = self._core
        nickname = core.get_display_nickname(self._prim_path)
        name = core.get_display_name(self._prim_path, display_text_fn=self._display_text_fn)
        uses_nickname = bool(nickname) and core.is_nickname_shown(self._prim_path)
        return (
            core.get_prefix(self._prim_path, self._prefix_depth),
            any(core.is_nickname_shown(path) and core.has_nickname(path) for path in self._prefix_paths),
            name,
            uses_nickname,
            self._get_indicator_tooltip(name, nickname, uses_nickname),
        )

    def _get_edit_source(self) -> tuple[Usd.Stage | None, str | None]:
        """Return the current stage and the stored nickname of the prim."""
        return self._core.get_stage(), self._core.get_nickname(self._prim_path)

    def _is_edit_source_current(self) -> bool:
        """Return whether the prim exists and the stage and stored nickname are the same as at the edit start."""
        stage, nickname = self._get_edit_source()
        edit_stage, edit_nickname = self._edit_source or (None, None)
        return (
            stage is not None
            and stage == edit_stage
            and nickname == edit_nickname
            and bool(stage.GetPrimAtPath(self._prim_path))
        )

    def _stop_editing(self) -> None:
        """Leave edit mode and clear the recorded edit source."""
        self._is_editing = False
        self._edit_source = None

    def _on_nickname_event(self, edit: bool) -> None:
        """Rebuild the field or open the editor if no edit is active."""
        if self._subscription is None or self._is_editing:
            return
        if edit:
            if not self.enabled:
                return
            self._is_editing = True
            self._edit_source = self._get_edit_source()
        self.rebuild()

    def _build_ui(self) -> None:
        """Build the label or its inline editor."""
        self._drawn_state = self._get_drawn_state()
        prefix, prefix_uses_nickname, name, uses_nickname, tooltip = self._drawn_state
        self._indicator = None
        self._name_label = None
        self._prefix_label = None
        # The editor fills the field. The label row has the width of its content, so that the dot follows the text.
        self._name_stack = ui.HStack(width=ui.Fraction(1) if self._is_editing else 0)
        with self._name_stack:
            if prefix:
                prefix_style = "PrimNamePrefixWithNickname" if prefix_uses_nickname else "PrimNamePrefix"
                self._prefix_label = ui.Label(prefix, name=prefix_style, width=0, elided_text=False)
                self._prefix_label.set_computed_content_size_changed_fn(weak_callback(self._fit_labels))
                ui.Spacer(width=self._PREFIX_SPACING)
                ui.Label("/", name="PrimNamePrefix", width=0)
                ui.Spacer(width=self._PREFIX_SPACING)
            if self._is_editing:
                field = ui.StringField(name="PrimNameEditor", identifier=self.identifier)
                # Edit the stored nickname, not the label, which can end with an instance index.
                field.model.set_value(self._core.get_nickname(self._prim_path) if uses_nickname else name)
                field.model.add_end_edit_fn(weak_callback(self._on_end_edit))
                field.focus_keyboard()
            else:
                self._build_label(name, uses_nickname, tooltip)

    def _build_label(self, name: str, uses_nickname: bool, tooltip: str | None) -> None:
        """Build the name label and, if the prim has a nickname, its indicator with the tooltip."""
        editable = self.enabled
        with ui.VStack(height=self._ROW_HEIGHT, width=0):
            ui.Spacer(height=self._LABEL_TOP_PADDING)
            name_label = ui.Label(
                name,
                name="PrimNameWithNickname" if uses_nickname else "PrimName",
                identifier=self.identifier,
                width=0,
                elided_text=False,
                tooltip=self._prim_path_string,
                mouse_double_clicked_fn=weak_callback(self._on_double_click) if editable else None,
            )
            name_label.set_computed_content_size_changed_fn(weak_callback(self._fit_labels))
            self._name_label = name_label
            ui.Spacer()
        if tooltip is None:
            return

        ui.Spacer(width=self._INDICATOR_GAP)
        self._indicator = ui.VStack(
            height=self._ROW_HEIGHT,
            width=self._INDICATOR_WIDTH,
            spacing=self._INDICATOR_SPACING,
            identifier="prim_nickname_indicator",
            tooltip=tooltip,
            mouse_released_fn=weak_callback(self._on_indicator_release),
        )
        with self._indicator:
            ui.Spacer(height=self._INDICATOR_TOP_PADDING)
            ui.Circle(
                radius=1,
                name="PrimNicknameIndicatorActive" if uses_nickname else "PrimNicknameIndicatorInactive",
                identifier="has_nickname_state_widget_image",
            )
            ui.Spacer(height=self._INDICATOR_BOTTOM_PADDING)
        ui.Spacer()

    def _fit_labels(self) -> None:
        """Elide the prefix, then the name, if the field is too narrow, so that the indicator stays visible."""
        label = self._name_label
        if label is None or self._name_stack is None:
            return
        prefix = self._prefix_label
        # A label without elision and with a width of 0 has the width of its text.
        if not label.elided_text:
            self._name_text_width = label.computed_width
        prefix_width = 0.0
        if prefix is not None:
            if not prefix.elided_text:
                self._prefix_text_width = prefix.computed_width
            prefix_width = prefix.computed_width
        # The width that is left for the texts after the separators and the indicator.
        available_width = self.computed_width - (self._name_stack.computed_width - label.computed_width - prefix_width)
        name_width = min(self._name_text_width, available_width)
        self._set_label_width(label, self._name_text_width, name_width)
        if prefix is not None:
            self._set_label_width(prefix, self._prefix_text_width, available_width - name_width)

    @staticmethod
    def _set_label_width(label: ui.Label, text_width: float, available_width: float) -> None:
        """Elide the label to the available width, or show its full text if it fits."""
        elide = text_width > available_width
        width = max(available_width, 1) if elide else 0
        if label.elided_text != elide or label.width.value != width:
            label.elided_text = elide
            label.width = ui.Pixel(width)

    def _on_indicator_release(self, _x: float, _y: float, button: int, _modifiers: int) -> None:
        """Toggle the nickname on a left click."""
        if button == self._LEFT_MOUSE_BUTTON:
            self._core.toggle_local(self._prim_path)

    def _on_double_click(self, _x: float, _y: float, button: int, _modifiers: int) -> None:
        """Open the editor on a left double-click."""
        if button == self._LEFT_MOUSE_BUTTON:
            self._on_nickname_event(edit=True)

    def _on_end_edit(self, model: ui.AbstractValueModel) -> None:
        """Save the nickname and return to the label."""
        if not self._is_editing:
            return
        is_source_current = self._is_edit_source_current()
        self._stop_editing()
        try:
            if is_source_current:
                display_name = self._get_prim_name() if self._display_text_fn is not None else None
                self._core.set_nickname(self._prim_path, model.get_value_as_string(), display_name=display_name)
        finally:
            self.rebuild()
