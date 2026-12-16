"""
* SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

import threading

from lightspeed.common.constants import HIDDEN_REMIX_CATEGORIES as _HIDDEN_REMIX_CATEGORIES
from lightspeed.trex.schemas.categories import REMIX_CATEGORIES_DISPLAY_NAMES as _REMIX_CATEGORIES_DISPLAY_NAMES
from omni.flux.stage_manager.factory import StageManagerItem as _StageManagerItem
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsDelegate as _VirtualGroupsDelegate
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsItem as _VirtualGroupsItem
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsModel as _VirtualGroupsModel
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsTreePlugin as _VirtualGroupsTreePlugin
from pxr import Usd
from pydantic import Field


class CategoryGroupsItem(_VirtualGroupsItem):
    """
    Create a Category Group Item

    Args:
        display_name: The name to display in the Tree
        data: The USD Prim this item represents
        tooltip: The tooltip to display when hovering an item in the TreeView
        category: The name of the category this item represents
    """

    def __init__(
        self,
        display_name: str,
        data: Usd.Prim | None,
        tooltip: str = None,
        category: str = None,
    ):
        super().__init__(display_name, data, tooltip=tooltip)

        self._category = category

    @property
    def default_attr(self) -> dict[str, None]:
        default_attr = super().default_attr
        default_attr.update(
            {
                "_category": None,
            }
        )
        return default_attr

    @property
    def icon(self):
        if not self.is_virtual:
            return None
        if _REMIX_CATEGORIES_DISPLAY_NAMES.get(self._category) in _HIDDEN_REMIX_CATEGORIES:
            return "CategoriesHidden"
        return "CategoriesShown"


class CategoryGroupsModel(_VirtualGroupsModel):
    """Build a virtual category hierarchy from prepared item state."""

    requires_context_ancestors = False

    @property
    def default_attr(self) -> dict[str, None]:
        return super().default_attr

    def _build_item(
        self,
        display_name: str,
        data: Usd.Prim | None,
        tooltip: str = "",
        category: str | None = None,
    ):
        return CategoryGroupsItem(display_name, data, tooltip=tooltip, category=category)

    def _build_items(
        self,
        items: list[_StageManagerItem],
        cancel_event: threading.Event,
    ) -> list[CategoryGroupsItem] | None:
        """Build category groups from required refresh-prepared item state.

        Args:
            items: Context-filtered items with prepared category memberships and relative stage names.
            cancel_event: Event that stops construction and discards the partial tree.

        Returns:
            Category group items, or None when cancellation occurs.
        """
        if cancel_event.is_set():
            return None

        groups: dict[str, CategoryGroupsItem] = {}
        for item in items:
            if cancel_event.is_set():
                return None
            path = str(item.data.GetPath())
            name, parent_name = item.relative_unique_stage_name
            for attr_name in item.prepared_group_memberships:
                if cancel_event.is_set():
                    return None
                if attr_name not in groups:
                    display_name = _REMIX_CATEGORIES_DISPLAY_NAMES[attr_name]
                    groups[attr_name] = self._build_item(
                        display_name, None, tooltip=f"{display_name} Group", category=attr_name
                    )

                tree_item = self._build_item(name, item.data, tooltip=path)
                if parent_name:
                    tree_item.prefix_depth = 1
                tree_item.path = path
                tree_item.parent = groups[attr_name]

        if cancel_event.is_set():
            return None
        root_items = list(groups.values())
        self.sort_items(root_items)

        return root_items


class CategoryGroupsDelegate(_VirtualGroupsDelegate):
    @property
    def default_attr(self) -> dict[str, None]:
        return super().default_attr


class CategoryGroupsTreePlugin(_VirtualGroupsTreePlugin):
    """
    A flat list of prims that can be grouped using virtual groups
    """

    model: CategoryGroupsModel = Field(default=None, exclude=True)
    delegate: CategoryGroupsDelegate = Field(default=None, exclude=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.model = CategoryGroupsModel()
        self.delegate = CategoryGroupsDelegate()
