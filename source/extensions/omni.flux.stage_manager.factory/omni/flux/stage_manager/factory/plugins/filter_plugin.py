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

import abc
from collections.abc import Callable
from enum import Enum
from threading import Event as _ThreadEvent
from typing import TYPE_CHECKING, Generic, TypeVar

from omni.flux.utils.common import Event as _Event
from omni.flux.utils.common import EventSubscription as _EventSubscription
from pydantic import Field, PrivateAttr

from ..items import StageManagerItem as _StageManagerItem
from .base import StageManagerUIPluginBase as _StageManagerUIPluginBase

if TYPE_CHECKING:
    from .tree_plugin import StageManagerTreeItem as _StageManagerTreeItem

__all__ = ["FilterCategory", "StageManagerFilterPlugin", "StageManagerViewFilterPlugin"]

_FilterItemT = TypeVar("_FilterItemT", bound="_StageManagerItem | _StageManagerTreeItem")


class FilterCategory(Enum):
    OTHER = "Other"
    PRIMS = "Prims"
    GROUP = "Group"
    TAGS = "Tags"

    @property
    def is_or(self) -> bool:
        """Whether sibling filters in this category are OR-combined."""
        return self is not FilterCategory.OTHER


class _StageManagerBaseFilterPlugin(_StageManagerUIPluginBase, Generic[_FilterItemT], abc.ABC):
    """Share predicate preparation and UI lifecycle across Stage Manager filters."""

    display: bool = Field(default=True, description="Whether the filter plugin should be displayed in the UI")
    filter_category: FilterCategory = Field(default=FilterCategory.OTHER)
    filter_active: bool = Field(
        default=True,
        description="Whether this filter should currently affect the item set",
    )

    _on_filter_items_changed: _Event = PrivateAttr(default=_Event())

    @abc.abstractmethod
    def filter_predicate(self, item: _FilterItemT) -> bool:
        """Decide whether to keep the supplied item.

        Args:
            item: The context item or canonical tree row accepted by this filter.

        Returns:
            Whether the item should be kept or not.
        """
        pass

    def build_filter_predicate(self, cancel_event: _ThreadEvent | None = None) -> Callable[[_FilterItemT], bool]:
        """
        Build the predicate used for one filter refresh.

        Keep per-item matching in :meth:`filter_predicate`. Override this method to prepare
        reusable criteria once in the refresh worker, then bind them with
        ``functools.partial(self.filter_predicate, ...)``. For example, Search binds its
        normalized literal or compiled regex. The matching method should also accept
        direct calls without prepared criteria.

        Use ``cancel_event`` for cooperative cancellation during preparation.
        Intrinsic context predicates may write derived results only to
        the refresh-owned item they evaluate; they must not mutate shared filter,
        model, or UI state.

        Args:
            cancel_event: Event set when the current refresh is superseded.

        Returns:
            Predicate that accepts one item of this filter's input type.
        """
        return self.filter_predicate

    def subscribe_filter_items_changed(self, callback: Callable[[], None]) -> _EventSubscription:
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self._on_filter_items_changed, callback)

    def _filter_items_changed(self):
        """
        Trigger the `on_items_changed` event.

        This event should be triggered whenever the user modifies the filter's parameters via the UI.

        It will cause the TreeWidget model to rerun filtering.
        """
        self._on_filter_items_changed()

    def clear_subscriptions(self):
        """
        Called by the widget immediately before the interaction frame is cleared.
        Override to release UI subscriptions so they don't fire during widget destruction.
        """

    def refresh_filter_items(self):
        """
        An external call to refresh the filter items.
        """
        self._on_filter_items_changed()


class StageManagerFilterPlugin(_StageManagerBaseFilterPlugin[_StageManagerItem]):
    """Filter Stage Manager context items."""


class StageManagerViewFilterPlugin(_StageManagerBaseFilterPlugin["_StageManagerTreeItem"]):
    """Filter canonical Stage Manager tree rows."""
