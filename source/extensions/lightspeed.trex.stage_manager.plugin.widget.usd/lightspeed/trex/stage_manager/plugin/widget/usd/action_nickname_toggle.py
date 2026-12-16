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

__all__ = ["NicknameToggleActionWidgetPlugin"]

from typing import TYPE_CHECKING

from omni import ui
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.stage_manager.factory.plugins import StageManagerMenuMixin as _StageManagerMenuMixin
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsItem as _VirtualGroupsItem
from omni.flux.stage_manager.plugin.widget.usd.base import (
    StageManagerStateWidgetPlugin as _StageManagerStateWidgetPlugin,
)
from omni.flux.utils.common.menus import MenuGroup as _MenuGroup
from omni.flux.utils.common.menus import MenuItem as _MenuItem
from omni.flux.utils.widget.resources import get_icons as _get_icons

if TYPE_CHECKING:
    from omni.flux.stage_manager.factory.plugins.tree_plugin import StageManagerTreeItem, StageManagerTreeModel


class NicknameToggleActionWidgetPlugin(_StageManagerStateWidgetPlugin, _StageManagerMenuMixin):
    """Toggle all nicknames from the overview button or one nickname from the context menu."""

    def build_icon_ui(self, model: StageManagerTreeModel, item: StageManagerTreeItem, level: int, expanded: bool):
        """Leave the row icon slot empty."""

    def build_overview_ui(self, model: StageManagerTreeModel):
        """Build the global nickname button in the bottom bar, under the column."""
        with ui.HStack():
            ui.Image(
                "",
                width=self._icon_size,
                height=self._icon_size,
                name="Nickname",
                tooltip="Toggle the nickname of all prims in the stage",
                mouse_released_fn=self._toggle_global_nicknames,
            )

    @classmethod
    def _get_menu_items(cls):
        nickname_icon = _get_icons("nickname")
        return [
            (
                {
                    "name": {
                        _MenuItem.PRIM_NICENAME.value: [
                            {
                                "name": _MenuItem.TOGGLE_NICKNAME.value,
                                "glyph": nickname_icon,
                                "appear_after": _MenuItem.FOCUS_IN_VIEWPORT.value,
                                "onclick_fn": cls._on_menu_toggle_nickname,
                                "show_fn": cls._on_menu_toggle_nickname_show_fn,
                            },
                            {
                                "name": _MenuItem.DYNAMIC_SPLITTER.value,
                            },
                        ],
                    },
                    "glyph": nickname_icon,
                    "appear_after": _MenuItem.FOCUS_IN_VIEWPORT.value,
                },
                _MenuGroup.SELECTED_PRIMS.value,
                "",
            )
        ]

    @staticmethod
    def _toggle_global_nicknames(_x: int, _y: int, button: int, _modifiers: int):
        """Toggle all nicknames on left-button release over the overview button."""
        if button == 0:
            _get_prim_name_core_instance().toggle_global()

    @classmethod
    def _on_menu_toggle_nickname(cls, payload: dict):
        """Toggle the context-menu row."""
        model, item = payload["model"], payload["item"]
        if model and item.data:
            _get_prim_name_core_instance().toggle_local(item.data.GetPath())

    @staticmethod
    def _on_menu_toggle_nickname_show_fn(payload: dict):
        """Show the action for prim rows that have a nickname."""
        if not payload["model"]:
            return False

        item = payload["item"]
        if isinstance(item, _VirtualGroupsItem) and item.is_virtual:
            return False

        return bool(item.data) and _get_prim_name_core_instance().has_nickname(item.data.GetPath())
