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

import omni.kit.commands
import omni.usd
from lightspeed.common.constants import LSS_NICKNAME as _LSS_NICKNAME
from omni import ui
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.stage_manager.factory.plugins import StageManagerMenuMixin as _StageManagerMenuMixin
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsItem as _VirtualGroupsItem
from omni.flux.stage_manager.plugin.widget.usd.base import (
    StageManagerStateWidgetPlugin as _StageManagerStateWidgetPlugin,
)
from omni.flux.utils.common.menus import MenuGroup as _MenuGroup
from omni.flux.utils.common.menus import MenuItem as _MenuItem
from omni.flux.utils.common.prims import get_proto_from_prim
from omni.flux.utils.widget.resources import get_icons as _get_icons
from pxr import Usd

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
        """Remove the resolved source prim's project-layer nickname with undo support."""
        context = omni.usd.get_context(payload["context_name"])
        stage = context.get_stage()
        if not stage:
            return

        if "item" in payload and payload["item"].data:
            path = payload["item"].data.GetPath()
            prim = stage.GetPrimAtPath(path)
        else:
            path = str(payload["selected_paths"][0])
            prim = stage.GetPrimAtPath(path)
        if not prim or not prim.IsValid():
            return

        prim = get_proto_from_prim(prim)
        root_layer = stage.GetRootLayer()
        prop_path = prim.GetPath().AppendProperty(_LSS_NICKNAME)
        if not root_layer.GetPropertyAtPath(prop_path):
            return
        with Usd.EditContext(stage, root_layer):
            omni.kit.commands.execute(
                "RemoveProperty",
                prop_path=prop_path,
                usd_context_name=payload["context_name"],
                remove_from_layers=[root_layer],
            )

    @classmethod
    def _has_prim_nickname(cls, payload: dict) -> bool:
        """Return whether the resolved source has a removable project-layer nickname."""
        context = omni.usd.get_context(payload["context_name"])
        stage = context.get_stage()
        if not stage:
            return False

        if "item" in payload and payload["item"].data:
            path = payload["item"].data.GetPath()
        else:
            path = str(payload["selected_paths"][0])
        prim = stage.GetPrimAtPath(path)

        if not prim or not prim.IsValid():
            return False
        prim = get_proto_from_prim(prim)
        prop_path = prim.GetPath().AppendProperty(_LSS_NICKNAME)
        return bool(stage.GetRootLayer().GetPropertyAtPath(prop_path))

    @classmethod
    def _change_prim_nickname(cls, payload: dict):
        """Request an edit for the prim on the clicked row."""
        if "item" not in payload:
            return
        item = payload["item"]
        if item.data:
            _get_prim_name_core_instance().request_edit(item.data.GetPath())
