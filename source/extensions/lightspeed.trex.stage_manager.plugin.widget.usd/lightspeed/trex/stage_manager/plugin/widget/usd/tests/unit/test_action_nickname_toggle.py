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

__all__ = ["TestNicknameToggleActionWidgetPlugin"]

from unittest.mock import Mock, patch

import omni.kit.test
from lightspeed.trex.stage_manager.plugin.widget.usd import action_nickname_toggle
from lightspeed.trex.stage_manager.plugin.widget.usd.action_nickname_toggle import NicknameToggleActionWidgetPlugin
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsItem
from pxr import Sdf


class TestNicknameToggleActionWidgetPlugin(omni.kit.test.AsyncTestCase):
    """Test the global overview control and the row context menu."""

    async def test_header_release_toggles_global_nicknames_only_for_left_button(self):
        """Toggle all nicknames only after a left-button release on the overview button."""
        for title, button, modifiers in (
            ("left_button_with_modifiers", 0, 8),
            ("right_button", 1, 0),
        ):
            with self.subTest(title=title):
                # Arrange
                plugin = NicknameToggleActionWidgetPlugin()
                model = Mock()
                core = Mock()
                with (
                    patch.object(action_nickname_toggle.ui, "HStack"),
                    patch.object(action_nickname_toggle.ui, "Image") as image,
                    patch.object(action_nickname_toggle, "_get_prim_name_core_instance", return_value=core),
                ):
                    plugin.build_overview_ui(model)
                    mouse_released_fn = image.call_args.kwargs["mouse_released_fn"]

                    # Act
                    mouse_released_fn(12, 34, button, modifiers)

                    # Assert
                    if button == 0:
                        core.toggle_global.assert_called_once_with()
                    else:
                        core.toggle_global.assert_not_called()

    async def test_menu_shows_toggle_only_for_nonvirtual_prims_with_nicknames(self):
        """Show the toggle for nonvirtual prims with nicknames, even if they are not editable."""
        rows_with_expected_visibility = (
            ("uneditable_prim_with_nickname", True, False, False, "Front Door", True),
            ("editable_prim_without_nickname", True, False, True, None, False),
            ("prim_with_empty_nickname", True, False, True, "", False),
            ("virtual_row_with_nickname", True, True, False, "Front Door", False),
            ("row_without_prim", False, False, False, None, False),
        )
        for title, has_prim, is_virtual, is_editable, nickname, expected in rows_with_expected_visibility:
            with self.subTest(title=title):
                # Arrange
                item = (
                    self._make_item("Door", is_virtual=is_virtual)
                    if has_prim
                    else VirtualGroupsItem("Group", data=None)
                )
                payload = {"model": Mock(), "item": item}
                core = Mock()
                core.has_nickname.side_effect = lambda path, value=nickname: (
                    path == Sdf.Path("/World/Door") and bool(value)
                )
                with (
                    patch.object(item, "is_prim_editable", return_value=is_editable),
                    patch.object(action_nickname_toggle, "_get_prim_name_core_instance", return_value=core),
                ):
                    # Act
                    visible = NicknameToggleActionWidgetPlugin._on_menu_toggle_nickname_show_fn(payload)

                # Assert
                self.assertIs(visible, expected)

    async def test_menu_toggle_only_toggles_clicked_path(self):
        """Toggle the clicked row when the selection contains a different prim."""
        # Arrange
        payload = {"model": Mock(), "item": self._make_item("Door"), "selected_paths": ["/World/OtherDoor"]}
        core = Mock()

        # Act
        with patch.object(action_nickname_toggle, "_get_prim_name_core_instance", return_value=core):
            NicknameToggleActionWidgetPlugin._on_menu_toggle_nickname(payload)

        # Assert
        core.toggle_local.assert_called_once_with(Sdf.Path("/World/Door"))

    async def test_menu_toggle_without_prim_leaves_nicknames_unchanged(self):
        """Do not toggle a nickname when the clicked row has no prim."""
        # Arrange
        payload = {"model": Mock(), "item": VirtualGroupsItem("Group", data=None)}
        core = Mock()

        # Act
        with patch.object(action_nickname_toggle, "_get_prim_name_core_instance", return_value=core):
            NicknameToggleActionWidgetPlugin._on_menu_toggle_nickname(payload)

        # Assert
        core.toggle_local.assert_not_called()

    @staticmethod
    def _make_item(name: str, *, is_virtual: bool = False) -> VirtualGroupsItem:
        """Create a row with a prim double for the corresponding path under `/World`."""
        prim = Mock()
        prim.GetPath.return_value = Sdf.Path(f"/World/{name}")
        return VirtualGroupsItem(name, data=prim, is_virtual=is_virtual)
