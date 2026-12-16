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

import re
from collections.abc import Callable
from itertools import islice

import carb.eventdispatcher
import carb.settings
import omni.kit.commands
from omni.flux.utils.common import Event, EventSubscription, weak_callback
from omni.flux.utils.common.interactive_usd_notices import (
    AggregatedObjectsChangedNotice as _AggregatedObjectsChangedNotice,
)
from omni.flux.utils.common.interactive_usd_notices import ListenerSubscription as _ListenerSubscription
from omni.flux.utils.common.interactive_usd_notices import (
    register_objects_changed_listener as _register_objects_changed_listener,
)
from omni.flux.utils.common.prims import get_proto_from_prim
from omni.usd import StageEventType, get_context
from pxr import Sdf, Usd

__all__ = ["PrimNameCore"]


class PrimNameCore:
    """Manage USD prim nicknames, display preferences, and subscriptions.

    The core resolves prim paths on the stage of the USD context named `context_name`.
    """

    _NICKNAME_ATTRIBUTE = "nickname"
    _GLOBAL_SHOW_NICKNAMES_SETTING = "/exts/omni.flux.prim_name.core/display_nicknames"
    # The index at the end of a prim name, such as `_0` in `inst_<HASH>_0`.
    _NAME_INDEX = re.compile(r"_\d+$")
    # All cores share this event, so a global toggle on any core updates the cores of all USD contexts.
    _GLOBAL_DISPLAY_CHANGED = Event(copy=True)

    def __init__(self, context_name: str = ""):
        """Initialize the service for one USD context.

        Args:
            context_name: The name of the USD context that holds the stage.
        """
        self._context_name = context_name
        # All views share the override for a path.
        self._hidden_paths: set[str] = set()
        # A callback can rebuild fields, which changes the subscriptions.
        self._on_prim_name_changed = Event(copy=True)
        self._on_nickname_changed = Event(copy=True)
        self._listener: _ListenerSubscription | None = None
        self._stage_event_subscriptions: list[carb.eventdispatcher.ObserverGuard] = []
        # All USD contexts share the global preference, so each core follows the global toggles of the other cores.
        self._global_display_subscription = EventSubscription(
            self._GLOBAL_DISPLAY_CHANGED, weak_callback(self._on_global_display_changed)
        )

    def get_nickname(self, prim_path: Sdf.Path | str) -> str | None:
        """Return the nickname on the composition source, or None if it has no value."""
        prim = self._get_prim(prim_path)
        return self._read_nickname(get_proto_from_prim(prim)) if prim else None

    def has_nickname(self, prim_path: Sdf.Path | str) -> bool:
        """Return whether the composition source has a nonempty nickname. An empty override counts as no nickname."""
        return bool(self.get_nickname(prim_path))

    def set_nickname(self, prim_path: Sdf.Path | str, value: str, *, display_name: str | None = None) -> bool:
        """Write a valid nickname to the root layer with Undo support.

        Use `display_name` as the original name for validation if supplied. Otherwise, use the USD prim name.
        Reject blank values and values equal to the original name or the current composed nickname.

        Returns:
            True if the command succeeds and the root layer has the requested value. False if the prim does not
            exist, the edit is invalid or unchanged, or the command does not produce the requested root opinion.
        """
        prim = self._get_prim(prim_path)
        if not prim or not self._is_valid_nickname_edit(prim, value, display_name=display_name):
            return False
        source = get_proto_from_prim(prim)
        if value == self._read_nickname(source):
            return False
        return self._write_nickname(source, value)

    def clear_nickname(self, prim_path: Sdf.Path | str) -> bool:
        """Write an empty nickname to hide any nickname from a weaker layer.

        Returns:
            False if the prim has no composed nickname, the command fails, or the root layer has no empty override
            after the command. Otherwise, return True.
        """
        prim = self._get_prim(prim_path)
        if not prim:
            return False
        source = get_proto_from_prim(prim)
        return bool(self._read_nickname(source)) and self._write_nickname(source, "")

    def get_display_nickname(self, prim_path: Sdf.Path | str) -> str | None:
        """Return the nickname as a label shows it, or None. The display preferences do not apply.

        A prim that shows the nickname of a different source, such as an instance, keeps the index at the end of its
        own name after the nickname (`inst_<HASH>_0` gives `Nickname_0`).
        """
        prim = self._get_prim(prim_path)
        return (self._read_label_nickname(prim) or None) if prim else None

    def get_label(self, prim_path: Sdf.Path | str, prefix_depth: int = 0) -> str:
        """Return the visible prim name with up to `prefix_depth` ancestor names before it."""
        name = self.get_display_name(prim_path)
        if prefix_depth > 0 and (prefix := self.get_prefix(prim_path, prefix_depth)):
            return f"{prefix}/{name}"
        return name

    def get_display_name(
        self, prim_path: Sdf.Path | str, *, display_text_fn: Callable[[Sdf.Path], str] | None = None
    ) -> str:
        """Return the nickname if it is shown. Otherwise, return the fallback name. Return "" if the prim does not exist.

        Args:
            prim_path: Path of the prim.
            display_text_fn: Optional fallback name resolver. The default is the USD prim name.
        """
        prim = self._get_prim(prim_path)
        if not prim:
            return ""
        if self.is_nickname_shown(prim_path):
            nickname = self._read_label_nickname(prim)
            if nickname:
                return nickname
        return display_text_fn(prim.GetPath()) if display_text_fn is not None else prim.GetName()

    def get_prefix(self, prim_path: Sdf.Path | str, prefix_depth: int = 1) -> str:
        """Return the display names of up to `prefix_depth` ancestors, nearest last, joined with `/`.

        The prefix stops at the root. A depth of zero or less gives "". A missing ancestor shows its path name.
        """
        return "/".join(
            self.get_display_name(path) or path.name
            for path in reversed(self.get_prefix_paths(prim_path, prefix_depth))
        )

    @staticmethod
    def get_prefix_paths(prim_path: Sdf.Path | str, prefix_depth: int = 1) -> list[Sdf.Path]:
        """Return up to `prefix_depth` ancestor paths of the prim, nearest first. The list stops at the root.

        A depth of zero or less gives no paths.
        """
        if prefix_depth <= 0:
            return []
        # The ancestor range is lazy, so `islice` stops after `prefix_depth` parents. The inner `islice` skips the prim,
        # so that the stop is `prefix_depth`, which `islice` accepts up to `sys.maxsize`.
        return list(islice(islice(Sdf.Path(prim_path).GetAncestorsRange(), 1, None), prefix_depth))

    def is_nickname_shown(self, prim_path: Sdf.Path | str) -> bool:
        """Return whether the global preference and path override allow a nickname."""
        return self.is_global_display_on() and str(prim_path) not in self._hidden_paths

    @classmethod
    def is_global_display_on(cls) -> bool:
        """Return whether the global preference allows nicknames."""
        value = carb.settings.get_settings().get(cls._GLOBAL_SHOW_NICKNAMES_SETTING)
        return True if value is None else bool(value)

    def toggle_local(self, *prim_paths: Sdf.Path | str) -> None:
        """Show the group if any path hides its nickname. Otherwise hide the group."""
        if not prim_paths or not self.is_global_display_on():
            return
        paths = {str(path) for path in prim_paths}
        if self._hidden_paths.isdisjoint(paths):
            self._hidden_paths.update(paths)
        else:
            paths.intersection_update(self._hidden_paths)
            self._hidden_paths.difference_update(paths)
        self._on_prim_name_changed(frozenset(paths), False)

    def toggle_global(self) -> None:
        """Invert the global display preference, and clear the local overrides of every core."""
        carb.settings.get_settings().set_bool(self._GLOBAL_SHOW_NICKNAMES_SETTING, not self.is_global_display_on())
        self._GLOBAL_DISPLAY_CHANGED()

    def _on_global_display_changed(self) -> None:
        """Clear the local overrides and update every view of this core."""
        self._hidden_paths.clear()
        self._on_prim_name_changed(None, False)

    def request_edit(self, prim_path: Sdf.Path | str) -> None:
        """Ask the visible fields for the path to open their editor."""
        self._on_prim_name_changed(frozenset((str(prim_path),)), True)

    def subscribe_prim_name_changed(self, callback: Callable[[frozenset[str] | None, bool], None]) -> EventSubscription:
        """Send updates and edit requests to the callback while the caller keeps the subscription.

        The callback receives the affected prim paths, or None if every path is affected, and True for an edit request
        or False for an update.
        """
        self._listen_to_stage()
        return EventSubscription(self._on_prim_name_changed, callback)

    def subscribe_nickname_changed(self, callback: Callable[[], None]) -> EventSubscription:
        """Call the callback when a USD edit changes a stored nickname, while the caller keeps the subscription.

        Display preference changes and edit requests do not call it.
        """
        self._listen_to_stage()
        return EventSubscription(self._on_nickname_changed, callback)

    def destroy(self) -> None:
        """Release stage observers, detach the subscriber event, and clear local overrides."""
        self._global_display_subscription = None
        self._stage_event_subscriptions.clear()
        self._revoke_listener()
        self._hidden_paths.clear()
        # Existing subscriptions still need to remove their callbacks from the old event.
        self._on_prim_name_changed = Event(copy=True)
        self._on_nickname_changed = Event(copy=True)

    def _listen_to_stage(self) -> None:
        """Follow the stages of the configured USD context and listen to nickname changes, if the context exists."""
        if self._stage_event_subscriptions:
            return
        context = get_context(self._context_name)
        if not context:
            return
        dispatcher = carb.eventdispatcher.get_eventdispatcher()
        self._stage_event_subscriptions = [
            dispatcher.observe_event(
                event_name=context.stage_event_name(StageEventType.OPENED),
                on_event=self._on_stage_opened,
                observer_name="omni.flux.prim_name.core:PrimNameCore._on_stage_opened",
            ),
            dispatcher.observe_event(
                event_name=context.stage_event_name(StageEventType.CLOSING),
                on_event=self._on_stage_closing,
                observer_name="omni.flux.prim_name.core:PrimNameCore._on_stage_closing",
            ),
        ]
        self._register_listener()

    def _on_stage_opened(self, _event: carb.eventdispatcher.Event) -> None:
        """Listen to the new stage before all subscribers refresh their labels."""
        self._register_listener()
        self._on_prim_name_changed(None, False)

    def _on_stage_closing(self, _event: carb.eventdispatcher.Event) -> None:
        """Revoke the stage listener and send a refresh to all subscribers."""
        self._revoke_listener()
        self._on_prim_name_changed(None, False)

    def _register_listener(self) -> None:
        """Listen to nickname changes on the current stage of the configured USD context, if both exist."""
        self._revoke_listener()
        stage = self.get_stage()
        if stage:
            self._listener = _register_objects_changed_listener(stage, self._on_objects_changed)

    def _revoke_listener(self) -> None:
        """Release this core's subscription to USD object notices."""
        if self._listener is not None:
            self._listener.revoke()
        self._listener = None

    def get_stage(self) -> Usd.Stage | None:
        """Return the current stage of the configured USD context if it exists."""
        context = get_context(self._context_name)
        return context.get_stage() if context else None

    def _get_prim(self, prim_path: Sdf.Path | str) -> Usd.Prim | None:
        """Return the prim at the path on the current stage of the configured USD context, if both exist."""
        stage = self.get_stage()
        return stage.GetPrimAtPath(prim_path) if stage else None

    @classmethod
    def _read_nickname(cls, source: Usd.Prim) -> str | None:
        """Read the composed nickname from the resolved source prim."""
        attribute = source.GetAttribute(cls._NICKNAME_ATTRIBUTE)
        if attribute.IsValid() and attribute.HasValue():
            value = attribute.Get()
            return str(value) if value is not None else None
        return None

    @classmethod
    def _read_label_nickname(cls, prim: Usd.Prim) -> str | None:
        """Read the source nickname for a label.

        A prim that shows the nickname of a different source keeps the index at the end of its own name, so that
        instances of one source stay different (`inst_<HASH>_0` shows `Nickname_0`).
        """
        source = get_proto_from_prim(prim)
        nickname = cls._read_nickname(source)
        index = cls._NAME_INDEX.search(prim.GetName()) if nickname and source != prim else None
        return nickname + index.group() if index else nickname

    def _on_objects_changed(
        self, notice: Usd.Notice.ObjectsChanged | _AggregatedObjectsChangedNotice, _stage: Usd.Stage
    ) -> None:
        """Refresh all labels when a live or deferred notice includes the nickname property."""
        # Instances show the nickname of their source prim, so a change can affect any displayed path.
        for paths in (notice.GetResyncedPaths(), notice.GetChangedInfoOnlyPaths()):
            if any(path.IsPropertyPath() and path.name == self._NICKNAME_ATTRIBUTE for path in paths):
                self._on_nickname_changed()
                self._on_prim_name_changed(None, False)
                return

    @staticmethod
    def _is_valid_nickname_edit(prim: Usd.Prim, value: str, *, display_name: str | None = None) -> bool:
        """Accept a nonblank nickname that differs from the original display name."""
        return bool(value.strip()) and value != (prim.GetName() if display_name is None else display_name)

    def _write_nickname(self, source: Usd.Prim, value: str) -> bool:
        """Author the nickname on the composition source in the root layer."""
        root_layer = source.GetStage().GetRootLayer()
        path = source.GetPath().AppendProperty(self._NICKNAME_ATTRIBUTE)
        # The command captures the root-layer opinion for Undo, not the composed value.
        success, _ = omni.kit.commands.execute(
            "ChangeProperty",
            prop_path=str(path),
            value=value,
            prev=None,
            target_layer=root_layer,
            usd_context_name=self._context_name,
            type_to_create_if_not_exist=Sdf.ValueTypeNames.String,
            is_custom=True,
        )
        if not success:
            return False
        opinion = root_layer.GetAttributeAtPath(path)
        return bool(opinion and opinion.default == value)
