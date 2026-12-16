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

import asyncio
import gc
from contextlib import asynccontextmanager
from unittest.mock import patch

import omni.kit.app
import omni.kit.commands
import omni.ui as ui
import omni.usd as usd
from carb.input import KEYBOARD_MODIFIER_FLAG_CONTROL, KEYBOARD_MODIFIER_FLAG_SHIFT, KeyboardInput, MouseEventType
from carb.settings import get_settings
from lightspeed.common.constants import PARTICLE_SCHEMA_NAME
from lightspeed.common.constants import LayoutFiles as _LayoutFiles
from lightspeed.common.constants import WindowNames as _WindowNames
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.trex.asset_modifiers.factory import get_instance as _get_asset_modifier_factory
from lightspeed.trex.asset_modifiers.core.constants import SOURCE_INPUT
from lightspeed.trex.asset_modifiers.core.enums import SourceGetter
from lightspeed.trex.asset_modifiers.core.settings import AssetModifierSettings
from lightspeed.trex.asset_modifiers.core.tests.e2e.scale_mesh_modifier import ScaleMeshTestModifier
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.contexts import get_instance as _get_context_manager
from lightspeed.trex.contexts.setup import Contexts
from lightspeed.trex.properties_pane.widget import AssetReplacementsPane as _AssetReplacementsPane
from lightspeed.trex.utils.widget.quicklayout import load_layout, subscribe_layout_loaded
from omni.flux.custom_tags.core import CustomTagsCore as _CustomTagsCore
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.stage_manager.core import get_instance as _get_stage_manager_core_instance
from omni.flux.utils.widget.resources import get_quicklayout_config as _get_quicklayout_config
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import open_stage
from omni.kit.ui_test.query import WidgetRef
from omni.kit.ui_test import Vec2
from omni.kit.ui_test.input import emulate_mouse
from pxr import Gf, Sdf, Usd, UsdShade, UsdSkel


_MESH_TAB_SELECTION_PATHS = {
    "/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh",
    "/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
    "/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
    "/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
    "/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
    "/RootNode/instances/inst_BAC90CAA733B0859_2/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
    "/RootNode/instances/inst_BAC90CAA733B0859_2/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
    "/RootNode/instances/inst_CED45075A077A49A_0/mesh",
    "/RootNode/instances/inst_FEE1DEADF00D0001_0/mesh",
    "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01",
    "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh",
    "/RootNode/meshes/mesh_BAC90CAA733B0859",
    "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
    "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
    "/RootNode/meshes/mesh_CED45075A077A49A/mesh",
    "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh",
    "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01",
}
_LIGHT_PRIM_PATHS = {
    "/RootNode/lights/light_0FBF0D906770A019",
    "/RootNode/lights/light_9907D0B07D040077",
    "/RootNode/lights/light_EDF9B59568FD1142",
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA",
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB",
    "/RootNode/instances/inst_FEE1DEADF00D0001_0/TransferWorkflowLight",
    "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA",
    "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB",
    "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight",
}
_LIGHT_FILTER_SELECTION_PATHS = _LIGHT_PRIM_PATHS | {
    "/RootNode/instances",
    "/RootNode/instances/inst_CED45075A077A49A_0",
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3",
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A",
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights",
    "/RootNode/instances/inst_FEE1DEADF00D0001_0",
    "/RootNode/lights",
    "/RootNode/meshes",
    "/RootNode/meshes/mesh_CED45075A077A49A",
    "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3",
    "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A",
    "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights",
    "/RootNode/meshes/mesh_FEE1DEADF00D0001",
}
_TARGET_MESH_PATH = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh"
_TARGET_MESH_INSTANCE_PATH = "/RootNode/instances/inst_FEE1DEADF00D0001_0/mesh"
_EDITOR_WORKFLOW_TIMEOUT_SECONDS = 30


def _find_row_name_labels(prim_path: str) -> list[WidgetRef]:
    """Return the visible Stage Manager name labels of a prim row.

    On the Meshes tab, the virtual header for `mesh_HASH/mesh` shows `mesh_HASH`. Use that path only on the Meshes tab
    and only when no row shows the prim path. On other tabs, `mesh_HASH` is a separate Xform row.
    """
    labels = [
        label
        for label in ui_test.find_all(f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*].identifier=='nickname_field'")
        if label.widget.visible
    ]
    rows = [label for label in labels if label.widget.tooltip == prim_path]
    if rows:
        return rows
    path = Sdf.Path(prim_path)
    if path.name != "mesh" or path.GetParentPath().GetParentPath() != Sdf.Path("/RootNode/meshes"):
        return rows
    interaction = _get_stage_manager_core_instance().get_active_interaction()
    if interaction is None or interaction.name != "RemixAllMeshesInteractionPlugin":
        return rows
    return [label for label in labels if label.widget.tooltip == str(path.GetParentPath())]


