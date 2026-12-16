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

import re
from collections.abc import Callable
from functools import partial
from threading import Event as _Event
from typing import Self

from omni import ui
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.stage_manager.factory import StageManagerTreeItem as _StageManagerTreeItem
from omni.flux.stage_manager.factory.plugins import StageManagerViewFilterPlugin as _StageManagerViewFilterPlugin
from omni.flux.utils.common import EventSubscription as _EventSubscription
from omni.flux.utils.common import weak_callback
from pydantic import Field, PrivateAttr, model_validator

__all__ = ["SearchFilterPlugin"]

# Terms containing a slash can match source paths or rendered labels literally. Other terms can use regex escapes.
_REGEX_META_CHARS = frozenset(r"\.^$*+?{}[]|()")


class SearchFilterPlugin(_StageManagerViewFilterPlugin):
    """Match each canonical Stage Manager row by its displayed name or source path."""

    display_name: str = Field(default="Search", exclude=True)
    tooltip: str = Field(
        default=(
            "Search displayed row names with text or regular expressions. "
            "Terms with / are literal and can match USD paths."
        ),
        exclude=True,
    )
    search_term: str = Field(default="", exclude=False)

    _end_edit_sub: _EventSubscription | None = PrivateAttr(default=None)
    _nickname_sub: _EventSubscription | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _normalize_configured_query(self) -> Self:
        """Trim query text on load and derive filter activity from the stored text."""
        self.search_term = self.search_term.strip()
        self.filter_active = bool(self.search_term)
        return self

    def filter_predicate(
        self,
        item: _StageManagerTreeItem,
        *,
        prepared_query: tuple[str | None, re.Pattern[str] | None] | None = None,
    ) -> bool:
        """Match the row against a prepared query or the current search term."""
        if prepared_query is None:
            prepared_query = self._prepare_query()
        term, pattern = prepared_query
        if pattern is not None:
            return pattern.search(item.display_name) is not None
        if term is None:
            return False
        if not term:
            return True
        if "/" in term and term in (item.path or "").casefold():
            return True
        return not term.startswith("/") and term in item.display_name.casefold()

    def build_filter_predicate(self, cancel_event: _Event | None = None) -> Callable[[_StageManagerTreeItem], bool]:
        """Capture the query and compile any regex once for this filter pass."""
        return partial(self.filter_predicate, prepared_query=self._prepare_query())

    def _prepare_query(self) -> tuple[str | None, re.Pattern[str] | None]:
        """Return literal text or a compiled regex, with neither for an invalid regex."""
        term = self.search_term
        if "/" in term or not any(char in _REGEX_META_CHARS for char in term):
            return term.casefold(), None
        try:
            return None, re.compile(term, re.IGNORECASE)
        except re.error:
            return None, None

    def _on_edit(self, model: ui.AbstractValueModel) -> None:
        """Commit the trimmed query and refresh filtering."""
        text = model.get_value_as_string()
        self.search_term = text.strip()
        if self.search_term != text:
            model.set_value(self.search_term)
        self.filter_active = bool(self.search_term)
        self._filter_items_changed()

    def build_ui(self):
        with ui.HStack(height=ui.Pixel(24)):
            ui.Label("Search:", width=ui.Pixel(56))
            search_field = ui.StringField(
                width=ui.Pixel(160),
                height=ui.Pixel(24),
                identifier="search_field",
            )
            search_field.model.set_value(self.search_term)
            self._end_edit_sub = search_field.model.subscribe_end_edit_fn(self._on_edit)
        # A nickname change can change which row labels match the search term. The weak callback gives each build its
        # own subscription and does not keep the plugin alive.
        self._nickname_sub = _get_prim_name_core_instance().subscribe_nickname_changed(
            weak_callback(self._on_nickname_changed)
        )

    def clear_subscriptions(self):
        """Stop the nickname updates when the interaction hides the filter."""
        self._nickname_sub = None

    def _on_nickname_changed(self) -> None:
        """Apply an active search again when a stored nickname changes."""
        if self.filter_active:
            self._filter_items_changed()
