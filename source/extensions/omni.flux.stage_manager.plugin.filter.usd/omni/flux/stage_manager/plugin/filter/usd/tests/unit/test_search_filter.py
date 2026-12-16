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

import re
from functools import partial
from unittest.mock import Mock, patch

import omni.kit.test
from omni import ui
from omni.flux.stage_manager.factory import StageManagerTreeItem, StageManagerUtils
from omni.flux.stage_manager.plugin.filter.usd import search
from omni.flux.stage_manager.plugin.filter.usd.search import SearchFilterPlugin
from omni.flux.utils.common import Event, EventSubscription

__all__ = ["TestSearchFilterPluginUnit"]


def _make_item(display_name: str, path: str | None = None) -> StageManagerTreeItem:
    """Provide a displayed name and optional source path for Search."""
    return Mock(spec_set=StageManagerTreeItem, display_name=display_name, path=path)


def _set_search_term(plugin: SearchFilterPlugin, value: str) -> str:
    """Apply a search term through the same path used by the UI."""
    model = ui.SimpleStringModel(value)
    plugin._on_edit(model)
    return model.get_value_as_string()


class TestSearchFilterPluginUnit(omni.kit.test.AsyncTestCase):
    async def test_filter_blank_query_skips_predicate_preparation(self):
        """Expose all rows when the configured query is empty or whitespace-only."""
        for query in ("", "  \t"):
            with self.subTest(query=query):
                # Arrange
                plugin = SearchFilterPlugin(search_term=query)

                with patch.object(
                    SearchFilterPlugin, "build_filter_predicate", wraps=plugin.build_filter_predicate
                ) as build:
                    # Act
                    predicates = StageManagerUtils.build_category_predicates([plugin])

                # Assert
                self.assertEqual(plugin.search_term, "")
                self.assertFalse(plugin.filter_active)
                self.assertEqual(({}, None), predicates)
                build.assert_not_called()

    async def test_build_filter_predicate_with_blank_term_returns_true_without_item_access(self):
        """Keep every item without reading it when the prepared search term is blank."""
        for query in ("", "   "):
            with self.subTest(query=query):
                # Arrange
                plugin = SearchFilterPlugin(search_term=query)
                item = Mock(spec_set=[])
                predicate = plugin.build_filter_predicate()

                # Act
                result = predicate(item)

                # Assert
                self.assertTrue(result)

    async def test_search_edit_trims_query_and_updates_filter_activity(self):
        plugin = SearchFilterPlugin()

        self.assertEqual(_set_search_term(plugin, "  hero mesh  "), "hero mesh")
        self.assertEqual(plugin.search_term, "hero mesh")
        self.assertTrue(plugin.filter_active)

        self.assertEqual(_set_search_term(plugin, "   "), "")
        self.assertEqual(plugin.search_term, "")
        self.assertFalse(plugin.filter_active)

    async def test_configured_search_term_is_trimmed_and_activates_search(self):
        plugin = SearchFilterPlugin.model_validate({"search_term": "  hero mesh  "})

        self.assertEqual(plugin.search_term, "hero mesh")
        self.assertTrue(plugin.filter_active)

    async def test_filter_predicate_literal_term_should_match_name_without_regex(self):
        """Match a literal displayed name without compiling a regex."""
        # Arrange
        plugin = SearchFilterPlugin()
        item = _make_item("HeroMesh")

        with patch.object(search.re, "compile", wraps=re.compile) as compile_mock:
            _set_search_term(plugin, "mesh")

            # Act
            result = plugin.filter_predicate(item)

        # Assert
        self.assertTrue(result)
        self.assertEqual(0, compile_mock.call_count)

    async def test_filter_predicate_matches_the_full_displayed_label(self):
        """Match the full label with literal slashes and brackets or a substring."""
        row = _make_item("Door[01]/mesh")
        for query, expected in (("Door[01]/mesh", True), ("mesh", True), ("^mesh$", False)):
            with self.subTest(query=query):
                plugin = SearchFilterPlugin(search_term=query)
                self.assertEqual(plugin.filter_predicate(row), expected)

    async def test_filter_predicate_path_term_should_match_prim_path(self):
        """Match a full prim path without reading the displayed name."""
        # Arrange
        plugin = SearchFilterPlugin()
        _set_search_term(plugin, "/RootNode/Props")
        item = Mock(spec_set=["path"], path="/RootNode/Props/HeroMesh")

        # Act
        result = plugin.filter_predicate(item)

        # Assert
        self.assertTrue(result)
        self.assertTrue(plugin.filter_active)

    async def test_filter_predicate_nonmatching_or_pathless_row_returns_false_without_name_access(self):
        """Reject path searches with a missing or nonmatching path without reading the name."""
        for path in ("/RootNode/Characters/HeroMesh", None):
            with self.subTest(path=path):
                # Arrange
                plugin = SearchFilterPlugin()
                _set_search_term(plugin, "/RootNode/Props")
                item = Mock(spec_set=["path"], path=path)

                # Act
                result = plugin.filter_predicate(item)

                # Assert
                self.assertFalse(result)

    async def test_filter_predicate_relative_path_term_should_match_prim_path(self):
        # Arrange
        plugin = SearchFilterPlugin()
        _set_search_term(plugin, "Props/HeroMesh")
        item = _make_item("HeroMesh", path="/RootNode/Props/HeroMesh")

        # Act
        result = plugin.filter_predicate(item)

        # Assert
        self.assertTrue(result)

    async def test_filter_predicate_path_term_with_regex_meta_should_match_prim_path_without_regex(self):
        """Treat path terms containing regex metacharacters as literal text."""
        # Arrange
        plugin = SearchFilterPlugin()
        item = _make_item("HeroMesh", path="/RootNode/Props[HeroMesh")

        with patch.object(search.re, "compile", wraps=re.compile) as compile_mock:
            _set_search_term(plugin, "/RootNode/Props[HeroMesh")

            # Act
            result = plugin.filter_predicate(item)

        # Assert
        self.assertTrue(result)
        self.assertEqual(0, compile_mock.call_count)

    async def test_filter_predicate_backslash_term_should_match_name_as_regex(self):
        """Compile a backslash search term as a regular expression."""
        # Arrange
        plugin = SearchFilterPlugin()
        item = _make_item("Mesh_001")

        with patch.object(search.re, "compile", wraps=re.compile) as compile_mock:
            _set_search_term(plugin, r"\d")

            # Act
            result = plugin.filter_predicate(item)

        # Assert
        self.assertTrue(result)
        self.assertEqual(1, compile_mock.call_count)

    async def test_on_edit_regex_term_should_activate_without_compiling(self):
        """Activate an edited regex term without preparing worker state."""
        # Arrange
        plugin = SearchFilterPlugin()

        with patch.object(search.re, "compile", wraps=re.compile) as compile_mock:
            # Act
            _set_search_term(plugin, "Hero.*01")

            # Assert
            self.assertTrue(plugin.filter_active)
            compile_mock.assert_not_called()

    async def test_filter_predicate_invalid_regex_should_return_false_without_searching_items(self):
        """Reject an invalid regex before reading item data."""
        # Arrange
        plugin = SearchFilterPlugin()
        _set_search_term(plugin, "[")
        item = Mock(spec_set=[])

        # Act
        result = plugin.filter_predicate(item)

        # Assert
        self.assertFalse(result)

    async def test_build_filter_predicate_with_regex_term_compiles_once_for_multiple_items(self):
        """Compile refresh-local regex state once before evaluating multiple items."""
        # Arrange
        plugin = SearchFilterPlugin()
        _set_search_term(plugin, "Hero.*")
        hero_item = _make_item("HeroMesh")
        villain_item = _make_item("VillainMesh")

        with patch.object(search.re, "compile", wraps=re.compile) as compile_mock:
            predicate = plugin.build_filter_predicate()

            # Act
            results = [predicate(hero_item), predicate(villain_item)]

        # Assert
        self.assertEqual([True, False], results)
        compile_mock.assert_called_once_with("Hero.*", re.IGNORECASE)

    async def test_nickname_change_after_two_builds_refreshes_active_search_once(self):
        """Keep one nickname subscription when the filter UI builds again, and stop it when the filter is hidden."""
        # Arrange
        nickname_changed = Event(copy=True)
        plugin = SearchFilterPlugin()
        _set_search_term(plugin, "Found")
        callback = Mock()
        subscription = plugin.subscribe_filter_items_changed(callback)
        window = ui.Window("SearchFilterNicknameTest")
        self.addCleanup(window.destroy)
        with patch.object(search, "_get_prim_name_core_instance") as core_lookup:
            core_lookup.return_value.subscribe_nickname_changed.side_effect = partial(
                EventSubscription, nickname_changed
            )
            with window.frame:
                with ui.VStack():
                    plugin.build_ui()
                    plugin.build_ui()

        # Act
        nickname_changed()
        refreshes_while_shown = callback.call_count
        plugin.clear_subscriptions()
        nickname_changed()

        # Assert
        self.assertEqual(refreshes_while_shown, 1)
        self.assertEqual(callback.call_count, 1)
        del subscription

    async def test_nickname_change_without_search_term_does_not_refresh(self):
        """Skip the new filter pass when no search is active."""
        # Arrange
        plugin = SearchFilterPlugin()
        callback = Mock()
        subscription = plugin.subscribe_filter_items_changed(callback)

        # Act
        plugin._on_nickname_changed()

        # Assert
        callback.assert_not_called()
        del subscription