class TestStageManagerPropertiesInteraction(AsyncTestCase):
    async def setUp(self):
        # Open the full Stage Craft workspace so the test exercises the real Stage Manager and Properties panes.
        context_manager = _get_context_manager()
        previous_context = context_manager.get_current_context()
        self.addCleanup(context_manager.set_current_context, previous_context)
        context_manager.set_current_context(Contexts.STAGE_CRAFT)
        await open_stage(_get_test_data("usd/project_example/combined.usda"))
        layout_task = load_layout(_get_quicklayout_config(_LayoutFiles.WORKSPACE_PAGE))
        self.assertIsNotNone(layout_task)
        await layout_task
        await ui_test.human_delay(10)

        for _ in range(120):
            stage_manager_window = ui.Workspace.get_window(_WindowNames.STAGE_MANAGER)
            if stage_manager_window is not None and stage_manager_window.visible:
                break
            await ui_test.human_delay(1)
        else:
            self.fail("Expected the Stage Manager window after the Stage Craft layout completed")
        await ui_test.human_delay(20)

    async def tearDown(self):
        for window_name in (_WindowNames.STAGE_MANAGER, _WindowNames.PROPERTIES.value):
            window = ui.Workspace.get_window(window_name)
            if window:
                window.visible = False
        await ui_test.human_delay(2)

        usd_context = usd.get_context()
        if usd_context.can_close_stage():
            await usd_context.close_stage_async()
            await ui_test.human_delay(2)

    async def _click_stage_manager_tab(self, display_name: str):
        tab_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*].name=='PropertiesWidgetLabel'"
        for _ in range(40):
            tabs = [
                tab for tab in ui_test.find_all(tab_selector) if tab.widget.visible and tab.widget.text == display_name
            ]
            if tabs:
                tab = tabs[0]
                await ui_test.emulate_mouse_move(tab.position + (tab.size / 2))
                await ui_test.emulate_mouse_click()
                await ui_test.human_delay()
                return
            await ui_test.human_delay()
        self.fail(f"Stage Manager tab '{display_name}' was not visible")

    async def _select_stage_manager_tab(self, display_name: str, interaction_name: str):
        await self._click_stage_manager_tab(display_name)
        core = _get_stage_manager_core_instance()
        self.assertIsNotNone(core)

        for _ in range(80):
            interaction = core.get_active_interaction()
            if interaction and interaction.name == interaction_name:
                return interaction
            await ui_test.wait_n_updates(2)
        self.fail(f"Stage Manager did not activate {interaction_name}")
        return None

    async def _press_ctrl_a_outside_stage_manager(self):
        """Move from the Stage Manager tree to Properties before pressing Ctrl+A."""
        frame_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/ScrollingFrame[*].name=='TreePanelBackground'"
        frames = [frame for frame in ui_test.find_all(frame_selector) if frame.widget.visible]
        self.assertTrue(frames)
        await frames[-1].click()
        await ui_test.human_delay()
        properties_window = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
        self.assertIsNotNone(properties_window)
        self.assertTrue(properties_window.visible)
        await ui_test.emulate_mouse_move(
            Vec2(
                properties_window.position_x + properties_window.width / 2,
                properties_window.position_y + properties_window.height / 2,
            )
        )
        await ui_test.human_delay()
        await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
        await ui_test.human_delay()

    @staticmethod
    def _find_tagged_items(interaction, prim_path: str, tag_name: str):
        def matches_tag(item):
            original_item = item.original_tree_item
            parent_item = item.parent.original_tree_item if item.parent else None
            return (
                original_item.data
                and original_item.data.IsValid()
                and str(original_item.data.GetPath()) == prim_path
                and parent_item
                and parent_item.display_name == tag_name
            )

        return interaction.tree.model.find_items(matches_tag)

    async def _get_stage_manager_search_field(self):
        """Wait for the active tab's Search field."""
        search_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/StringField[*].identifier=='search_field'"
        for _ in range(80):
            search_fields = [field for field in ui_test.find_all(search_selector) if field.widget.visible]
            if search_fields:
                return search_fields[0]
            await ui_test.wait_n_updates(1)
        self.fail("Stage Manager search field was not visible")
        return None

    async def _set_stage_manager_search(self, value: str):
        """Enter a Stage Manager search value.

        Args:
            value: Search value to enter.
        """
        search_field = await self._get_stage_manager_search_field()
        if value:
            await search_field.input(
                value,
                human_delay_speed=0,
                end_key=KeyboardInput.ENTER,
                clear_before_input=True,
            )
        else:
            await search_field.click()
            await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(KeyboardInput.BACKSPACE)
            await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        search_field.widget.model.end_edit()
        await ui_test.human_delay()

    async def _set_stage_manager_light_filter(self, interaction, active: bool):
        """Set the Light Prims filter through the Additional Filters popup.

        Args:
            interaction: Active Stage Manager interaction plugin.
            active: Whether the Light Prims filter should be enabled.
        """
        light_filter = next(
            filter_ for filter_ in interaction.additional_filters if filter_.name == "LightPrimsFilterPlugin"
        )
        icon_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/Image[*]"
        for _ in range(120):
            icons = [
                icon
                for icon in ui_test.find_all(icon_selector)
                if icon.widget.visible and icon.widget.tooltip == "Additional Filters"
            ]
            if icons:
                await icons[-1].click()
                break
            await ui_test.wait_n_updates(1)
        else:
            self.fail("Additional Filters button was not visible")

        for _ in range(120):
            if light_filter._checkbox and light_filter._checkbox.visible:
                break
            await ui_test.wait_n_updates(1)
        else:
            self.fail("Light Prims filter checkbox was not visible")

        if light_filter.filter_active != active:
            checkbox_position = Vec2(
                light_filter._checkbox.screen_position_x + 1,
                light_filter._checkbox.screen_position_y + 1,
            )
            await ui_test.emulate_mouse_move(checkbox_position)
            await ui_test.emulate_mouse_click()
        for _ in range(120):
            if light_filter.filter_active == active:
                await ui_test.emulate_keyboard_press(KeyboardInput.ESCAPE)
                await ui_test.wait_n_updates(2)
                return
            await ui_test.wait_n_updates(1)
        self.fail(f"Light Prims filter did not become {'active' if active else 'inactive'}")

    async def _input_stage_manager_search(self, value: str, target_path: str, expected_visible: bool = True):
        """Enter a search and wait for its observable result."""
        await self._set_stage_manager_search(value)

        frame_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/ScrollingFrame[*].name=='TreePanelBackground'"
        overview_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*]"
        for _ in range(120):
            if not expected_visible:
                overview_labels = [label for label in ui_test.find_all(overview_selector) if label.widget.visible]
                if any(label.widget.text == "0 prim available" for label in overview_labels):
                    return None
                await ui_test.human_delay()
                continue

            rows = _find_row_name_labels(target_path)
            frames = [frame for frame in ui_test.find_all(frame_selector) if frame.widget.visible]
            for row in rows:
                row_center = row.position + (row.size / 2)
                if any(
                    frame.position.x <= row_center.x <= frame.position.x + frame.size.x
                    and frame.position.y <= row_center.y <= frame.position.y + frame.size.y
                    for frame in frames
                ):
                    return row
            await ui_test.human_delay()
        expected_result = "frame" if expected_visible else "show zero prims"
        raise AssertionError(f"Stage Manager did not {expected_result} for {target_path}")

    async def _wait_for_usd_selection(
        self, expected_paths: list[str] | set[str], settle_frames: int = 10, timeout_frames: int = 120
    ):
        """Wait for the USD selection to contain the expected paths.

        Args:
            expected_paths: USD prim paths expected in the selection.
            settle_frames: Consecutive matching frames required before returning.
            timeout_frames: Maximum frames to wait.
        """
        expected_paths = set(expected_paths)
        usd_context = usd.get_context()
        stable_frames = 0
        last_paths = []
        for _ in range(timeout_frames):
            last_paths = usd_context.get_selection().get_selected_prim_paths()
            if set(last_paths) == expected_paths:
                stable_frames += 1
                if stable_frames >= settle_frames:
                    return
            else:
                stable_frames = 0
            await ui_test.wait_n_updates(1)
        self.fail(f"USD selection did not settle on {expected_paths}; got {last_paths}")

    async def _wait_for_stage_manager_model_selection(self, interaction, expected_path: str, timeout_frames: int = 120):
        last_selection = []
        for _ in range(timeout_frames):
            last_selection = []
            for item in interaction.tree.model.selection:
                original_item = item.original_tree_item
                if original_item.data and original_item.data.IsValid():
                    last_selection.append(str(original_item.data.GetPath()))
            if expected_path in last_selection:
                return
            await ui_test.wait_n_updates(1)
        self.fail(f"Stage Manager did not select {expected_path}; got {last_selection}")

    async def _wait_for_stage_manager_model_selection_paths(
        self, interaction, expected_paths: list[str], settle_frames: int = 1, timeout_frames: int = 120
    ):
        """Wait until the Stage Manager model selection remains at the expected paths.

        Args:
            interaction: Active Stage Manager interaction to inspect.
            expected_paths: Ordered prim paths expected in the model selection.
            settle_frames: Consecutive matching frames required before returning.
            timeout_frames: Maximum frames to wait before failing.
        """
        stable_frames = 0
        last_selection = []
        for _ in range(timeout_frames):
            last_selection = []
            for item in interaction.tree.model.selection:
                original_item = item.original_tree_item
                if original_item.data and original_item.data.IsValid():
                    last_selection.append(str(original_item.data.GetPath()))
            if last_selection == expected_paths:
                stable_frames += 1
                if stable_frames >= settle_frames:
                    return
            else:
                stable_frames = 0
            await ui_test.wait_n_updates(1)
        self.fail(f"Stage Manager selection did not settle on {expected_paths}; got {last_selection}")

    async def _find_focus_action_icon(self, prim_path: str):
        """Find the enabled Focus action icon aligned with a prim row.

        Args:
            prim_path: USD path identifying the Stage Manager row.

        Returns:
            The Focus action icon for the requested row.
        """
        for _ in range(120):
            icon = self._find_aligned_action_icon(prim_path, "focus_in_viewport_widget_image")
            if icon is not None and icon.widget.enabled:
                return icon
            await ui_test.human_delay()
        self.fail(f"Stage Manager did not expose an enabled Focus icon for {prim_path}")
        return None

    @staticmethod
    def _find_aligned_action_icon(prim_path: str, identifier: str) -> WidgetRef | None:
        """Return the visible action icon closest to the center of a prim row, or None when either is not shown.

        Args:
            prim_path: USD path identifying the Stage Manager row.
            identifier: Identifier of the action icon.

        Returns:
            The action icon aligned with the requested row, or None.
        """
        icon_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/Image[*].identifier=='{identifier}'"
        rows = _find_row_name_labels(prim_path)
        if not rows:
            return None
        row_center_y = rows[0].position.y + (rows[0].size.y / 2)
        aligned_icons = [
            icon
            for icon in ui_test.find_all(icon_selector)
            if icon.widget.visible and icon.position.y <= row_center_y <= icon.position.y + icon.size.y
        ]
        return min(
            aligned_icons,
            key=lambda icon: abs((icon.position.y + (icon.size.y / 2)) - row_center_y),
            default=None,
        )

    async def _wait_for_stage_manager_selectable_paths(self, interaction, expected_paths, timeout_frames: int = 120):
        """Wait for the Stage Manager model to expose exactly the expected selectable paths.

        Args:
            interaction: Active Stage Manager interaction plugin.
            expected_paths: Prim paths expected from the model's selectable iterator.
            timeout_frames: Maximum frames to wait.
        """
        expected_paths = set(expected_paths)
        last_paths = []
        for _ in range(timeout_frames):
            last_paths = [item.original_tree_item.path for item in interaction.tree.model.iter_selectable_items()]
            if set(last_paths) == expected_paths:
                return
            await ui_test.wait_n_updates(1)
        self.fail(f"Stage Manager selectable paths did not settle on {expected_paths}; got {last_paths}")

    async def _wait_for_stage_manager_selectable_path(self, interaction, expected_path: str, timeout_frames: int = 120):
        """Wait for the Stage Manager model to expose a selectable path.

        Args:
            interaction: Active Stage Manager interaction plugin.
            expected_path: Prim path expected from the model's selectable iterator.
            timeout_frames: Maximum frames to wait.
        """
        last_paths = []
        for _ in range(timeout_frames):
            last_paths = [item.original_tree_item.path for item in interaction.tree.model.iter_selectable_items()]
            if expected_path in last_paths:
                return
            await ui_test.wait_n_updates(1)
        self.fail(f"Stage Manager selectable paths did not include {expected_path}; got {last_paths}")

    def _get_properties_pane(self):
        for obj in gc.get_objects():
            if isinstance(obj, _AssetReplacementsPane) and obj.window_visible and not obj.destroyed:
                return obj
        return None

    async def _collapse_editor_layer_root(self):
        """Select the project root and hide the working layer through its expansion control."""
        _LayerManagerCore(context_name="").set_edit_target_layer_of_type(_LayerType.replacement, do_undo=False)
        editor = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
        self.assertIsNotNone(editor)
        await ui_test.find(_WindowNames.PROPERTIES.value).focus()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while editor.docked and not editor.is_selected_in_dock():
                await ui_test.wait_n_updates(1)
            while not (pane := self._get_properties_pane()):
                await ui_test.wait_n_updates(1)
            manager = pane._layer_tree_widget
            target_identifier = usd.get_context("").get_stage().GetEditTarget().GetLayer().identifier
            while not (
                manager._refresh_task
                and manager._refresh_task.done()
                and pane._layer_reveal_task
                and pane._layer_reveal_task.done()
                and not manager._loading_frame.visible
                and manager._model.edit_target_layer
                and manager._model.edit_target_layer.data["layer"].identifier == target_identifier
            ):
                await ui_test.wait_n_updates(1)
        stage = usd.get_context("").get_stage()
        root_identifier = stage.GetRootLayer().identifier
        target_identifier = stage.GetEditTarget().GetLayer().identifier
        self.assertNotEqual(root_identifier, target_identifier)
        root_row = ui_test.find(f"{_WindowNames.PROPERTIES.value}//Frame/**/Frame[*].tooltip=='{root_identifier}'")
        self.assertIsNotNone(root_row)
        # WidgetRef.click() undocks its window, so send the real mouse input without changing the workspace.
        await ui_test.emulate_mouse_move(root_row.center)
        await ui_test.emulate_mouse_click()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while [item.data["layer"].identifier for item in manager._layer_tree_widget.selection] != [root_identifier]:
                await ui_test.wait_n_updates(1)
        branch = next(
            branch
            for branch in ui_test.find_all(
                f"{_WindowNames.PROPERTIES.value}//Frame/**/HStack[*].identifier=='expansion_stack'"
            )
            if abs(branch.center.y - root_row.center.y) < 8
        )
        await ui_test.emulate_mouse_move(branch.center)
        await ui_test.emulate_mouse_click()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while manager._layer_tree_widget.is_expanded(manager._model.get_item_children()[0]):
                await ui_test.wait_n_updates(1)
        return manager, root_identifier, target_identifier

    async def _assert_editor_working_layer_revealed(self, manager, root_identifier, target_identifier):
        """Wait for working-layer framing and verify that the root remains selected."""
        pane = self._get_properties_pane()
        self.assertIsNotNone(pane)
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while True:
                tree = manager._layer_tree_widget
                if (
                    not manager._refresh_task
                    or not manager._refresh_task.done()
                    or not pane._layer_reveal_task
                    or not pane._layer_reveal_task.done()
                    or manager._loading_frame.visible
                    or (tree._selection_update_task and not tree._selection_update_task.done())
                ):
                    await ui_test.wait_n_updates(1)
                    continue
                viewport = tree._tree_scroll_frame
                target = manager._model.edit_target_layer
                visible = list(tree.iter_visible_items())
                if target in visible and target.data["layer"].identifier == target_identifier:
                    top = visible.index(target) * manager._delegate.row_height
                    ancestors_expanded = True
                    ancestor = target.parent
                    while ancestor:
                        ancestors_expanded &= manager._layer_tree_widget.is_expanded(ancestor)
                        ancestor = ancestor.parent
                    if (
                        ancestors_expanded
                        and viewport.computed_height > 0
                        and abs(tree._tree_frame.screen_position_y - viewport.screen_position_y + viewport.scroll_y) < 1
                        and viewport.scroll_y <= top
                        and top + manager._delegate.row_height <= viewport.scroll_y + viewport.computed_height
                    ):
                        break
                await ui_test.wait_n_updates(1)
        self.assertEqual(
            [root_identifier], [item.data["layer"].identifier for item in manager._layer_tree_widget.selection]
        )
        self.assertEqual(target_identifier, usd.get_context("").get_stage().GetEditTarget().GetLayer().identifier)
        self.assertTrue(target.data["authoring"])
        self.assertEqual(
            1,
            len(ui_test.find_all(f"{_WindowNames.PROPERTIES.value}//Frame/**/Image[*].name=='LayerActive'")),
        )

    async def test_editor_dock_tab_return_reveals_working_layer_without_changing_selection(self):
        """Reveal the working layer when returning to Editor's dock tab without selecting its row."""
        # Dock the real Editor and Stage Manager together and begin on the Editor tab.
        editor = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
        other = ui.Workspace.get_window(_WindowNames.STAGE_MANAGER.value)
        self.assertIsNotNone(editor)
        self.assertIsNotNone(other)
        self.addCleanup(ui.Workspace.restore_workspace, ui.Workspace.dump_workspace())
        other.dock_in(editor, ui.DockPosition.SAME)
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while not (other.docked and other.dock_id == editor.dock_id):
                await ui_test.wait_n_updates(1)
        manager, root_identifier, target_identifier = await self._collapse_editor_layer_root()
        pane = self._get_properties_pane()
        self.assertIsNotNone(pane)
        self.assertTrue(ui.Workspace.get_window(_WindowNames.PROPERTIES.value).docked)

        # Leave Editor, then return through native tab activation without another pane show call.
        await ui_test.find(_WindowNames.STAGE_MANAGER.value).focus()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while not ui.Workspace.get_window(_WindowNames.STAGE_MANAGER.value).is_selected_in_dock():
                await ui_test.wait_n_updates(1)
        self.assertFalse(ui.Workspace.get_window(_WindowNames.PROPERTIES.value).is_selected_in_dock())
        await ui_test.find(_WindowNames.PROPERTIES.value).focus()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while not ui.Workspace.get_window(_WindowNames.PROPERTIES.value).is_selected_in_dock():
                await ui_test.wait_n_updates(1)

        # The active layer becomes visible while the user's root-row selection is retained.
        await self._assert_editor_working_layer_revealed(manager, root_identifier, target_identifier)

        # A click accepted during the next dock-return reveal must supersede the earlier root selection.
        target_row = ui_test.find(f"{_WindowNames.PROPERTIES.value}//Frame/**/Frame[*].tooltip=='{target_identifier}'")
        self.assertIsNotNone(target_row)
        target_position = target_row.center
        await ui_test.emulate_mouse_move(target_position)
        await ui_test.find(_WindowNames.STAGE_MANAGER.value).focus()
        self.assertFalse(editor.is_selected_in_dock())
        previous_reveal = pane._layer_reveal_task
        editor.focus()
        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
            while not editor.is_selected_in_dock() or pane._layer_reveal_task is previous_reveal:
                await ui_test.wait_n_updates(1)
        clicked = asyncio.Event()

        def on_selection_changed(items):
            if [item.data["layer"].identifier for item in items] == [target_identifier]:
                clicked.set()

        selection_subscription = manager._layer_tree_widget.subscribe_selection_changed(on_selection_changed)
        try:
            # Deliver press and release on successive input updates, without the click helper's extra pacing frames.
            await emulate_mouse(MouseEventType.LEFT_BUTTON_DOWN, target_position)
            await ui_test.wait_n_updates(1)
            await emulate_mouse(MouseEventType.LEFT_BUTTON_UP, target_position)
            async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
                await clicked.wait()
                while (
                    not pane._layer_reveal_task.done()
                    or not manager._refresh_task.done()
                    or (
                        manager._layer_tree_widget._selection_update_task
                        and not manager._layer_tree_widget._selection_update_task.done()
                    )
                ):
                    await ui_test.wait_n_updates(1)
        finally:
            del selection_subscription
        self.assertEqual(
            [target_identifier], [item.data["layer"].identifier for item in manager._layer_tree_widget.selection]
        )
        self.assertEqual(target_identifier, usd.get_context("").get_stage().GetEditTarget().GetLayer().identifier)

    async def test_editor_layout_returns_reveal_working_layer_without_changing_selection(self):
        """Reveal the working layer after repeated Home and Ingestion round trips."""
        extension_manager = omni.kit.app.get_app().get_extension_manager()
        previous_extensions = {
            name: extension_manager.is_extension_enabled(name)
            for name in (
                "lightspeed.trex.control.ingestcraft",
                "lightspeed.trex.viewports.ingestcraft.bundle",
            )
        }
        ingestion_context = usd.get_context(Contexts.INGEST_CRAFT.value)
        previous_stage = ingestion_context.get_stage() if ingestion_context else None
        # Keep a pre-existing stage alive if enabling Ingestion replaces the context's stage.
        stage_cache = Usd.StageCache()
        if previous_stage is not None:
            stage_cache.Insert(previous_stage)
        try:
            for _ in range(2):
                for departure, return_control, destination in (
                    ("Home", "Resume", _WindowNames.HOME_PAGE),
                    ("Ingestion", "Modding", _WindowNames.INGESTCRAFT),
                ):
                    with self.subTest(departure=departure):
                        # Keep a non-working layer selected and hide the working layer before leaving Modding.
                        manager, root_identifier, target_identifier = await self._collapse_editor_layer_root()
                        departure_button = ui_test.find(
                            f"{_WindowNames.SIDEBAR}//Frame/**/Image[*].name=='{departure}'"
                        )
                        self.assertIsNotNone(departure_button)
                        layout_loaded = asyncio.Event()
                        layout_subscription = subscribe_layout_loaded(layout_loaded.set)
                        try:
                            async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
                                await departure_button.click()
                                # Destination windows can appear before their docking layout has finished loading.
                                await layout_loaded.wait()
                                while not (
                                    (window := ui.Workspace.get_window(destination))
                                    and window.visible
                                    and (not window.docked or window.is_selected_in_dock())
                                ):
                                    await ui_test.wait_n_updates(1)
                        finally:
                            del layout_subscription

                        # Use the real Resume or Modding control to restore the Editor workspace.
                        selector = (
                            f"{_WindowNames.HOME_PAGE}//Frame/**/Button[*].text=='Resume'"
                            if return_control == "Resume"
                            else f"{_WindowNames.SIDEBAR}//Frame/**/Image[*].name=='Modding'"
                        )
                        return_button = ui_test.find(selector)
                        self.assertIsNotNone(return_button)
                        self.assertTrue(return_button.widget.enabled)
                        await return_button.click()
                        editor = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
                        async with asyncio.timeout(_EDITOR_WORKFLOW_TIMEOUT_SECONDS):
                            while not (editor.visible and (not editor.docked or editor.is_selected_in_dock())):
                                await ui_test.wait_n_updates(1)

                        # The active indicator and viewport follow the edit target without changing row selection.
                        await self._assert_editor_working_layer_revealed(manager, root_identifier, target_identifier)
        finally:
            # Release only resources acquired here, even when a navigation assertion fails.
            ingestion_context = usd.get_context(Contexts.INGEST_CRAFT.value)
            try:
                if ingestion_context and ingestion_context.get_stage() != previous_stage:
                    if previous_stage is not None:
                        await ingestion_context.attach_stage_async(previous_stage)
                    elif ingestion_context.get_stage():
                        await ingestion_context.close_stage_async()
            finally:
                for name, was_enabled in previous_extensions.items():
                    if not was_enabled and extension_manager.is_extension_enabled(name):
                        extension_manager.set_extension_enabled_immediate(name, False)
            self.assertEqual(previous_stage, ingestion_context.get_stage() if ingestion_context else None)
            self.assertEqual(
                previous_extensions,
                {name: extension_manager.is_extension_enabled(name) for name in previous_extensions},
            )

    async def _find_visible_property_add_buttons(self, minimum_count: int):
        button_selector = "**/Label[*].identifier=='item_add_button'"
        for _ in range(120):
            properties_pane = self._get_properties_pane()
            tree_view = (
                properties_pane.selection_tree_widget._tree_view
                if properties_pane is not None and properties_pane.selection_tree_widget is not None
                else None
            )
            tree_view_ref = (
                WidgetRef(tree_view, f"{_WindowNames.PROPERTIES.value}//LiveSelectionTreeView")
                if tree_view is not None
                else None
            )
            buttons = (
                [button for button in tree_view_ref.find_all(button_selector) if button.widget.visible]
                if tree_view_ref is not None
                else []
            )
            if len(buttons) >= minimum_count:
                return buttons
            await ui_test.wait_n_updates(1)
        self.fail(f"Properties pane did not expose {minimum_count} add buttons")
        return []

    async def _click_light_creator_button(self, button_name: str):
        selector = f"Light creator//Frame/**/Button[*].name=='{button_name}'"
        for _ in range(80):
            button = ui_test.find(selector)
            if button is not None and button.widget.visible:
                await button.click()
                return
            await ui_test.wait_n_updates(1)
        self.fail(f"Light creator did not expose {button_name}")

    async def test_created_stage_light_selection_survives_stage_manager_mesh_refresh(self):
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        created_light_path = "/RootNode/instances/inst_0AB745B8BEE1F16B_0/DiskLight"
        usd_context = usd.get_context()

        _LayerManagerCore().set_edit_target_layer_of_type(_LayerType.replacement)

        ui.Workspace.show_window(_WindowNames.PROPERTIES.value, True)
        ui.Workspace.show_window(_WindowNames.STAGE_MANAGER.value, True)
        properties_window = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
        self.assertIsNotNone(properties_window)
        properties_window.focus()

        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")

        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.wait_n_updates(10)
        usd_context.get_selection().set_selected_prim_paths([mesh_path], False)
        await self._wait_for_usd_selection([mesh_path])
        await self._wait_for_stage_manager_model_selection(interaction, mesh_path)

        add_buttons = await self._find_visible_property_add_buttons(2)
        await add_buttons[1].click()
        await self._click_light_creator_button("LightDisk")

        await self._wait_for_usd_selection([created_light_path], settle_frames=5)
        await ui_test.wait_n_updates(120)

        self.assertEqual([created_light_path], usd_context.get_selection().get_selected_prim_paths())

    async def test_unselect_all_with_esc_clears_stage_manager_selection(self):
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        usd_context = usd.get_context()

        ui.Workspace.show_window(_WindowNames.STAGE_MANAGER.value, True)
        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")

        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.wait_n_updates(10)
        usd_context.get_selection().set_selected_prim_paths([mesh_path], False)
        await self._wait_for_usd_selection([mesh_path])
        await self._wait_for_stage_manager_model_selection(interaction, mesh_path)

        await ui_test.emulate_keyboard_press(KeyboardInput.ESCAPE)

        await self._wait_for_usd_selection([], settle_frames=5)
        await self._wait_for_stage_manager_model_selection_paths(interaction, [])

    async def test_related_tabs_frame_without_highlighting_related_prims(self):
        """Keep exact USD selection without highlighting related rows across related tabs."""
        parent_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"
        related_mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        related_material_path = "/RootNode/Looks/mat_BC868CE5A075ABB1"
        related_tabs = (
            ("Meshes", "RemixAllMeshesInteractionPlugin", related_mesh_path),
            ("Materials", "RemixAllMaterialsInteractionPlugin", related_material_path),
            ("Categories", "RemixAllCategoriesInteractionPlugin", related_mesh_path),
        )
        usd_context = usd.get_context()
        stage = usd_context.get_stage()
        related_mesh = stage.GetPrimAtPath(related_mesh_path)
        self.assertTrue(related_mesh.IsValid())

        with Usd.EditContext(stage, stage.GetSessionLayer()):
            omni.kit.commands.execute(
                "CreateUsdAttribute",
                prim=related_mesh,
                attr_name="remix_category:world_ui",
                attr_value=True,
                attr_type=Sdf.ValueTypeNames.Bool,
            )

        prims_interaction = await self._select_stage_manager_tab("Prims", "RemixAllPrimsInteractionPlugin")
        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.human_delay()
        usd_context.get_selection().set_selected_prim_paths([parent_path], False)
        await self._wait_for_usd_selection([parent_path])
        await self._wait_for_stage_manager_model_selection(prims_interaction, parent_path)

        for display_name, interaction_name, related_path in related_tabs:
            # Switching views must preserve the user's exact USD selection without highlighting its relations.
            interaction = await self._select_stage_manager_tab(display_name, interaction_name)
            self.assertEqual([parent_path], usd_context.get_selection().get_selected_prim_paths())

            # Tab activation can precede tree publication, so wait for the known related row before checking selection.
            for _ in range(120):
                related_items = interaction.tree.model.find_items(
                    lambda item, expected_path=related_path: (
                        item.original_tree_item.data is not None and str(item.original_tree_item.path) == expected_path
                    )
                )
                if related_items:
                    break
                await ui_test.wait_n_updates(1)
            else:
                self.fail(f"{display_name} did not publish a related data-backed item")

            self.assertEqual([parent_path], usd_context.get_selection().get_selected_prim_paths())
            await self._wait_for_stage_manager_model_selection_paths(interaction, [], settle_frames=5)
            self.assertEqual([parent_path], usd_context.get_selection().get_selected_prim_paths())
            self.assertTrue(related_items)

    async def test_remove_bound_material_emitter_preserves_mesh_selection_and_creation_actions(self):
        """Keep mesh selection and both creation actions after a Materials-tab emitter removal."""
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        material_path = "/RootNode/Looks/mat_BC868CE5A075ABB1"
        context = usd.get_context("")
        stage = context.get_stage()
        session_layer = stage.GetSessionLayer()
        session_before = session_layer.ExportToString()
        edit_target = stage.GetEditTarget()
        stage.SetEditTarget(session_layer)
        section_states = []

        async def wait_for_state(condition, failure_message):
            """Wait for the observed stage or UI state without changing selection."""
            for _ in range(120):
                if condition():
                    return
                await ui_test.human_delay(1)
            self.fail(failure_message)

        async def scroll_to_control(control):
            """Keep the actual Properties control inside its owning scroll frame before clicking."""
            scroll_frame = pane._root_scrolling_frame
            control.widget.scroll_here_y(0.5)
            for _ in range(2):
                positions = []
                for _ in range(60):
                    await ui_test.human_delay(1)
                    positions.append(control.center)
                    if len(positions) >= 3 and positions[-1] == positions[-2] == positions[-3]:
                        break
                else:
                    self.fail("Expected the Properties control to stop moving")
                frame_top = scroll_frame.screen_position_y
                frame_bottom = frame_top + scroll_frame.computed_height
                if frame_top <= control.center.y <= frame_bottom:
                    return
                scroll_frame.scroll_y += control.center.y - (frame_top + frame_bottom) / 2
            self.fail("Expected the Properties control to be inside the visible pane")

        async def set_section_collapsed(header_text, section, collapsed):
            """Apply one Properties section state through its real header control."""
            if section.root.collapsed == collapsed:
                return
            header = ui_test.find(f"{_WindowNames.PROPERTIES.value}//Frame/**/Label[*].text=='{header_text}'")
            self.assertIsNotNone(header)
            await scroll_to_control(header)
            await header.click()
            await ui_test.human_delay()
            await wait_for_state(
                lambda: section.root.collapsed == collapsed,
                f"Expected the {header_text} section to have collapsed={collapsed}",
            )

        try:
            # Keep the real Properties pane open and unpinned while choosing a captured mesh row.
            ui.Workspace.show_window(_WindowNames.PROPERTIES.value, True)
            await wait_for_state(lambda: self._get_properties_pane() is not None, "Expected the live Properties pane")
            pane = self._get_properties_pane()
            self.assertFalse(pane._particle_properties_collapsable_frame.pinned)
            sections = (
                ("LAYERS", pane._layer_collapsable_frame),
                ("OBJECT PROPERTIES", pane._mesh_properties_collapsable_frame),
                ("MATERIAL PROPERTIES", pane._material_properties_collapsable_frame),
                ("PARTICLE PROPERTIES", pane._particle_properties_collapsable_frame),
            )
            section_states = [(header_text, section, section.root.collapsed) for header_text, section in sections]
            for header_text, section in sections:
                await set_section_collapsed(header_text, section, header_text != "PARTICLE PROPERTIES")

            interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
            mesh_row = await self._input_stage_manager_search(mesh_path, mesh_path)
            await self._wait_for_stage_manager_selectable_path(interaction, mesh_path)
            await mesh_row.click()
            await ui_test.human_delay()
            await self._wait_for_usd_selection([mesh_path])
            material = stage.GetPrimAtPath(material_path)
            self.assertFalse(stage.GetPrimAtPath(mesh_path).HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertFalse(material.HasAPI(PARTICLE_SCHEMA_NAME))

            # Create the bound material emitter through Properties without selecting its material row.
            properties_query = f"{_WindowNames.PROPERTIES.value}//Frame/**"
            create_frame = ui_test.find(f"{properties_query}/Frame[*].identifier=='frame_particle_create'")
            mesh_button = ui_test.find(f"{properties_query}/Button[*].identifier=='create_mesh_emitter_button'")
            material_button = ui_test.find(f"{properties_query}/Button[*].identifier=='create_material_emitter_button'")
            self.assertIsNotNone(create_frame)
            self.assertIsNotNone(mesh_button)
            self.assertIsNotNone(material_button)
            await wait_for_state(
                lambda: create_frame.widget.visible and mesh_button.widget.enabled and material_button.widget.enabled,
                "Expected both creation actions for the selected mesh",
            )
            await scroll_to_control(material_button)
            await material_button.click()
            await ui_test.human_delay()
            await wait_for_state(
                lambda: (
                    material.HasAPI(PARTICLE_SCHEMA_NAME)
                    and pane._particle_properties_widget.property_model.prim_paths == [material.GetPath()]
                ),
                "Expected Properties to create and display the bound material emitter",
            )
            self.assertEqual(context.get_selection().get_selected_prim_paths(), [mesh_path])

            # Switch views and click the material row's removal icon without selecting that row first.
            interaction = await self._select_stage_manager_tab("Materials", "RemixAllMaterialsInteractionPlugin")
            material_row = await self._input_stage_manager_search("mat_BC868CE5A075ABB1", material_path)
            await self._wait_for_stage_manager_selectable_path(interaction, material_path)
            self.assertEqual(context.get_selection().get_selected_prim_paths(), [mesh_path])
            remove_icons = []
            for _ in range(120):
                remove_icons = [
                    icon
                    for icon in ui_test.find_all(
                        f"{_WindowNames.STAGE_MANAGER}//Frame/**/Image[*].name=='DeleteParticle'"
                    )
                    if icon.widget.visible
                    and icon.widget.enabled
                    and icon.position.y <= material_row.center.y <= icon.position.y + icon.size.y
                ]
                if remove_icons:
                    break
                await ui_test.human_delay(1)
            self.assertEqual(len(remove_icons), 1, "Expected the bound material row's Remove Particle System action")
            await remove_icons[0].click()
            await ui_test.human_delay()

            # The mesh must stay selected while the unpinned pane restores both actions, before any reselection.
            for _ in range(120):
                self.assertEqual(context.get_selection().get_selected_prim_paths(), [mesh_path])
                if (
                    not material.HasAPI(PARTICLE_SCHEMA_NAME)
                    and create_frame.widget.visible
                    and mesh_button.widget.enabled
                    and material_button.widget.enabled
                    and not pane._particle_properties_widget.property_model.prim_paths
                ):
                    break
                await ui_test.human_delay(1)
            else:
                self.fail("Expected both emitter creation actions immediately after removing the material emitter")
            self.assertFalse(pane._particle_properties_collapsable_frame.pinned)
        finally:
            try:
                for header_text, section, collapsed in section_states:
                    await set_section_collapsed(header_text, section, collapsed)
            finally:
                stage.SetEditTarget(edit_target)
                session_layer.ImportFromString(session_before)

    async def test_focus_action_with_multiple_selected_prims_preserves_stage_manager_and_usd_selection(self):
        """Verify a selected row action preserves Stage Manager and USD multiselection."""
        selected_paths = [
            "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh",
            "/RootNode/meshes/mesh_CED45075A077A49A/mesh",
        ]
        usd_context = usd.get_context()

        def get_stage_manager_selection_paths():
            """Return selected Stage Manager prim paths in model order."""
            return [
                str(item.original_tree_item.data.GetPath())
                for item in interaction.tree.model.selection
                if item.original_tree_item.data and item.original_tree_item.data.IsValid()
            ]

        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.human_delay()
        usd_context.get_selection().set_selected_prim_paths(selected_paths, False)
        await self._wait_for_usd_selection(selected_paths)

        for _ in range(120):
            stage_manager_selection_before_focus = get_stage_manager_selection_paths()
            if len(stage_manager_selection_before_focus) == len(selected_paths) and set(
                stage_manager_selection_before_focus
            ) == set(selected_paths):
                break
            await ui_test.wait_n_updates(1)
        else:
            self.fail(
                f"Stage Manager selection did not settle on {selected_paths}; "
                f"got {stage_manager_selection_before_focus}"
            )

        usd_selection_before_focus = list(usd_context.get_selection().get_selected_prim_paths())

        # Use the first selected mesh row and its aligned Focus action icon.
        focus_icon = await self._find_focus_action_icon(selected_paths[0])

        # Focus requests framing without changing either selection model.
        with patch(
            "lightspeed.trex.stage_manager.plugin.widget.usd.focus_in_viewport._frame_paths_in_viewport"
        ) as mock_frame_paths_in_viewport:
            await focus_icon.click()
            await ui_test.human_delay()

        mock_frame_paths_in_viewport.assert_called_once()
        await self._wait_for_usd_selection(usd_selection_before_focus)
        await self._wait_for_stage_manager_model_selection_paths(interaction, stage_manager_selection_before_focus)
        self.assertEqual(usd_selection_before_focus, usd_context.get_selection().get_selected_prim_paths())
        self.assertEqual(stage_manager_selection_before_focus, get_stage_manager_selection_paths())

    async def test_focus_action_on_unselected_prim_selects_row_before_release(self):
        """Verify an unselected row action selects its row before release."""
        selected_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        clicked_path = "/RootNode/meshes/mesh_CED45075A077A49A/mesh"
        usd_context = usd.get_context()

        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.human_delay()
        usd_context.get_selection().set_selected_prim_paths([selected_path], False)
        await self._wait_for_usd_selection([selected_path])
        await self._wait_for_stage_manager_model_selection_paths(interaction, [selected_path])

        focus_icon = await self._find_focus_action_icon(clicked_path)
        release_time_usd_selections = []

        # Clicking an unselected row's action selects that row before the action is released.
        with patch(
            "lightspeed.trex.stage_manager.plugin.widget.usd.focus_in_viewport._frame_paths_in_viewport"
        ) as mock_frame_paths_in_viewport:
            mock_frame_paths_in_viewport.side_effect = lambda *_: release_time_usd_selections.append(
                list(usd_context.get_selection().get_selected_prim_paths())
            )
            await focus_icon.click()
            await ui_test.human_delay()

        mock_frame_paths_in_viewport.assert_called_once()
        self.assertEqual([[clicked_path]], release_time_usd_selections)
        await self._wait_for_usd_selection([clicked_path])
        await self._wait_for_stage_manager_model_selection_paths(interaction, [clicked_path])
        self.assertEqual([clicked_path], usd_context.get_selection().get_selected_prim_paths())

    async def test_asset_modifier_action_refreshes_after_modifier_changes_without_stage_edit(self):
        """Refresh the Asset Modifiers row action when a modifier registers or its source changes."""
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        settings = AssetModifierSettings()
        self.addCleanup(self._remove_scale_mesh_modifier)
        await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")

        # Without a provider extension, the row action is disabled and says why.
        icon = await self._wait_for_action_icon(
            mesh_path, "submit_asset_modifier_job_widget_image", "VectorSquareEditDisabled"
        )
        self.assertIn("No asset modifiers are installed.", icon.widget.tooltip)

        # Registering a modifier enables the action for the compatible mesh without a stage edit.
        _get_asset_modifier_factory().register_plugins([ScaleMeshTestModifier])
        settings.set_active_modifier_name(ScaleMeshTestModifier.name)
        icon = await self._wait_for_action_icon(mesh_path, "submit_asset_modifier_job_widget_image", "VectorSquareEdit")
        self.assertIn(ScaleMeshTestModifier.display_name, icon.widget.tooltip)

        # A whole-stage source runs from the Asset Modifiers window, so the row action is disabled again.
        settings.set_value(ScaleMeshTestModifier, SOURCE_INPUT, SourceGetter.ALL)
        icon = await self._wait_for_action_icon(
            mesh_path, "submit_asset_modifier_job_widget_image", "VectorSquareEditDisabled"
        )
        self.assertIn(SourceGetter.ALL.value, icon.widget.tooltip)

    @staticmethod
    def _remove_scale_mesh_modifier():
        """Unregister the test modifier and remove its settings."""
        _get_asset_modifier_factory().unregister_plugins([ScaleMeshTestModifier])
        get_settings().destroy_item(AssetModifierSettings.get_modifier_key(ScaleMeshTestModifier))
        AssetModifierSettings().set_active_modifier_name("")

    async def _wait_for_action_icon(self, prim_path: str, identifier: str, name: str) -> WidgetRef:
        """Wait until the action icon aligned with a prim row uses the expected style name.

        Args:
            prim_path: USD path identifying the Stage Manager row.
            identifier: Identifier of the action icon.
            name: Expected style name of the icon.

        Returns:
            The action icon for the requested row.
        """
        icon = None
        for _ in range(120):
            icon = self._find_aligned_action_icon(prim_path, identifier)
            if icon is not None and icon.widget.name == name:
                return icon
            await ui_test.human_delay()
        self.fail(f"The {identifier} icon for {prim_path} is {icon.widget.name if icon else 'missing'}, not {name}")
        return None

    async def test_search_filter_frames_selected_mesh(self):
        target_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh"
        await self._click_stage_manager_tab("Meshes")

        row = await self._input_stage_manager_search(target_path, target_path)
        await row.click()
        await ui_test.human_delay()
        await self._wait_for_usd_selection([target_path])

        await self._input_stage_manager_search("definitelynomatchingprimname", target_path, expected_visible=False)
        await self._wait_for_usd_selection([target_path])

        await self._input_stage_manager_search("mesh", target_path)
        await self._wait_for_usd_selection([target_path])

        await self._input_stage_manager_search("", target_path)
        await self._wait_for_usd_selection([target_path])

    async def __wait_for_search_model(self, interaction):
        """Wait for tab refresh and selection synchronization to finish."""
        async with asyncio.timeout(30):
            while True:
                tasks = (interaction._update_items_task, interaction._model_refresh_task)
                for task in tasks:
                    if task is None:
                        continue
                    try:
                        await asyncio.shield(task)
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling() or task in (
                            interaction._update_items_task,
                            interaction._model_refresh_task,
                        ):
                            raise
                        break
                else:
                    await interaction._tree_widget.wait_for_model_change_sync()
                    if tasks == (interaction._update_items_task, interaction._model_refresh_task):
                        return

    @asynccontextmanager
    async def __search_projection(self, interaction):
        """Wait for a user action to publish its replacement proxy projection."""
        publication = asyncio.Event()

        def on_model_changed(_model, item):
            if item is None:
                publication.set()

        subscription = interaction.tree.model.subscribe_item_changed_fn(on_model_changed)
        try:
            async with asyncio.timeout(30):
                yield
                await publication.wait()
                await self.__wait_for_search_model(interaction)
        finally:
            del subscription

    @asynccontextmanager
    async def __tab_search(self, interaction):
        """Commit queries and restore the previous query while the tab is still active."""
        await self.__wait_for_search_model(interaction)
        plugin = next(plugin for plugin in interaction.filters if plugin.name == "SearchFilterPlugin")
        original = plugin.search_term

        async def search(query):
            if plugin.search_term != query:
                async with self.__search_projection(interaction):
                    await self._set_stage_manager_search(query)
                self.assertEqual(plugin.search_term, query)

        try:
            await search("")
            yield search
        finally:
            await search(original)

    async def __assert_search_labels(self, model, path, text, count=1, *, prefix=""):
        """Compare the projected rows with the fields rendered for their naming paths."""
        rows = [proxy.original_tree_item for proxy in model.get_items_by_path(path)]
        rendered_name = f"{prefix}/{text}" if prefix else text
        self.assertEqual([row.display_name for row in rows], [rendered_name] * count)
        name_paths = {str(row.name_path or row.data.GetPath()) for row in rows}
        async with asyncio.timeout(30):
            while True:
                labels = [
                    label
                    for name_path in name_paths
                    for label in _find_row_name_labels(name_path)
                    if label.size.x > 0 and label.size.y > 0 and label.widget.text == text
                ]
                if len(labels) == count:
                    break
                await ui_test.human_delay()
        if prefix:
            prefix_labels = ui_test.find_all(f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*]")
            for label in labels:
                center = label.position.y + label.size.y / 2
                aligned = [
                    ref.widget.text
                    for ref in prefix_labels
                    if ref.widget.visible
                    and ref.widget.name in ("PrimNamePrefix", "PrimNamePrefixWithNickname")
                    and ref.position.y <= center <= ref.position.y + ref.size.y
                ]
                self.assertEqual(aligned, [prefix, "/"])
        return rows, labels

    def __create_search_fixtures(self, stage, reference_path, skeleton_path):
        """Add a material subset reference and a skeleton with pathless joint rows."""
        success, _ = omni.kit.commands.execute(
            "CreateReference",
            usd_context=usd.get_context(""),
            path_to=reference_path,
            asset_path=_get_test_data("usd/project_example/ingested_assets/output/good/cube_subsets.usda"),
        )
        self.assertTrue(success)
        UsdSkel.Root.Define(stage, Sdf.Path(skeleton_path).GetParentPath())
        skeleton = UsdSkel.Skeleton.Define(stage, skeleton_path)
        skeleton.CreateJointsAttr(["root", "root/SearchJoint", "root/SearchJoint/OtherLeaf", "root/SearchJointExtra"])
        skeleton.CreateBindTransformsAttr([Gf.Matrix4d(1)] * 4)
        skeleton.CreateRestTransformsAttr([Gf.Matrix4d(1)] * 4)

    async def __assert_skeleton_search_labels(self, interaction, path):
        """Search pathless joints and preserve only the ancestors of matching rows."""
        model = interaction.tree.model
        async with self.__tab_search(interaction) as search:
            # A matching skeleton does not bring along its joints. A matching joint retains its ancestors.
            for term, expected in (
                ("^SearchSkeleton$", set()),
                ("^searchjoint$", {"root", "SearchJoint"}),
                ("OtherLeaf", {"root", "SearchJoint", "OtherLeaf"}),
            ):
                await search(term)
                joints = model.find_items(lambda item: item.original_tree_item.path is None)
                self.assertEqual({item.original_tree_item.display_name for item in joints}, expected, term)
                self.assertTrue(model.get_items_by_path(path), term)

    async def __assert_mesh_search_labels(self, interaction, mesh_path, instance_path, names):
        """Search the rendered header and the composed name of a captured instance child."""
        model = interaction.tree.model
        header_path = Sdf.Path(mesh_path).GetParentPath()
        header_name = header_path.name
        child_path = f"{instance_path}/mesh"

        async with self.__tab_search(interaction) as search:
            # Find the displayed nickname prefix and select the row at its original USD path.
            await search("searchfixturedoor_0/mesh")
            _, labels = await self.__assert_search_labels(model, child_path, "mesh", prefix="SearchFixtureDoor_0")
            await labels[0].click()
            await ui_test.human_delay()
            await self._wait_for_usd_selection([child_path])

            # Browse the instance by its unchanged USD path with nicknames hidden.
            names.toggle_global()
            await search(child_path)
            await self.__assert_search_labels(model, child_path, "mesh", prefix=Sdf.Path(instance_path).name)
            await search("searchfixturedoor_0/mesh")
            self.assertEqual(model.get_item_children(None), [])
            names.toggle_global()

            # The header shows the same capture-root nickname as the instance prefix.
            await search("^SearchFixtureDoor$")
            await self.__assert_search_labels(model, mesh_path, "SearchFixtureDoor")
            names.toggle_local(header_path)
            await search(f"^{header_name}$")
            await self.__assert_search_labels(model, mesh_path, header_name)

    async def __assert_material_search_labels(self, interaction, path, names):
        """Search duplicate rows, edit their shared nickname, and toggle its visibility."""
        model = interaction.tree.model
        nickname = "SearchFixtureSubset"
        prefix = Sdf.Path(path).GetParentPath().name
        async with self.__tab_search(interaction) as search:
            # Find both occurrences by their visible nickname and save their canonical identities.
            self.assertTrue(names.set_nickname(path, nickname))
            await search(f"{prefix}/{nickname}")
            rows, _ = await self.__assert_search_labels(model, path, nickname, count=2, prefix=prefix)
            self.assertNotEqual(rows[0].parent.path, rows[1].parent.path)

            # Search the original name and verify filtering reused both canonical rows.
            names.toggle_local(path)
            await search("SubsetCube")
            restored, _ = await self.__assert_search_labels(model, path, "SubsetCube", count=2, prefix=prefix)
            self.assertEqual({id(row) for row in restored}, {id(row) for row in rows})

    async def test_search_matches_model_names_across_tabs_and_nickname_changes(self):
        """Search by what real Stage Manager rows render as nickname visibility changes."""
        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        await self.__wait_for_search_model(interaction)
        names = _get_prim_name_core_instance("")
        original_visibility = names.is_global_display_on()
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        instance_path = "/RootNode/instances/inst_0AB745B8BEE1F16B_0"
        reference_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/ref_phase_one_names"
        skeleton_path = "/RootNode/SearchRig/SearchSkeleton"
        try:
            # Create real rows to search and nickname the capture root used by the instance prefix.
            if not original_visibility:
                names.toggle_global()
            async with self.__search_projection(interaction):
                self.__create_search_fixtures(usd.get_context("").get_stage(), reference_path, skeleton_path)
            self.assertTrue(names.set_nickname(Sdf.Path(mesh_path).GetParentPath(), "SearchFixtureDoor"))

            # Restore the Prims query and its filtered rows after searching in Lights.
            light_path = "/RootNode/instances/inst_FEE1DEADF00D0001_0/TransferWorkflowLight"
            prims = await self._select_stage_manager_tab("Prims", "RemixAllPrimsInteractionPlugin")
            async with self.__tab_search(prims) as search_prims:
                self.assertTrue(prims.tree.model.get_items_by_path(light_path))
                await search_prims("mesh")
                try:
                    lights = await self._select_stage_manager_tab("Lights", "RemixAllLightsInteractionPlugin")
                    async with self.__tab_search(lights) as search_lights:
                        await search_lights("TransferWorkflowLight")
                        rows = lights.tree.model.get_items_by_path(light_path)
                        self.assertEqual(
                            [row.original_tree_item.display_name for row in rows], ["TransferWorkflowLight"]
                        )
                finally:
                    await self._select_stage_manager_tab("Prims", "RemixAllPrimsInteractionPlugin")

                await self.__wait_for_search_model(prims)
                field = await self._get_stage_manager_search_field()
                self.assertEqual(field.widget.model.get_value_as_string(), "mesh")
                rows = prims.tree.model.get_items_by_path(mesh_path)
                self.assertEqual([row.original_tree_item.display_name for row in rows], ["mesh"])
                self.assertFalse(prims.tree.model.get_items_by_path(light_path))

            # Check pathless joints, composed mesh names, and duplicate material rows.
            interaction = await self._select_stage_manager_tab("Skeletons", "RemixAllSkeletonsInteractionPlugin")
            await self.__assert_skeleton_search_labels(interaction, skeleton_path)
            interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
            await self.__assert_mesh_search_labels(interaction, mesh_path, instance_path, names)
            interaction = await self._select_stage_manager_tab("Materials", "RemixAllMaterialsInteractionPlugin")
            await self.__assert_material_search_labels(interaction, f"{reference_path}/SubsetCube", names)
        finally:
            # A global change clears the path visibility override left by the Materials check.
            names.toggle_global()
            if names.is_global_display_on() != original_visibility:
                names.toggle_global()

    async def test_active_search_applies_again_after_nickname_change(self):
        """Apply the active Meshes search again after a nickname edit in the Selection Tree."""
        asset_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"
        mesh_path = f"{asset_path}/mesh"
        instance_path = "/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"
        old_nickname = "QA Mesh"
        query = "QA Search"
        usd_context = usd.get_context("")
        stage = usd_context.get_stage()
        names = _get_prim_name_core_instance("")
        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        model = interaction.tree.model

        # Show the asset's nickname and select its instance to expose the asset in the Selection Tree.
        if not names.is_global_display_on():
            names.toggle_global()
        if not names.is_nickname_shown(asset_path):
            names.toggle_local(asset_path)
        try:
            self.assertTrue(names.set_nickname(asset_path, old_nickname))
            async with self.__tab_search(interaction) as search:
                usd_context.get_selection().set_selected_prim_paths([instance_path], False)
                await self._wait_for_usd_selection([instance_path])

                # Submit a query that does not match the current nickname.
                await search(query)
                self.assertEqual(model.visible_items_count, 0)

                # Save the new nickname in the Selection Tree. Do not submit the search again.
                selector = f"{_WindowNames.PROPERTIES.value}//Frame/**"
                for _ in range(120):
                    asset_row = next(
                        (
                            row
                            for row in ui_test.find_all(f"{selector}/Label[*].identifier=='item_asset'")
                            if row.widget.visible
                            and row.widget.tooltip == asset_path
                            and row.widget.text == old_nickname
                        ),
                        None,
                    )
                    if asset_row:
                        break
                    await ui_test.human_delay()
                else:
                    self.fail(f"Selection Tree did not show {asset_path} as {old_nickname!r}")

                await ui_test.emulate_mouse_move_and_click(asset_row.center, double=True)
                await ui_test.human_delay()
                await ui_test.emulate_keyboard_press(KeyboardInput.HOME)
                await ui_test.emulate_keyboard_press(KeyboardInput.END, KEYBOARD_MODIFIER_FLAG_SHIFT)
                await ui_test.emulate_char_press(query)
                await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
                await ui_test.human_delay()
                self.assertEqual(names.get_nickname(asset_path), query, "Selection Tree did not save the nickname")

                # Wait for the published result. Kit can retain widgets for rows that the query removes.
                for _ in range(120):
                    if model.get_items_by_path(mesh_path):
                        break
                    await ui_test.human_delay()
                else:
                    self.fail(f"Active Meshes search did not show {asset_path} as {query!r} after the nickname changed")
                await self.__assert_search_labels(model, mesh_path, query)
                self.assertFalse(model.get_items_by_path(_TARGET_MESH_PATH), "Search showed an unrelated mesh")
        finally:
            # Remove the nickname from the fixture's root layer after the search scope restores the query.
            with Usd.EditContext(stage, stage.GetRootLayer()):
                stage.GetPrimAtPath(asset_path).RemoveProperty("nickname")

    async def test_ctrl_a_with_mouse_outside_stage_manager_selects_all_mesh_tab_prims(self):
        """Select the active tab's published items after the pointer leaves its frame."""
        await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")

        await self._input_stage_manager_search("", _TARGET_MESH_PATH)
        await self._press_ctrl_a_outside_stage_manager()

        await self._wait_for_usd_selection(_MESH_TAB_SELECTION_PATHS)

    async def test_select_all_with_ctrl_a_with_light_filter_selects_retained_prims(self):
        interaction = await self._select_stage_manager_tab("Prims", "RemixAllPrimsInteractionPlugin")
        await self._set_stage_manager_search("")
        await self._wait_for_stage_manager_selectable_path(interaction, _TARGET_MESH_PATH)
        unfiltered_paths = {item.original_tree_item.path for item in interaction.tree.model.iter_selectable_items()}
        self.assertTrue(unfiltered_paths)

        tree = ui_test.find(
            f"{_WindowNames.PROPERTIES.value}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'"
        )
        self.assertIsNotNone(tree)

        async def wait_for_properties_selection(minimum_count):
            for _ in range(80):
                count = len(tree.widget.selection)
                if count == minimum_count or (minimum_count > 0 and count > minimum_count):
                    return
                await ui_test.human_delay()
            self.fail(f"Properties selection did not reach {minimum_count} rows; got {count}")

        # Captured reference meshes have a corresponding Properties selection row.
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        row = await self._input_stage_manager_search(mesh_path, mesh_path)
        await row.click()
        await ui_test.human_delay()
        await self._wait_for_usd_selection([mesh_path])
        await wait_for_properties_selection(1)
        await self._set_stage_manager_search("")
        await self._wait_for_stage_manager_selectable_paths(interaction, unfiltered_paths)
        initial_count = len(tree.widget.selection)
        await self._press_ctrl_a_outside_stage_manager()
        await self._wait_for_usd_selection(unfiltered_paths)
        await wait_for_properties_selection(initial_count + 1)

        # Clearing and selecting again must update both panes after the unfiltered bulk selection.
        await ui_test.emulate_keyboard_press(KeyboardInput.ESCAPE)
        await ui_test.human_delay()
        await self._wait_for_usd_selection([])
        await wait_for_properties_selection(0)
        row = await self._input_stage_manager_search(mesh_path, mesh_path)
        await row.click()
        await ui_test.human_delay()
        await self._wait_for_usd_selection([mesh_path])
        await wait_for_properties_selection(1)
        await self._set_stage_manager_search("")
        await self._wait_for_stage_manager_selectable_paths(interaction, unfiltered_paths)

        await self._set_stage_manager_light_filter(interaction, True)

        try:
            await self._wait_for_stage_manager_selectable_paths(interaction, _LIGHT_FILTER_SELECTION_PATHS)
            await self._press_ctrl_a_outside_stage_manager()
            await self._wait_for_usd_selection(_LIGHT_FILTER_SELECTION_PATHS)
        finally:
            await self._set_stage_manager_light_filter(interaction, False)
            await self._wait_for_stage_manager_selectable_paths(interaction, unfiltered_paths)

    async def test_select_all_with_ctrl_a_with_empty_search_result_clears_selection(self):
        await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        usd.get_context().get_selection().set_selected_prim_paths([_TARGET_MESH_INSTANCE_PATH], False)
        await self._wait_for_usd_selection([_TARGET_MESH_INSTANCE_PATH])

        await self._input_stage_manager_search(
            "definitelynomatchingprimname", _TARGET_MESH_PATH, expected_visible=False
        )
        try:
            await self._press_ctrl_a_outside_stage_manager()
            await self._wait_for_usd_selection([])
        finally:
            await self._input_stage_manager_search("", _TARGET_MESH_PATH)

    async def test_ctrl_a_in_search_field_selects_text_without_changing_prim_selection(self):
        await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        await self._input_stage_manager_search("mesh", _TARGET_MESH_PATH)

        search_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/StringField[*].identifier=='search_field'"
        search_fields = [field for field in ui_test.find_all(search_selector) if field.widget.visible]
        self.assertEqual(1, len(search_fields))
        usd.get_context().get_selection().set_selected_prim_paths([_TARGET_MESH_INSTANCE_PATH], False)
        await self._wait_for_usd_selection([_TARGET_MESH_INSTANCE_PATH], settle_frames=5)

        await search_fields[0].click()
        await ui_test.human_delay()
        await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
        await ui_test.human_delay()
        await ui_test.emulate_keyboard_press(KeyboardInput.DEL)
        await ui_test.human_delay()
        self.assertEqual("", search_fields[0].widget.model.get_value_as_string())
        await self._wait_for_usd_selection([_TARGET_MESH_INSTANCE_PATH], settle_frames=5)
        await self._input_stage_manager_search("", _TARGET_MESH_INSTANCE_PATH)

    async def test_switching_tabs_after_ctrl_a_preserves_mesh_selection(self):
        await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")

        await self._input_stage_manager_search("", _TARGET_MESH_PATH)
        await self._press_ctrl_a_outside_stage_manager()
        await self._wait_for_usd_selection(_MESH_TAB_SELECTION_PATHS)

        await self._select_stage_manager_tab("Lights", "RemixAllLightsInteractionPlugin")
        await self._wait_for_usd_selection(_MESH_TAB_SELECTION_PATHS)

    async def test_select_shaderless_material_preserves_empty_editor_and_watches(self):
        """Select mixed materials through Stage Manager while retaining material watches."""
        stage = usd.get_context("").get_stage()
        material_path = Sdf.Path("/RootNode/Looks/mat_BC868CE5A075ABB1")
        shaderless_path = Sdf.Path("/RootNode/Looks/mat_BC868CE5A075ABB2")
        shader_path = material_path.AppendChild("Shader")
        self.assertFalse(stage.GetPrimAtPath(shaderless_path))
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            UsdShade.Material.Define(stage, shaderless_path)

        try:
            # Selecting the existing material must populate the actual Properties editor.
            await self._select_stage_manager_tab("Materials", "RemixAllMaterialsInteractionPlugin")
            row = await self._input_stage_manager_search("mat_BC868CE5A075ABB", str(material_path))
            await row.click()
            await ui_test.human_delay()
            await self._wait_for_usd_selection([str(material_path)])
            pane = self._get_properties_pane()
            self.assertIsNotNone(pane)
            self.assertFalse(pane._material_properties_collapsable_frame.root.collapsed)
            model = pane._material_properties_widget._material_properties_widget.property_model
            for _ in range(120):
                if model.prim_paths == [shader_path, material_path] and model.get_all_items(include_hidden=True):
                    break
                await ui_test.human_delay(1)
            else:
                self.fail("Selected material did not populate the Properties editor")

            # Ctrl-click the shaderless material to edit both through the real selection path.
            rows = [
                row
                for row in ui_test.find_all(
                    f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*].identifier=='nickname_field'"
                )
                if row.widget.visible and row.widget.tooltip == str(shaderless_path)
            ]
            self.assertEqual(len(rows), 1)
            async with ui_test.KeyDownScope(KeyboardInput.LEFT_CONTROL):
                await rows[0].click()
                await ui_test.human_delay()
            await ui_test.human_delay()
            await self._wait_for_usd_selection([str(material_path), str(shaderless_path)])
            expected_paths = [shader_path, material_path, shaderless_path]
            for _ in range(120):
                if set(model.prim_paths) == set(expected_paths) and not model.get_all_items(include_hidden=True):
                    break
                await ui_test.human_delay(1)
            else:
                self.fail("Mixed material selection did not clear the editor and retain material watches")

            self.assertEqual(model.get_all_items(include_hidden=True), [])
            self.assertCountEqual(model.prim_paths, expected_paths)
            self.assertEqual(model.prim_paths.index(shader_path) + 1, model.prim_paths.index(material_path))
        finally:
            try:
                usd.get_context("").get_selection().clear_selected_prim_paths()
                await ui_test.human_delay()
                await self._set_stage_manager_search("")
            finally:
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    stage.RemovePrim(shaderless_path)
                await ui_test.human_delay()

    async def test_material_properties_update_stage_manager_should_not_refresh(self):
        selection_prim_path = (
            "/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"
        )
        editor_prim_path = (
            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01"
        )
        editor_prim_label = "Cube_01"
        usd_context = usd.get_context()

        # Bring up the Properties pane, then select the same instance a user would select in the stage.
        ui.Workspace.show_window(_WindowNames.PROPERTIES.value, True)
        properties_window = ui.Workspace.get_window(_WindowNames.PROPERTIES.value)
        self.assertIsNotNone(properties_window)
        properties_window.focus()

        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.wait_n_updates(10)
        usd_context.get_selection().set_selected_prim_paths([selection_prim_path], False)
        await ui_test.wait_n_updates(20)
        await ui_test.human_delay(human_delay_speed=5)

        checkbox_selector = (
            f"{_WindowNames.PROPERTIES.value}//Frame/**/CheckBox[*].identifier=='{editor_prim_path}.doubleSided'"
        )
        # Walk the visible Properties tree until the target mesh editor is open and its material checkbox is exposed.
        for _ in range(80):
            visible_checkboxes = [widget for widget in ui_test.find_all(checkbox_selector) if widget.widget.visible]
            if visible_checkboxes:
                break

            item_prims = [
                widget
                for widget in ui_test.find_all(
                    f"{_WindowNames.PROPERTIES.value}//Frame/**/Label[*].identifier=='item_prim'"
                )
                if widget.widget.visible
            ]
            if len(item_prims) >= 2:
                self.assertEqual(editor_prim_label, item_prims[-1].widget.text)
                await item_prims[-1].click()
                await ui_test.human_delay(human_delay_speed=5)
            else:
                expand_buttons = [
                    widget
                    for widget in ui_test.find_all(
                        f"{_WindowNames.PROPERTIES.value}//Frame/**/Image[*].identifier=='Expand'"
                    )
                    if widget.widget.visible
                ]
                if expand_buttons:
                    await expand_buttons[0].click()
                    await ui_test.human_delay(human_delay_speed=5)
            await ui_test.human_delay(human_delay_speed=5)
        else:
            self.fail(f"Properties pane did not expose {editor_prim_path}.doubleSided")

        stage = usd_context.get_stage()
        prim = stage.GetPrimAtPath(editor_prim_path)
        original_value = prim.GetAttribute("doubleSided").Get()
        selection_before_property_edit = usd_context.get_selection().get_selected_prim_paths()
        self.assertTrue(selection_before_property_edit)
        core = _get_stage_manager_core_instance()
        self.assertIsNotNone(core)
        interaction = core.get_active_interaction()
        self.assertIsNotNone(interaction)

        def has_valid_prim(item):
            original_item = item.original_tree_item
            return original_item.data and original_item.data.IsValid()

        stage_manager_paths_before = set()
        for item in interaction.tree.model.find_items(has_valid_prim):
            original_item = item.original_tree_item
            stage_manager_paths_before.add(str(original_item.data.GetPath()))

        # Click the real checkbox. This authors USD through the Properties UI and should not rebuild Stage Manager.
        visible_checkboxes = [widget for widget in ui_test.find_all(checkbox_selector) if widget.widget.visible]
        self.assertTrue(visible_checkboxes)
        checkbox = visible_checkboxes[0]

        await ui_test.emulate_mouse_move(checkbox.position + Vec2(3, 3))
        await ui_test.human_delay()
        await ui_test.emulate_mouse_click()
        await ui_test.human_delay()

        for _ in range(40):
            if prim.GetAttribute("doubleSided").Get() != original_value:
                break
            await ui_test.wait_n_updates(2)
        else:
            self.fail("Properties pane checkbox did not change the USD value")

        # The material property changed, but the active selection and Stage Manager item set should remain stable.
        await self._wait_for_usd_selection(selection_before_property_edit, settle_frames=5)
        await ui_test.wait_n_updates(5)
        stage_manager_paths_after = set()
        for item in interaction.tree.model.find_items(has_valid_prim):
            original_item = item.original_tree_item
            stage_manager_paths_after.add(str(original_item.data.GetPath()))
        self.assertEqual(stage_manager_paths_before, stage_manager_paths_after)

    async def test_custom_tag_assignment_updates_active_stage_manager_tab(self):
        selection_prim_path = (
            "/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"
        )
        usd_context = usd.get_context()
        stage = usd_context.get_stage()
        prim = stage.GetPrimAtPath(selection_prim_path)
        self.assertTrue(prim.IsValid())

        # Create a real tag before opening the tag-grouped view, so the active tree starts without the prim assigned.
        tags_core = _CustomTagsCore()
        tag_path = tags_core.get_unique_tag_path("Codex_Refresh_Tag", existing_tag_paths=tags_core.get_all_tags())
        tag_name = tags_core.get_tag_name(tag_path)
        self.assertIsNotNone(tag_name)
        tags_core.create_tag(tag_name, use_undo_group=False)
        await ui_test.wait_n_updates(10)

        # Switch to the real Stage Manager Custom Tags tab and wait for its initial tree build.
        interaction = await self._select_stage_manager_tab("Custom Tags", "RemixAllTagsInteractionPlugin")
        for _ in range(80):
            if not self._find_tagged_items(interaction, selection_prim_path, tag_name):
                break
            await ui_test.wait_n_updates(2)
        else:
            self.fail(f"{selection_prim_path} already had tag {tag_name}")

        # Assign the tag through the same USD collection command path used by the tag editing UI.
        tags_core.add_tag_to_prim(selection_prim_path, tag_path)

        # The active Custom Tags tab must rebuild its context items, not only dirty existing widgets.
        for _ in range(120):
            if self._find_tagged_items(interaction, selection_prim_path, tag_name):
                break
            await ui_test.wait_n_updates(2)
        else:
            self.fail(f"Stage Manager did not refresh {tag_name} membership for {selection_prim_path}")

    async def test_nickname_editor_keeps_draft_when_another_nickname_changes(self):
        """Keep the typed text in an open nickname editor when another nickname changes."""
        # Arrange
        interaction = await self._select_stage_manager_tab("Meshes", "RemixAllMeshesInteractionPlugin")
        for _ in range(3):  # Expand the nested levels as they appear
            for item in interaction.tree.model.find_items(lambda _item: True):
                interaction._tree_widget.set_expanded(item, True, False)
            await ui_test.human_delay(10)
        stage = usd.get_context().get_stage()
        light = stage.GetPrimAtPath("/RootNode/lights/light_0FBF0D906770A019")
        # Author the nickname first, so that the edit below changes a value and does not create the root-layer spec.
        with Usd.EditContext(stage, stage.GetRootLayer()):
            light_nickname = light.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True)
            light_nickname.Set("Light")
        await ui_test.human_delay(10)

        label_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/Label[*].identifier=='nickname_field'"
        editor_selector = f"{_WindowNames.STAGE_MANAGER}//Frame/**/StringField[*].identifier=='nickname_field'"
        editor = None
        for label in reversed([label for label in ui_test.find_all(label_selector) if label.widget.visible]):
            await label.double_click()
            await ui_test.human_delay(5)
            editors = [field for field in ui_test.find_all(editor_selector) if field.widget.visible]
            if editors:
                editor = editors[0]
                break
        self.assertIsNotNone(editor, "No editable Stage Manager row opened an editor")
        editor.widget.model.set_value("Draft")

        # Act
        with Usd.EditContext(stage, stage.GetRootLayer()):
            light_nickname.Set("Renamed Light")
        await ui_test.human_delay(30)

        # Assert
        values = [
            field.widget.model.get_value_as_string()
            for field in ui_test.find_all(editor_selector)
            if field.widget.visible
        ]
        self.assertEqual(["Draft"], values)
