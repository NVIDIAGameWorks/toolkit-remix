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

__all__ = ["TestPrimRenameNameActionWidgetPlugin"]

from unittest.mock import Mock, patch

import omni.kit.context_menu
import omni.kit.test
import omni.usd
from lightspeed.trex.stage_manager.plugin.widget.usd import action_rename_prim
from lightspeed.trex.stage_manager.plugin.widget.usd.action_rename_prim import PrimRenameNameActionWidgetPlugin
from omni.flux.stage_manager.plugin.tree.usd.virtual_groups import VirtualGroupsItem
from omni.flux.utils.common.menus import MenuItem
from pxr import Sdf


class TestPrimRenameNameActionWidgetPlugin(omni.kit.test.AsyncTestCase):
    """Test the nickname context-menu actions."""

    async def setUp(self):
        await omni.usd.get_context().new_stage_async()
        self.stage = omni.usd.get_context().get_stage()
        self.prim = self.stage.DefinePrim("/World/Door", "Xform")

    async def test_menu_is_available_only_for_editable_prim_rows(self):
        """Hide the nickname menu for virtual groups and show it for prim rows."""
        for title, item, expected in (
            ("virtual_group", VirtualGroupsItem("Group", data=None), False),
            ("forced_virtual_prim", VirtualGroupsItem("Door", data=self.prim, is_virtual=True), False),
            ("prim", VirtualGroupsItem("Door", data=self.prim), True),
        ):
            with self.subTest(title=title):
                # Arrange
                payload = {"item": item}

                # Act
                available = PrimRenameNameActionWidgetPlugin._can_rename_prim_name(payload)

                # Assert
                self.assertIs(available, expected)

    async def test_add_nickname_without_model_requests_edit_for_clicked_row(self):
        """Request a nickname edit for the clicked prim without a model."""
        # Arrange
        actions = self._get_registered_nickname_actions()
        payload = {"item": VirtualGroupsItem("Door", data=self.prim)}
        core = Mock()

        # Act
        with patch.object(action_rename_prim, "_get_prim_name_core_instance", return_value=core):
            actions[MenuItem.RENAME_PRIM_NICENAME.value]["onclick_fn"](payload)

        # Assert
        core.request_edit.assert_called_once_with(self.prim.GetPath())

    async def test_restore_name_with_source_nickname_clears_clicked_instance_path(self):
        """Clear a source nickname through the clicked instance row."""
        # Arrange
        self.prim.CreateAttribute("nickname", Sdf.ValueTypeNames.String).Set("Front Door")
        instance = self.stage.DefinePrim("/World/Instances/Door", "Xform")
        instance.GetReferences().AddInternalReference(self.prim.GetPath())
        instance.SetInstanceable(True)
        payload = {"item": VirtualGroupsItem("Door", data=instance)}
        restore_name = self._get_registered_nickname_actions()[MenuItem.REMOVE_PRIM_NICENAME.value]
        core = Mock()
        core.has_nickname.side_effect = lambda path: path == instance.GetPath()
        with patch.object(action_rename_prim, "_get_prim_name_core_instance", return_value=core):
            visible = restore_name["show_fn"](payload)
            enabled = restore_name["enabled_fn"](payload)

            # Act
            restore_name["onclick_fn"](payload)

        # Assert
        self.assertTrue(visible)
        self.assertTrue(enabled)
        core.clear_nickname.assert_called_once_with(instance.GetPath())

    @staticmethod
    def _get_registered_nickname_actions() -> dict:
        """Capture the nickname actions without changing the live menu."""
        with (
            patch.object(PrimRenameNameActionWidgetPlugin, "_menu_subscriptions", []),
            patch.object(omni.kit.context_menu, "add_menu") as add_menu,
        ):
            PrimRenameNameActionWidgetPlugin.register_menu()

        menu = add_menu.call_args.args[0]
        return {action["name"]: action for action in menu["name"][MenuItem.PRIM_NICENAME.value]}
