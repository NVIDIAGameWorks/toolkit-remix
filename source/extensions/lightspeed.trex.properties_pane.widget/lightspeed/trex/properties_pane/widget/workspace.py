"""
* SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

from lightspeed.common.constants import WindowNames as _WindowNames
from lightspeed.trex.utils.widget.quicklayout import subscribe_layout_loaded as _subscribe_layout_loaded
from lightspeed.trex.utils.widget.workspace import WorkspaceWindowBase as _WorkspaceWindowBase
from omni import ui

from .setup_ui import AssetReplacementsPane as _AssetReplacementsPane


class PropertiesWindow(_WorkspaceWindowBase):
    """Global "Properties" pane window manager"""

    def __init__(self, *args, **kwargs):
        """Initialize Editor and follow layout restoration.

        Args:
            args: Positional arguments forwarded to the workspace base.
            kwargs: Keyword arguments forwarded to the workspace base.
        """
        super().__init__(*args, **kwargs)
        self.__layout_sub = _subscribe_layout_loaded(self.__on_editor_displayed)

    def _create_window(self):
        """Create Editor and reveal its working layer on dock-tab return."""
        window = super()._create_window()
        window.set_selected_in_dock_changed_fn(self.__on_editor_displayed)
        return window

    def __on_editor_displayed(self, *_args):
        if (
            self._window
            and self._window.visible
            and (not self._window.docked or self._window.selected_in_dock)
            and self._content
            and not self._content.destroyed
        ):
            self._content.update_layer_manager_visibility()

    def cleanup(self):
        """Release the Editor-specific layout and dock-tab callbacks."""
        self.__layout_sub = None
        if self._window:
            self._window.set_selected_in_dock_changed_fn(None)
        super().cleanup()

    @property
    def title(self) -> str:
        return _WindowNames.PROPERTIES

    def menu_path(self) -> str | None:
        return f"Editor/{self.title}"

    @property
    def flags(self) -> int:
        return ui.WINDOW_FLAGS_NO_SCROLLBAR | ui.WINDOW_FLAGS_NO_SCROLL_WITH_MOUSE

    def _create_window_ui(self):
        return _AssetReplacementsPane(self._usd_context_name)
