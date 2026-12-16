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

from __future__ import annotations

__all__ = ["PrimRenameNameActionWidgetPlugin"]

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


class PrimRenameNameActionWidgetPlugin(_StageManagerStateWidgetPlugin, _StageManagerMenuMixin):
    """Action to rename prim name"""

    def build_icon_ui(self, model: StageManagerTreeModel, item: StageManagerTreeItem, level: int, expanded: bool):
        # NOTE: we build an empty widget here
        ui.Spacer(height=0, width=0)

    @classmethod
    def _get_menu_items(cls):
        nickname_icon_path = _get_icons("nickname")
        plus_icon_path = _get_icons("add")
        minus_icon_path = _get_icons("subtract")

        return [
            (
                {
                    "name": {
                        _MenuItem.PRIM_NICENAME.value: [
                            {
                                "name": _MenuItem.RENAME_PRIM_NICENAME.value,
                                "glyph": plus_icon_path,
                                "onclick_fn": cls._change_prim_nickname,
                                "show_fn": cls._can_rename_prim_name,
                                # Enable if the prim is not a top level prim
                                "enabled_fn": cls._can_rename_prim_name,
                            },
                            {
                                "name": _MenuItem.REMOVE_PRIM_NICENAME.value,
                                "glyph": minus_icon_path,
                                "onclick_fn": cls._remove_prim_nickname,
                                "show_fn": cls._can_rename_prim_name,
                                # Enable if a prim nickname exists only
                                "enabled_fn": cls._has_prim_nickname,
                            },
                        ],
                    },
                    "glyph": nickname_icon_path,
                    "appear_after": _MenuItem.ASSIGN_CATEGORY.value,
                },
                _MenuGroup.SELECTED_PRIMS.value,
                "",
            )
        ]

    @classmethod
    def _can_rename_prim_name(cls, payload: dict):
        item = payload["item"]
        if isinstance(item, _VirtualGroupsItem) and item.is_virtual:
            return False

        return item.is_prim_editable(item.data)

    @classmethod
    def _remove_prim_nickname(cls, payload: dict):
        _get_prim_name_core_instance().clear_nickname(payload["item"].data.GetPath())

    @classmethod
    def _has_prim_nickname(cls, payload: dict) -> bool:
        prim = payload["item"].data
        return bool(prim) and _get_prim_name_core_instance().has_nickname(prim.GetPath())

    @classmethod
    def _change_prim_nickname(cls, payload: dict):
        """Request an edit for the prim on the clicked row."""
        if "item" not in payload:
            return
        item = payload["item"]
        if item.data:
            _get_prim_name_core_instance().request_edit(item.data.GetPath())
