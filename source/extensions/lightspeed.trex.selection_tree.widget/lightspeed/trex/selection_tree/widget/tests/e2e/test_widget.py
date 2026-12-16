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

import asyncio
import os
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

import carb.input
import carb.settings
import omni.kit.app
import omni.kit.clipboard
import omni.kit.undo
import omni.ui as ui
import omni.usd
from carb.input import KeyboardEventType, KeyboardInput
from lightspeed.common import constants as _constants
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.asset_replacements.core.shared import Setup
from lightspeed.trex.selection_tree.widget import SetupUI as _SetupUI
from lightspeed.trex.selection_tree.widget.selection_tree.model import ItemAsset as _ItemAsset
from lightspeed.trex.selection_tree.widget.selection_tree.model import ItemInstance as _ItemInstance
from lightspeed.trex.selection_tree.widget.selection_tree.model import ItemPrim as _ItemPrim
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.utils.common import path_utils as _path_utils
from omni.flux.utils.tests.context_managers import open_test_project
from omni.flux.utils.tests.menu import wait_for_menu_items
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.flux.validator.factory import BASE_HASH_KEY
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import arrange_windows, open_stage
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux


_NICKNAME_PROTOTYPE_PATH = (
    "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01"
)


class TestSelectionTreeWidget(AsyncTestCase):
    _WINDOW_TITLE_PREFIX = "TestSelectionTreeUI"
    _PROJECT_PATH = "usd/project_example/combined.usda"
    _SELECTION_TIMEOUT_SECONDS = 10
    _PROMPT_WINDOW_TITLES = {
        _constants.ASSET_NEED_INGEST_WINDOW_TITLE,
        _constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE,
        "##restore",
        "Light creator",
        "Select a reference file",
    }

    # Before running each test
    async def setUp(self):
        self._window_title = f"{self._WINDOW_TITLE_PREFIX}_{self._testMethodName}"
        self._window = None
        self._wid = None
        self._selection_subscription = None
        await self.__cleanup_windows()
        await arrange_windows()
        await open_stage(_get_test_data(self._PROJECT_PATH))
        # be sure that the replacement layer is the target layer
        layer_manager = _LayerManagerCore()
        layer_manager.set_edit_target_layer_of_type(_LayerType.replacement)

    # After running each test
    async def tearDown(self):
        self._selection_subscription = None
        if self._wid is not None:
            self._wid.destroy()
            self._wid = None
        if self._window is not None:
            self._window.destroy()
            self._window = None
        await self.__cleanup_windows()

    async def __wait_for_tree_row(
        self, window_title: str, path: str, identifier: str = "item_prim", *, text: str | None = None
    ) -> ui_test.WidgetRef:
        selector = f"{window_title}//Frame/**/Label[*].identifier=='{identifier}'"

        async with asyncio.timeout(self._SELECTION_TIMEOUT_SECONDS):
            while True:
                for row in ui_test.find_all(selector):
                    label = row.widget
                    if (
                        label.tooltip == str(path)
                        and (text is None or label.text == text)
                        and label.visible
                        and label.computed_width > 0
                        and label.computed_height > 0
                    ):
                        return row
                await omni.kit.app.get_app().next_update_async()

    async def __setup_widget(self, height=800):
        window = ui.Window(self._window_title, height=height, width=400)
        _SetupUI.DEFAULT_TREE_FRAME_HEIGHT = height - 100
        with window.frame:
            wid = _SetupUI("")
            wid.show(True)

        await ui_test.human_delay(human_delay_speed=1)

        self._window = window
        self._wid = wid
        return window, wid

    async def __cleanup_windows(self):
        for other_window in list(ui.Workspace.get_windows()):
            title = other_window.title
            if title in self._PROMPT_WINDOW_TITLES and other_window.visible:
                prompt_dialog_window = ui_test.find(title)
                if prompt_dialog_window:
                    prompt_dialog_window.widget.destroy()

        for _ in range(2):
            await omni.kit.app.get_app().next_update_async()

    async def __destroy(self, window, wid):
        wid.destroy()
        window.destroy()
        if wid is self._wid:
            self._wid = None
        if window is self._window:
            self._window = None

        # destroy prompt dialogs to avoid unwanted references
        await self.__cleanup_windows()

    async def test_select_one_prim_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertFalse(item_prims)

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)

        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")

        self.assertEqual(len(item_prims), 2)  # the ref item + the prim item
        self.assertEqual(len(item_assets), 1)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 0)  # we didn't expand the instance group

        await self.__destroy(_window, _wid)

    async def test_nested_mesh_name_keeps_its_owner_item(self):
        """Keep the owning mesh selected for hash-shaped child names in prototypes and instances."""
        async with open_test_project(self._PROJECT_PATH):
            # Add hash-shaped children to the source mesh. Neither child is a separate asset owner.
            context = omni.usd.get_context("")
            owner_path = "/RootNode/meshes/mesh_BAC90CAA733B0859"
            instance_path = "/RootNode/instances/inst_BAC90CAA733B0859_0"
            mesh_names = ("mesh_0123456789ABCDEF", "mesh_0123456789ABCDEF_1_2")
            source_stage = Usd.Stage.Open(context.get_stage().GetRootLayer().ComputeAbsolutePath("./sources/cube.usda"))
            for name in mesh_names:
                UsdGeom.Mesh.Define(source_stage, source_stage.GetDefaultPrim().GetPath().AppendChild(name))
            source_stage.GetRootLayer().Save()
            del source_stage

            # Open the tree and wait for its non-empty selection updates.
            window, widget = await self.__setup_widget()
            selection_changed = asyncio.Event()
            self._selection_subscription = widget.subscribe_tree_selection_changed(
                lambda items: selection_changed.set() if items else None
            )
            try:
                for name in mesh_names:
                    for prefix in (owner_path, instance_path):
                        selected_path = f"{prefix}/ref_c89e0497f4ff4dc4a7b70b79c85692da/{name}"
                        with self.subTest(selected_path=selected_path):
                            # Select each child and check that the tree keeps the capture asset and its instance.
                            selection_changed.clear()
                            context.get_selection().set_selected_prim_paths([selected_path], False)
                            await asyncio.wait_for(selection_changed.wait(), timeout=self._SELECTION_TIMEOUT_SECONDS)
                            self.assertEqual(
                                [item.path for item in widget._tree_model.get_item_children_type(_ItemAsset)],
                                [owner_path],
                            )
                            self.assertEqual([item.path for item in widget.get_instance_selection()], [instance_path])
            finally:
                self._selection_subscription = None
                await self.__destroy(window, widget)

    async def test_select_mesh_under_same_name_asset_root_selects_full_instance_path(self):
        """Select the instance mesh with its full path when the asset holds a prim with the capture mesh name."""
        async with open_test_project(self._PROJECT_PATH):
            # Author a replacement with a child that has the capture mesh name and contains a Cube.
            context = omni.usd.get_context("")
            stage = context.get_stage()
            mesh_hash = "0AB745B8BEE1F16B"
            owner_path = f"/RootNode/meshes/mesh_{mesh_hash}"
            asset_path = stage.GetRootLayer().ComputeAbsolutePath("./nested_mesh_name.usda")
            asset_stage = Usd.Stage.CreateNew(asset_path)
            asset_stage.SetDefaultPrim(UsdGeom.Xform.Define(asset_stage, "/XForms").GetPrim())
            UsdGeom.Xform.Define(asset_stage, f"/XForms/mesh_{mesh_hash}")
            UsdGeom.Mesh.Define(asset_stage, f"/XForms/mesh_{mesh_hash}/Cube")
            asset_stage.GetRootLayer().Save()
            del asset_stage

            # Add the reference to the project's replacements layer, as the selection tree does.
            replacement_layer = Sdf.Layer.FindRelativeToLayer(stage.GetRootLayer(), "./replacements.usda")
            self.assertIsNotNone(replacement_layer)
            stage.SetEditTarget(Usd.EditTarget(replacement_layer))
            _, reference_path = Setup("").add_new_reference(
                stage, Sdf.Path(owner_path), asset_path, Setup.get_ref_default_prim_tag(), replacement_layer
            )
            self.assertIsNotNone(replacement_layer.GetPrimAtPath(reference_path))
            nested_path = f"{reference_path}/mesh_{mesh_hash}"
            prototype_mesh_path = f"{nested_path}/Cube"
            suffix = prototype_mesh_path.removeprefix(owner_path)
            instance_mesh_path = f"/RootNode/instances/inst_{mesh_hash}_0{suffix}"

            # Use stage selection to expand the reference. Ignore empty updates while the tree rebuilds.
            window, widget = await self.__setup_widget()
            selection_changed = asyncio.Event()
            self._selection_subscription = widget.subscribe_tree_selection_changed(
                lambda items: selection_changed.set() if items else None
            )
            try:
                context.get_selection().set_selected_prim_paths([prototype_mesh_path], False)
                await asyncio.wait_for(selection_changed.wait(), timeout=self._SELECTION_TIMEOUT_SECONDS)

                # Select the parent first so the next click changes selection. Find each row after the last change.
                for path in (nested_path, prototype_mesh_path):
                    row = await self.__wait_for_tree_row(window.title, path)
                    selection_changed.clear()
                    await row.click()
                    await ui_test.human_delay()
                    await asyncio.wait_for(selection_changed.wait(), timeout=self._SELECTION_TIMEOUT_SECONDS)

                # The Cube selection must keep the full path below the capture instance.
                self.assertEqual(context.get_selection().get_selected_prim_paths(), [instance_mesh_path])
                self.assertTrue(stage.GetPrimAtPath(instance_mesh_path).IsValid())
            finally:
                self._selection_subscription = None
                await self.__destroy(window, widget)
                omni.kit.undo.clear_history()

    async def test_click_nested_light_instance_selects_its_exact_path(self):
        """Select a nested light instance without appending its name again."""
        # Add a nested light with a stage light child so the tree has two different rows to select.
        context = omni.usd.get_context("")
        await context.new_stage_async()
        stage = context.get_stage()
        instance_path = "/RootNode/lights/light_AAAAAAAAAAAAAAAA/light_BBBBBBBBBBBBBBBB"
        UsdLux.SphereLight.Define(stage, instance_path)
        child_path = f"{instance_path}/DiskLight"
        UsdLux.DiskLight.Define(stage, child_path)

        # Select the child on the stage to expand its light instance in the tree.
        window, widget = await self.__setup_widget()
        try:
            context.get_selection().set_selected_prim_paths([child_path], False)
            row = await self.__wait_for_tree_row(window.title, instance_path, identifier="item_instance")

            # Click only the light instance. The stage must select the light without duplicating its name.
            await row.click()
            await ui_test.human_delay()
            self.assertEqual(context.get_selection().get_selected_prim_paths(), [instance_path])
        finally:
            await self.__destroy(window, widget)
            await context.close_stage_async()

    async def test_select_one_prim_light(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertFalse(item_prims)

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/lights/light_9907D0B07D040077"], False)

        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")

        self.assertEqual(len(item_prims), 0)  # the ref item
        self.assertEqual(len(item_assets), 1)
        self.assertEqual(len(item_add_buttons), 1)  # add ref + add light
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 1)  # for light, instance are selected by default

        await self.__destroy(_window, _wid)

    async def test_select_one_prim_instance(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertFalse(item_prims)

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False)

        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")

        self.assertEqual(len(item_prims), 2)  # the ref item + the prim item
        self.assertEqual(len(item_assets), 1)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 1)  # because we selected the instance, the instance is shown

        await self.__destroy(_window, _wid)

    async def test_select_one_prim_instance_mesh_light(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertFalse(item_prims)

        usd_context.get_selection().set_selected_prim_paths(
            [
                "/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh",
                "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh",
                "/RootNode/lights/light_9907D0B07D040077",
            ],
            False,
        )

        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")

        self.assertEqual(len(item_prims), 2)  # the ref item + the prim item
        self.assertEqual(len(item_assets), 2)
        self.assertEqual(len(item_add_buttons), 3)
        self.assertEqual(len(item_groups), 2)
        self.assertEqual(len(item_instances), 2)

        await self.__destroy(_window, _wid)

    async def test_select_two_prim(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertFalse(item_prims)

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh", "/RootNode/meshes/mesh_CED45075A077A49A/mesh"], False
        )

        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")

        # The selected CED mesh includes one nested referenced light prim.
        self.assertEqual(len(item_prims), 5)
        self.assertEqual(len(item_assets), 2)
        self.assertEqual(len(item_add_buttons), 4)
        self.assertEqual(len(item_groups), 2)
        self.assertEqual(len(item_instances), 0)  # we didn't expand the instance group

        await self.__destroy(_window, _wid)

    async def test_select_two_prim_expand_one_inst_group(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh", "/RootNode/meshes/mesh_CED45075A077A49A/mesh"], False
        )

        await ui_test.human_delay(human_delay_speed=3)
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        branch_instance_meshes = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='Expand'")

        self.assertEqual(len(item_instances), 0)  # we didn't expand the instance group
        # The selected CED mesh includes one extra expander for the nested referenced light hierarchy.
        self.assertEqual(len(branch_instance_meshes), 7)

        await branch_instance_meshes[2].click()
        await ui_test.human_delay(human_delay_speed=1)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 1)

        await self.__destroy(_window, _wid)

    async def test_delete_one_ref_from_selected_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        delete_ref_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='delete_reference'")

        # delete
        await delete_ref_image.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_prims), 0)

        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 1)

        await self.__destroy(_window, _wid)

    @unittest.skip("`Duplicate` trips because `/deps` assets not yet considered as within project dir - REMIX-4099")
    async def test_duplicate_one_ref_from_selected_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # ref item + prim

        duplicate_ref_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].name=='Duplicate'")

        # duplicate
        await duplicate_ref_image.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_prims), 3)  # 2 ref items + 1 prim

        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 1)

        expand_icon = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='Expand'")
        self.assertEqual(len(expand_icon), 4)
        # expand
        await expand_icon[1].click()
        await ui_test.human_delay(human_delay_speed=3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 4)  # 2 ref items + 2 prims

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # ref item + 1 prim

        # redo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 3)  # 2 ref items + 1 prim

        await self.__destroy(_window, _wid)

    async def test_delete_one_ref_from_selected_instance(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        delete_ref_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='delete_reference'")

        # delete
        await delete_ref_image.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_prims), 0)

        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)
        self.assertEqual(len(item_instances), 1)

        await self.__destroy(_window, _wid)

    async def test_append_and_delete_one_ref(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 0)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(50)
        asset_path = _get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(50)

        await select_button.click()
        await ui_test.human_delay()

        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )

        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNone(ignore_ingestion_button)
        self.assertIsNone(cancel_ingestion_button)

        delete_ref_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_reference'")

        # delete
        await max(delete_ref_images, key=lambda image: image.center.y).click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 2)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(
            len(item_prims),
            6,
            (
                f"Expected restored references to stay expanded after undo; "
                f"selection={usd_context.get_selection().get_selected_prim_paths()}, "
                f"visible={[item.widget.text for item in item_prims]}"
            ),
        )

        # undo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(len(item_prims), 2)

        await self.__destroy(_window, _wid)

    async def test_append_and_delete_captured_ref(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 0)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(50)
        asset_path = _get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(50)

        await select_button.click()
        await ui_test.human_delay()

        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )

        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNone(ignore_ingestion_button)
        self.assertIsNone(cancel_ingestion_button)

        delete_ref_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_reference'")

        # delete
        await delete_ref_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 5)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)

        # test that the selections in the usd context are correct
        selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(len(selection), 2)
        mesh, instance = selection[0], selection[1]
        self.assertIsNotNone(re.match("/RootNode/meshes/mesh_0AB745B8BEE1F16B/ref_[a-z0-9]*?/Toto", mesh))
        self.assertIsNotNone(re.match("/RootNode/instances/inst_0AB745B8BEE1F16B_0/ref_[a-z0-9]*?/Toto", instance))

        # test that the actual instance prim is not selected
        self.assertNotIn("/RootNode/instances/inst_0AB745B8BEE1F16B_0", selection)

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(
            len(item_prims),
            6,
            (
                f"Expected restored captured references to stay expanded after undo; "
                f"selection={usd_context.get_selection().get_selected_prim_paths()}, "
                f"visible={[item.widget.text for item in item_prims]}"
            ),
        )

        # undo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(
            len(item_prims),
            5,
            (
                f"Expected remaining reference to stay expanded after redo; "
                f"selection={usd_context.get_selection().get_selected_prim_paths()}, "
                f"visible={[item.widget.text for item in item_prims]}"
            ),
        )

        # test that the selections in the usd context are correct
        selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(len(selection), 2)
        mesh, instance = selection[0], selection[1]
        self.assertIsNotNone(re.match("/RootNode/meshes/mesh_0AB745B8BEE1F16B/ref_[a-z0-9]*?/Toto", mesh))
        self.assertIsNotNone(re.match("/RootNode/instances/inst_0AB745B8BEE1F16B_0/ref_[a-z0-9]*?/Toto", instance))

        # test that the actual instance prim is not selected
        self.assertNotIn("/RootNode/instances/inst_0AB745B8BEE1F16B_0", selection)

        await self.__destroy(_window, _wid)

    async def test_append_undo_redo(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 1)

        tree_view = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")

        # test what items are selected. First prim + instance + instance group should be selected
        all_items = tree_view.widget.model.get_all_items()
        primary_and_secondary_selection = tree_view.widget.selection + _wid._instance_selection
        self.assertEqual(primary_and_secondary_selection, [all_items[2], all_items[6], all_items[5]])

        await item_add_buttons[0].click()
        await ui_test.human_delay(human_delay_speed=10)

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(5)
        asset_path = _get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(3)

        await select_button.click()
        await ui_test.human_delay(5)

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()
        primary_and_secondary_selection = tree_view.widget.selection + _wid._instance_selection
        current_selection = usd_context.get_selection().get_selected_prim_paths()

        self.assertEqual(
            primary_and_secondary_selection,
            [all_items[4], all_items[11], all_items[10]],
            f"stage selection={current_selection}, tree selection={primary_and_secondary_selection}",
        )
        self.assertTrue(
            current_selection[0].startswith("/RootNode/instances/inst_0AB745B8BEE1F16B_0/ref_")
            and current_selection[0].endswith("/Toto")
        )

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 6)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)

        all_items = tree_view.widget.model.get_all_items()
        primary_and_secondary_selection = tree_view.widget.selection + _wid._instance_selection

        self.assertEqual(primary_and_secondary_selection, [all_items[2], all_items[6], all_items[5]])
        current_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(current_selection, ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"])

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 2)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)

        # redo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 6)
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 1)

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()
        primary_and_secondary_selection = tree_view.widget.selection + _wid._instance_selection
        current_selection = usd_context.get_selection().get_selected_prim_paths()

        self.assertEqual(
            primary_and_secondary_selection,
            [all_items[4], all_items[11], all_items[10]],
            f"stage selection={current_selection}, tree selection={primary_and_secondary_selection}",
        )
        self.assertTrue(
            current_selection[0].startswith("/RootNode/instances/inst_0AB745B8BEE1F16B_0/ref_")
            and current_selection[0].endswith("/Toto")
        )

        await self.__destroy(_window, _wid)

    async def test_append_and_delete_two_stage_lights_on_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        tree_view = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[1].click()

        window_name = "Light creator"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")

        self.assertIsNotNone(light_disk_button)
        self.assertIsNotNone(light_distant_button)

        # create the light
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 2)
        self.assertEqual(item_prims[1].widget.text, "DiskLight")
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()

        # make sure new light and group are selected (since only one light so all lights are selected):
        self.assertEqual(set(tree_view.widget.selection), {all_items[4], all_items[5]})
        # make sure instance and instance group are selected:
        self.assertEqual(set(_wid._instance_selection), {all_items[7], all_items[8]})
        current_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(current_selection, ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/DiskLight"])

        # we add another light
        await item_add_buttons[1].click()
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")
        # create the light
        await light_distant_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        self.assertEqual(len(item_prims), 3)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()

        # make sure new light is selected:
        self.assertEqual(set(tree_view.widget.selection), {all_items[6]})
        # make sure instance and instance group are selected:
        self.assertEqual(set(_wid._instance_selection), {all_items[8], all_items[9]})

        current_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(current_selection, ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/DistantLight"])

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 2)
        self.assertEqual(item_prims[1].widget.text, "DiskLight")
        self.assertEqual(len(item_add_buttons), 2)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()
        # make sure first light and group are selected:
        self.assertEqual(set(tree_view.widget.selection), {all_items[4], all_items[5]})
        # make sure instance and instance group are selected:
        self.assertEqual(set(_wid._instance_selection), {all_items[7], all_items[8]})

        current_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(current_selection, ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/DiskLight"])

        # redo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        self.assertEqual(len(item_prims), 3)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # test what items are selected
        all_items = tree_view.widget.model.get_all_items()
        # make sure new light is selected:
        self.assertEqual(set(tree_view.widget.selection), {all_items[6]})
        # make sure instance and instance group are selected:
        self.assertEqual(set(_wid._instance_selection), {all_items[8], all_items[9]})

        current_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(current_selection, ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/DistantLight"])

        # now remove 1 light
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        self.assertEqual(len(delete_prim_images), 2)

        # delete
        await delete_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 3)

        # redo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)

        # now remove 1 light
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        self.assertEqual(len(delete_prim_images), 1)

        # delete
        await delete_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 1)

        await self.__destroy(_window, _wid)

    async def test_select_stage_light_instances_on_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"], False
        )
        await ui_test.human_delay(human_delay_speed=10)
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")

        await item_add_buttons[1].click()

        # add 2 lights
        window_name = "Light creator"
        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        await item_add_buttons[1].click()
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")
        await light_distant_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 3)

        await item_instances[0].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_0/DistantLight"],
        )

        await item_instances[1].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/DistantLight"],
        )

        await item_instances[2].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_2/DistantLight"],
        )

        await self.__destroy(_window, _wid)

    async def test_select_stage_light_group(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"], False
        )
        await ui_test.human_delay(human_delay_speed=10)
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")

        await item_add_buttons[1].click()

        # add 2 lights
        window_name = "Light creator"
        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        await item_add_buttons[1].click()
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")
        await light_distant_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 3)

        await item_instances[0].click()
        self.assertCountEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_0/DistantLight"],
        )

        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        await item_groups[0].click()
        self.assertCountEqual(
            (usd_context.get_selection().get_selected_prim_paths()),
            [
                "/RootNode/instances/inst_BAC90CAA733B0859_0/DiskLight",
                "/RootNode/instances/inst_BAC90CAA733B0859_0/DistantLight",
            ],
        )

        await self.__destroy(_window, _wid)

    async def test_select_items_for_light_asset(self):
        # Arrange
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/lights/light_9907D0B07D040077"], False)
        await ui_test.human_delay(human_delay_speed=3)

        # For lights, if no replacement lights are selected, the selection should be the light asset itself
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/lights/light_9907D0B07D040077"],
        )
        tree_selection = _wid.get_selection()
        self.assertEqual(len([i for i in tree_selection if isinstance(i, _ItemAsset)]), 1)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")

        # add 1 replacement light
        await item_add_buttons[0].click()
        window_name = "Light creator"
        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        replacement_light_path = "/RootNode/lights/light_9907D0B07D040077/DiskLight"
        model_item_prims = _wid._tree_model.get_all_items_by_type().get(_ItemPrim, [])
        self.assertIn(replacement_light_path, [item.path for item in model_item_prims])
        self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [replacement_light_path])
        tree_selection = _wid.get_selection()
        selected_item_prims = [item for item in tree_selection if isinstance(item, _ItemPrim)]
        self.assertEqual(len(selected_item_prims), 1)
        self.assertEqual(selected_item_prims[0].path, replacement_light_path)
        await asyncio.sleep(2)
        self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [replacement_light_path])
        tree_selection = _wid.get_selection()
        selected_item_prims = [item for item in tree_selection if isinstance(item, _ItemPrim)]
        self.assertEqual(len(selected_item_prims), 1)
        self.assertEqual(selected_item_prims[0].path, replacement_light_path)

        # 1 replacement light should be visible now as an item_prim
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 1)

        with self.subTest(msg="transient-empty-tree-selection-keeps-replacement-light-selected"):
            # Arrange - mimic TreeView normalizing to [] while refresh replaces selected item objects.
            observed_tree_selections = []
            subscription = _wid.subscribe_tree_selection_changed(
                lambda items: observed_tree_selections.append(list(items))
            )
            tree_view_selection = list(_wid._tree_view.selection)
            _wid._previous_tree_selection = []
            _wid._previous_instance_selection = []
            _wid._ignore_empty_tree_selection_during_refresh = True

            # Act
            try:
                _wid._on_tree_selection_changed([])
            finally:
                _wid._ignore_empty_tree_selection_during_refresh = False
                del subscription

            # Assert
            self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [replacement_light_path])
            self.assertEqual(_wid._tree_view.selection, tree_view_selection)
            self.assertEqual(observed_tree_selections, [[]])

        with self.subTest(msg="select-replacement-light-item"):
            # Act - select replacement light
            await item_prims[0].click()
            await ui_test.human_delay(human_delay_speed=3)

            # Assert
            self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [replacement_light_path])
            tree_selection = _wid.get_selection()
            self.assertEqual(len([i for i in tree_selection if isinstance(i, _ItemPrim)]), 1)

        item_assets = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        with self.subTest(msg="click-light-asset-keeps-replacement-light-selected"):
            # Act - asset rows are grouping rows, not selectable prims.
            await item_assets[0].click()
            await ui_test.human_delay(human_delay_speed=3)

            # Assert
            self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [replacement_light_path])
            tree_selection = _wid.get_selection()
            selected_item_prims = [item for item in tree_selection if isinstance(item, _ItemPrim)]
            self.assertEqual(len(selected_item_prims), 1)
            self.assertEqual(selected_item_prims[0].path, replacement_light_path)

        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        with self.subTest(msg="select-instance-group-item"):
            # Act - select Instance group
            await item_groups[1].click()
            await ui_test.human_delay(human_delay_speed=3)

            # Assert
            self.assertEqual(
                usd_context.get_selection().get_selected_prim_paths(),
                ["/RootNode/lights/light_9907D0B07D040077"],
            )
            # For lights, if no replacement lights are selected, the selection should be the light asset itself
            tree_selection = _wid.get_selection()
            self.assertEqual(len([i for i in tree_selection if isinstance(i, _ItemPrim)]), 0)
            self.assertEqual(len([i for i in tree_selection if isinstance(i, _ItemAsset)]), 1)

        await self.__destroy(_window, _wid)

    async def test_select_nested_referenced_usd_light_returns_light_item(self):
        # Open the real project fixture and show the selection tree against the replacement layer.
        await open_stage(_get_test_data("usd/project_example/combined.usda"))
        layer_manager = _LayerManagerCore()
        self.assertIsNotNone(layer_manager.get_layer_of_type(_LayerType.capture))
        self.assertIsNotNone(layer_manager.get_layer_of_type(_LayerType.replacement))
        layer_manager.set_edit_target_layer_of_type(_LayerType.replacement)
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()
        light_path = (
            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA"
        )
        self.assertTrue(usd_context.get_stage().GetPrimAtPath(light_path).IsValid())

        # Select the nested referenced USD light through stage selection.
        usd_context.get_selection().set_selected_prim_paths([light_path], False)
        await ui_test.human_delay(human_delay_speed=3)

        # Confirm the tree exposes the selected light as an editable light item.
        selected_light_items = [
            item for item in _wid.get_selection() if isinstance(item, _ItemPrim) and item.path == light_path
        ]
        self.assertEqual(len(selected_light_items), 1)
        self.assertTrue(selected_light_items[0].is_usd_light())

        await self.__destroy(_window, _wid)

    async def test_copy_light_with_referenced_light_is_disabled(self):
        """Copy Light is disabled for a light shown under a reference."""
        _window, _wid = await self.__setup_widget()
        light_path = (
            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA"
        )
        omni.usd.get_context().get_selection().set_selected_prim_paths([light_path], False)
        await ui_test.human_delay(human_delay_speed=3)
        light_item = next(
            item
            for item in ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
            if item.widget.text == "TankA"
        )

        with patch.object(_wid._tree_delegate._asset_core, "can_copy_light", return_value=True):
            await light_item.click(right_click=True)
            copy_light = (await wait_for_menu_items(ui.Menu.get_current(), ["Copy Light"]))[0]

        self.assertFalse(copy_light.enabled)
        await self.__destroy(_window, _wid)

    async def test_duplicate_stage_light_on_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        duplicate_reference_images = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_reference'"
        )
        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(duplicate_reference_images), 1)
        self.assertEqual(len(duplicate_prim_images), 0)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[1].click()

        window_name = "Light creator"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")

        self.assertIsNotNone(light_disk_button)

        # create the light
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        stage_light_transfer_images = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='stage_light_transfer_overrides'"
        )
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(stage_light_transfer_images), 1)
        self.assertEqual(len(delete_prim_images), 1)
        self.assertEqual(len(duplicate_prim_images), 1)

        await duplicate_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(duplicate_prim_images), 2)

        # undo
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)
        # The undo command clears the selection since it was deleted. Reselect the original light.
        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/DiskLight"], False
        )
        await ui_test.human_delay(human_delay_speed=3)
        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(duplicate_prim_images), 1)

        # redo
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)
        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(duplicate_prim_images), 2)

        await self.__destroy(_window, _wid)

    async def test_copy_light_and_paste_to_mesh_copies_values_and_supports_undo(self):
        """A light copied and pasted through Property Panel retains its value and can be undone."""
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()
        stage = usd_context.get_stage()
        source_mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        source_light_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/DiskLight"
        destination_mesh_path = "/RootNode/meshes/mesh_CED45075A077A49A/mesh"
        destination_light_path = "/RootNode/meshes/mesh_CED45075A077A49A/DiskLight"

        # Add a light to the first mesh through the Property Panel.
        usd_context.get_selection().set_selected_prim_paths([source_mesh_path], False)
        await ui_test.human_delay(human_delay_speed=3)
        add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        await add_buttons[1].click()
        await ui_test.human_delay()
        await ui_test.find("Light creator//Frame/**/Button[*].name=='LightDisk'").click()
        await ui_test.human_delay(human_delay_speed=3)

        source_light = stage.GetPrimAtPath(source_light_path)
        self.assertTrue(source_light.IsValid())
        source_light.GetAttribute("inputs:intensity").Set(321.0)
        UsdGeom.Xformable(source_light).AddTranslateOp().Set(Gf.Vec3d(1.0, 2.0, 3.0))

        # Copy the added light from its visible context menu.
        source_light_item = next(
            item
            for item in ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
            if item.widget.text == "DiskLight"
        )
        await source_light_item.click(right_click=True)
        await ui_test.human_delay()
        await omni.kit.ui_test.menu.select_context_menu("Copy Light")
        await ui_test.human_delay()

        # Select the second mesh, then paste the light from its visible context menu.
        usd_context.get_selection().set_selected_prim_paths([destination_mesh_path], False)
        await ui_test.human_delay(human_delay_speed=3)
        destination_asset = ui_test.find(f"{_window.title}//Frame/**/Label[*].identifier=='item_asset'")
        self.assertIsNotNone(destination_asset)
        await destination_asset.click(right_click=True)
        await ui_test.human_delay()
        await omni.kit.ui_test.menu.select_context_menu("Paste Light")
        await ui_test.human_delay(human_delay_speed=3)

        pasted_light = stage.GetPrimAtPath(destination_light_path)
        self.assertTrue(pasted_light.IsValid())
        self.assertEqual(pasted_light.GetTypeName(), source_light.GetTypeName())
        self.assertEqual(pasted_light.GetAttribute("inputs:intensity").Get(), 321.0)
        self.assertEqual(pasted_light.GetAttribute("xformOp:translate").Get(), Gf.Vec3d(1.0, 2.0, 3.0))

        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)
        self.assertFalse(stage.GetPrimAtPath(destination_light_path).IsValid())

        await self.__destroy(_window, _wid)

    async def test_selection_preserved_after_duplicate_prim(self):
        """After duplicating a prim, selection points to the new duplicate's instance path.

        _on_duplicate_prim captures the USD selection immediately after CopyPrimCommand
        (before copy_replacement_overrides_to_path runs) and then remaps it to the
        instance hierarchy via select_prim_paths.  This test verifies the complete
        flow: that the final selection is non-empty, distinct from the original light,
        and lives under the same instance root — confirming that no step in the
        duplication flow (including the override-copy) silently drops the selection.
        """
        # Arrange
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # Add a DiskLight — creation auto-selects the new light in the instance hierarchy.
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        await item_add_buttons[1].click()
        light_disk_button = ui_test.find("Light creator//Frame/**/Button[*].name=='LightDisk'")
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        original_selection = usd_context.get_selection().get_selected_prim_paths()
        self.assertTrue(original_selection, "Light creation must auto-select the new light")

        # Act: duplicate the light via its Duplicate button.
        duplicate_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='duplicate_prim'")
        self.assertEqual(len(duplicate_prim_images), 1)
        await duplicate_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # Assert: selection is non-empty, moved off the original prim, and remained in the
        # instance hierarchy — which proves select_prim_paths ran with the remapped path.
        selected_paths = usd_context.get_selection().get_selected_prim_paths()
        self.assertTrue(selected_paths, "Selection must not be empty after duplicate")
        self.assertNotEqual(
            set(original_selection), set(selected_paths), "Selection must move to the new duplicate prim"
        )
        instance_root = "/RootNode/instances/inst_0AB745B8BEE1F16B_0"
        for path in selected_paths:
            self.assertTrue(
                path.startswith(instance_root),
                f"Selected path {path!r} must be under instance root {instance_root!r}",
            )

        await self.__destroy(_window, _wid)

    async def test_select_prim_instances_on_mesh(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"], False
        )
        await ui_test.human_delay(human_delay_speed=10)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 3)

        await item_instances[0].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"],
        )

        await item_instances[1].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"],
        )

        await item_instances[2].click()
        self.assertEqual(
            usd_context.get_selection().get_selected_prim_paths(),
            ["/RootNode/instances/inst_BAC90CAA733B0859_2/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"],
        )

        await self.__destroy(_window, _wid)

    async def test_append_and_delete_two_stage_lights_on_light(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/lights/light_9907D0B07D040077"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(len(item_prims), 0)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 1)

        await item_add_buttons[0].click()

        window_name = "Light creator"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")

        self.assertIsNotNone(light_disk_button)
        self.assertIsNotNone(light_distant_button)

        # create the light
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")

        self.assertEqual(len(item_prims), 1)
        self.assertEqual(item_prims[0].widget.text, "DiskLight")
        self.assertEqual(len(item_add_buttons), 1)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # we add another light
        await item_add_buttons[0].click()
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")
        # create the light
        await light_distant_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        self.assertEqual(len(item_prims), 2)
        self.assertEqual(len(item_groups), 2)  # instance group + live light group

        # now remove 1 light
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        self.assertEqual(len(delete_prim_images), 2)

        # delete
        await delete_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")

        self.assertEqual(len(item_prims), 1)

        # now remove 1 light
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        self.assertEqual(len(delete_prim_images), 1)

        # delete
        await delete_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # test
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 0)

        await self.__destroy(_window, _wid)

    async def test_light_group_stays_expanded_after_light_deletion(self):
        """Deleting one light must keep the Stage light(s) group expanded (children still visible)."""
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()

        # Select the mesh so the tree is populated
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)

        # Add two lights so the Stage light(s) group appears in the tree.
        # Each light addition auto-expands the group (the new light is selected and the
        # group is its ancestor), recording the group key in _pre_rebuild_expanded_paths.
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        window_name = "Light creator"

        await item_add_buttons[1].click()
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))
        light_disk_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDisk'")
        self.assertIsNotNone(light_disk_button)
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        await item_add_buttons[1].click()
        light_distant_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='LightDistant'")
        self.assertIsNotNone(light_distant_button)
        await light_distant_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # Both lights should be visible.  The Stage light(s) group is auto-expanded
        # because the newly-selected light is a descendant of it.
        light_group_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        group_texts = [lbl.widget.text for lbl in light_group_labels]
        self.assertIn("Stage light(s)", group_texts, "No 'Stage light(s)' group found after adding lights")

        item_prims_before = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreaterEqual(len(item_prims_before), 2, "Expected at least 2 prims visible with lights present")

        # Delete the first light prim. _on_delete_prim sets _is_internal_rebuild=True so
        # _pre_rebuild_expanded_paths is preserved, keeping the Stage light(s) group expanded.
        delete_prim_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='delete_prim'")
        self.assertEqual(len(delete_prim_images), 2, "Expected 2 stage light delete buttons")
        await delete_prim_images[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # The Stage light(s) group must still be expanded — the surviving light must be visible
        item_prims_after = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreater(len(item_prims_after), 0, "Light prims should still be visible under the expanded group")

        await self.__destroy(_window, _wid)

    async def test_xform_expansion_preserved_after_reference_deletion(self):
        """Deleting a reference must not collapse prim nodes under surviving reference files.

        When two mesh assets are selected, both reference files are auto-expanded by
        __deferred_expand (they are selection ancestors).  These expansions are written to
        _pre_rebuild_expanded_paths.  Deleting the first asset's reference triggers a
        rebuild with _is_internal_rebuild=True, which preserves _pre_rebuild_expanded_paths
        so the second asset's reference file stays expanded and its sub-prim stays visible.
        """
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()

        # Select two meshes so both reference files are auto-expanded as selection ancestors
        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh", "/RootNode/meshes/mesh_CED45075A077A49A/mesh"], False
        )
        await ui_test.human_delay(human_delay_speed=3)

        # Both ref files are expanded: at least 4 prims visible (2 ref files + 2 sub-prims)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreaterEqual(len(item_prims), 4, "Expected at least 4 prims with two assets selected")

        # Delete the first asset's reference to trigger a deletion-driven model rebuild.
        # _on_delete_reference sets _is_internal_rebuild=True so _pre_rebuild_expanded_paths
        # is preserved, keeping the second asset's reference file expanded.
        trash_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].name=='TrashCan'")
        self.assertGreaterEqual(len(trash_buttons), 2, "Expected at least 2 TrashCan buttons")
        await trash_buttons[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # The second asset's reference file must still be expanded — its sub-prim visible
        item_prims_after = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreaterEqual(
            len(item_prims_after), 2, "Surviving reference file must remain expanded after deletion"
        )

        await self.__destroy(_window, _wid)

    async def test_ancestor_expansion_recorded_in_pre_rebuild_paths(self):
        """__deferred_expand must record ancestor-path expansions in _pre_rebuild_expanded_paths.

        When set_expanded expands an item because it is an ancestor of the current
        selection, it must add that item's key to _pre_rebuild_expanded_paths.  Without
        this, a subsequent rebuild triggered by a deletion that clears the selection
        (the deleted prim was the selected one) has no way to restore the expansion:
        the ancestor path fails because nothing is selected, and _pre_rebuild_expanded_paths
        is empty because no caret was ever clicked.

        This test verifies the fix at the lowest level: after a selection-driven
        rebuild, _pre_rebuild_expanded_paths must be non-empty even though the user
        never clicked a caret icon.
        """
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()

        # No selection yet — set must be empty.
        self.assertEqual(len(_wid._pre_rebuild_expanded_paths), 0)

        # Selecting a mesh prim causes __deferred_expand to expand its reference file
        # as an ancestor.  The fix records this in _pre_rebuild_expanded_paths so that
        # a later rebuild with an empty or unrelated selection can still restore it.
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)

        self.assertGreater(
            len(_wid._pre_rebuild_expanded_paths),
            0,
            "_pre_rebuild_expanded_paths must be populated by ancestor-path expansions, "
            "not only by explicit user caret clicks",
        )

        await self.__destroy(_window, _wid)

    async def test_caret_expansion_preserved_after_deletion(self):
        """Expanding a group via the caret icon must survive a model rebuild.

        The selection-ancestor path in __deferred_expand would re-expand nodes that are
        ancestors of the current selection even without _pre_rebuild_expanded_paths.  This
        test covers the distinct case where the expanded node (instances group) is NOT an
        ancestor of any selected prim, so only the _on_expand_clicked →
        _pre_rebuild_expanded_paths → __deferred_expand path can restore it.
        """
        _window, _wid = await self.__setup_widget()
        usd_context = omni.usd.get_context()

        # Select two prims so the full tree (including instances groups) is visible
        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh", "/RootNode/meshes/mesh_CED45075A077A49A/mesh"], False
        )
        await ui_test.human_delay(human_delay_speed=3)

        # With two assets, there are 6 expand carets; index 2 is the instances group of the
        # first asset.  Instances are NOT ancestors of the selected prims, so only the
        # _pre_rebuild_expanded_paths mechanism can keep this group expanded after a rebuild.
        expand_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='Expand'")
        self.assertGreaterEqual(len(expand_buttons), 3, "Expected at least 3 expand carets with two assets selected")
        await expand_buttons[2].click()
        await ui_test.human_delay(human_delay_speed=2)

        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertGreater(
            len(item_instances), 0, "Expected instance items to be visible after expanding the instances group"
        )

        # Delete a reference to trigger a model rebuild
        trash_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].name=='TrashCan'")
        self.assertGreater(len(trash_buttons), 0, "Expected at least one TrashCan button to be present")
        await trash_buttons[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        # The instances group must still be expanded — only _pre_rebuild_expanded_paths can
        # restore a caret-driven expansion that is not tied to the current selection
        item_instances_after = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertGreater(
            len(item_instances_after), 0, "Instances expanded via caret must remain visible after model rebuild"
        )

        await self.__destroy(_window, _wid)

    async def test_append_no_metadata_ref_ignore_ingest(self):
        await self.__ingest_wrong_asset_ignore_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/no_metadata/cube.usda")
        )

    async def test_append_hash_different_ref_ignore_ingest(self):
        await self.__ingest_wrong_asset_ignore_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/hash_different/cube.usda")
        )

    async def test_append_ingestion_failed_ref_ignore_ingest(self):
        await self.__ingest_wrong_asset_ignore_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/ingestion_failed/cube.usda")
        )

    async def __ingest_wrong_asset_ignore_ingestion(self, asset_path):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(50)
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(50)

        await select_button.click()
        await ui_test.human_delay()

        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )

        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNotNone(ignore_ingestion_button)
        self.assertIsNotNone(cancel_ingestion_button)

        await ignore_ingestion_button.click()
        await ui_test.human_delay()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 3)  # we have 3 prims: reference file + the regular mesh + new cube
        await self.__destroy(_window, _wid)

    async def test_append_no_metadata_ref_cancel_ingest(self):
        await self.__ingest_wrong_asset_cancel_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/no_metadata/cube.usda")
        )

    async def test_append_hash_different_ref_cancel_ingest(self):
        await self.__ingest_wrong_asset_cancel_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/hash_different/cube.usda")
        )

    async def test_append_ingestion_failed_ref_cancel_ingest(self):
        await self.__ingest_wrong_asset_cancel_ingestion(
            _get_test_data("usd/project_example/ingested_assets/output/ingestion_failed/cube.usda")
        )

    async def __ingest_wrong_asset_cancel_ingestion(self, asset_path):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(50)
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(50)

        await select_button.click()
        await ui_test.human_delay(10)

        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )

        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNotNone(ignore_ingestion_button)
        self.assertIsNotNone(cancel_ingestion_button)

        await cancel_ingestion_button.click()
        await ui_test.human_delay()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we still have 2 prims: reference file + the regular mesh
        await self.__destroy(_window, _wid)

    async def test_append_good_ingested_ref(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # It takes a while for the tree to update
        await ui_test.human_delay(50)
        asset_path = _get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")
        await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay(50)

        await select_button.click()
        await ui_test.human_delay()

        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )

        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNone(ignore_ingestion_button)
        self.assertIsNone(cancel_ingestion_button)

        await ui_test.human_delay(3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        # the new added ref (with 4 sub prims) will be selected.
        self.assertEqual(len(item_prims), 6)

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False)
        await ui_test.human_delay(3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 3)  # we have 3 prims: reference file + the regular mesh + new ref

        # select a reference before reverting to make sure selection afterward is correct
        await item_prims[2].click()
        await ui_test.human_delay(3)

        # test restore
        restore = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='restore'")
        self.assertIsNotNone(restore)

        await restore.click()
        await ui_test.human_delay()

        window_name = "##restore"
        confirm_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='confirm_button'")
        cancel_button = ui_test.find(f"{window_name}//Frame/**/Button[*].name=='cancel_button'")
        self.assertIsNotNone(confirm_button)
        self.assertIsNotNone(cancel_button)

        await confirm_button.click()
        await ui_test.human_delay(3)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        await self.__destroy(_window, _wid)

    async def test_append_outside_project_dir_cancel_ref(self):
        # Setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # Create a temp directory to mimic a location for an external asset
        with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
            shutil.copy(_get_test_data("usd/project_example/ingested_assets/output/good/cube.usda"), temp_dir)
            shutil.copy(_get_test_data("usd/project_example/ingested_assets/output/good/cube.usda.meta"), temp_dir)

            await ui_test.human_delay(50)
            asset_path = _get_test_data(f"{temp_dir}/cube.usda")
            await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(50)

            await select_button.click()
            await ui_test.human_delay()

        # Make sure that the ingestion window did not show
        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )
        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNone(ignore_ingestion_button)
        self.assertIsNone(cancel_ingestion_button)

        # Make sure the "Copy Asset" and "Cancel" buttons exist
        copy_external_asset_button = ui_test.find(
            f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )
        cancel_external_asset_button = ui_test.find(
            f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNotNone(copy_external_asset_button)
        self.assertIsNotNone(cancel_external_asset_button)

        # Cancel import and ensure the external asset was not imported
        await cancel_external_asset_button.click()
        await ui_test.human_delay(5)
        self.assertEqual(len(item_prims), 2)  # we still have 2 prims: reference file + the regular mesh

        await self.__destroy(_window, _wid)

    async def test_append_outside_project_dir_copy_and_re_ref(self):
        # Copy the project because the file picker writes the imported asset into the project directory.
        async with open_test_project(self._PROJECT_PATH):
            context = omni.usd.get_context("")
            stage = context.get_stage()
            replacement_layer = Sdf.Layer.FindRelativeToLayer(stage.GetRootLayer(), "./replacements.usda")
            self.assertIsNotNone(replacement_layer)
            stage.SetEditTarget(Usd.EditTarget(replacement_layer))
            window, widget = await self.__setup_widget()
            try:
                await self.__copy_and_reference_external_asset(window)
            finally:
                await self.__destroy(window, widget)
                omni.kit.undo.clear_history()

    async def __copy_and_reference_external_asset(self, _window):
        usd_context = omni.usd.get_context("")

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # Create a temp directory to mimic a location for an external asset
        with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
            shutil.copy(_get_test_data("usd/project_example/ingested_assets/output/good/cube.usda"), temp_dir)
            shutil.copy(_get_test_data("usd/project_example/ingested_assets/output/good/cube.usda.meta"), temp_dir)

            await ui_test.human_delay(50)
            asset_path = _get_test_data(f"{temp_dir}/cube.usda")
            await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(50)

            await select_button.click()
            await ui_test.human_delay()

            # Make sure that the ingestion window did not show
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNone(ignore_ingestion_button)
            self.assertIsNone(cancel_ingestion_button)

            # Make sure the "Copy Asset" and "Cancel" buttons exist
            copy_external_asset_button = ui_test.find(
                f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_external_asset_button = ui_test.find(
                f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNotNone(copy_external_asset_button)
            self.assertIsNotNone(cancel_external_asset_button)

            # Copy the asset
            await copy_external_asset_button.click()
            await ui_test.human_delay(50)

            # Make sure that new ref exists
            item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
            self.assertEqual(len(item_prims), 6)

            # Check that the reference is from a new internal copy and not the original external asset
            item_ref = item_prims[1].widget
            self.assertEqual(item_ref.text, "cube.usda")
            item_rows = ui_test.find_all(f"{_window.title}//Frame/**/Rectangle[*].identifier=='item_row'")
            self.assertIn("Reference: ./assets/ingested/cube.usda", [row.widget.tooltip for row in item_rows])

            # Make sure the metadata matches
            self.assertTrue(_path_utils.hash_match_metadata(file_path=asset_path, key=BASE_HASH_KEY))

            # Select/expand orig reference file and un-select cube
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(3)
            item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
            self.assertEqual(len(item_prims), 3)  # we have 3 prims: reference file + the regular mesh + new ref
            await ui_test.human_delay(50)

            # Delete the asset
            delete_ref_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].name=='TrashCan'")
            await delete_ref_images[1].click()
            await ui_test.human_delay(human_delay_speed=3)

            # Test deletion
            item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
            item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
            item_groups = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
            self.assertEqual(len(item_prims), 2)
            self.assertEqual(len(item_add_buttons), 2)
            self.assertEqual(len(item_groups), 1)

    async def test_append_outside_project_dir_no_metadata_cancel_ref(self):
        # Setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 2)

        await item_add_buttons[0].click()

        window_name = "Select a reference file"

        # The file picker window should now be opened (0 < len(widgets))
        self.assertLess(0, len(ui_test.find_all(f"{window_name}//Frame/**/*")))

        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        dir_path_field = ui_test.find(f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'")

        self.assertIsNotNone(select_button)
        self.assertIsNotNone(dir_path_field)

        # Create a temp directory to mimic a location for an external asset
        with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
            shutil.copy(_get_test_data("usd/project_example/ingested_assets/output/good/cube.usda"), temp_dir)

            await ui_test.human_delay(50)
            asset_path = _get_test_data(f"{temp_dir}/cube.usda")
            await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(50)

            await select_button.click()
            await ui_test.human_delay()

        # Make sure that the ingestion window appeared without the ignore button
        ignore_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
        )
        cancel_ingestion_button = ui_test.find(
            f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
        )
        self.assertIsNone(ignore_ingestion_button)
        self.assertIsNotNone(cancel_ingestion_button)

        # Cancel ingestion and check nothing was imported
        await cancel_ingestion_button.click()
        await ui_test.human_delay(5)
        self.assertEqual(len(item_prims), 2)  # we still have 2 prims: reference file + the regular mesh

        await self.__destroy(_window, _wid)

    async def test_item_centered(self):
        # setup
        _window, _wid = await self.__setup_widget(height=300)  # Keep in memory during test
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        number_items = 10
        for _ in range(number_items):
            item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")

            self.assertGreaterEqual(len(item_add_buttons), 0)
            await item_add_buttons[0].click()

            window_name = "Select a reference file"

            select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
            dir_path_field = ui_test.find(
                f"{window_name}//Frame/**/StringField[*].identifier=='filepicker_directory_path'"
            )

            # It takes a while for the tree to update
            await ui_test.human_delay(50)
            asset_path = _get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")
            await dir_path_field.input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(50)

            await select_button.click()
            await ui_test.human_delay()

        stage = usd_context.get_stage()
        parent = stage.GetPrimAtPath("/RootNode/instances/inst_0AB745B8BEE1F16B_0")
        sub_parent = parent.GetAllChildren()[10].GetAllChildren()[0]

        usd_context.get_selection().set_selected_prim_paths([str(sub_parent.GetPath())], False)
        await ui_test.human_delay(10)

        tree_selection_scroll_frame = ui_test.find(
            f"{_window.title}//Frame/**/ScrollingFrame[*].identifier=='TreeSelectionScrollFrame'"
        )
        items = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertIsNotNone(tree_selection_scroll_frame)
        self.assertEqual(len(items), number_items + 5)  # ref has 4 prims + previous original mesh

        # 2 pixels delta. 11 because we select the sub prim of the ref. 10 is the ref
        self.assertTrue(
            tree_selection_scroll_frame.center.y - 2 < items[11].center.y < tree_selection_scroll_frame.center.y + 2
        )

        await self.__destroy(_window, _wid)

    async def test_copy_from_copy_menu(self):
        mesh_hash = "0AB745B8BEE1F16B"
        mesh_root_path = "/RootNode/meshes/"
        reference_relative_path = "project_example/deps/captures/meshes/"

        # setup
        _window, _wid = await self.__setup_widget(height=300)  # Keep in memory during test
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths([f"{mesh_root_path}mesh_{mesh_hash}/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_prims), 2)  # we have 2 prims: reference file + the regular mesh

        # test name copy
        await item_prims[1].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Prim Name")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, "mesh")

        # test prim path copy
        await item_prims[1].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Prim Path")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, f"{mesh_root_path}mesh_{mesh_hash}/mesh")

        # test reference path copy (it should be disabled for type ItemReferenceFileMesh)
        await item_prims[1].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Reference Path")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()  # the text should be the same because this option is disabled
        self.assertEqual(copied_text, f"{mesh_root_path}mesh_{mesh_hash}/mesh")

        # test hash copy
        await item_prims[1].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Hash")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, mesh_hash)

        # test name copy on reference
        await item_prims[0].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Prim Name")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, f"mesh_{mesh_hash}")

        # test prim path copy on reference
        await item_prims[0].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Prim Path")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, f"{mesh_root_path}mesh_{mesh_hash}")

        # test reference path copy
        await item_prims[0].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Reference Path")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()

        full_path = os.path.abspath(copied_text)
        start_index = full_path.find("project_example")
        relative_path = full_path[start_index:].replace(os.sep, "/")
        self.assertEqual(relative_path, f"{reference_relative_path}mesh_{mesh_hash}.usda")

        # test hash copy on reference
        await item_prims[0].click(right_click=True)
        await ui_test.human_delay(5)
        await omni.kit.ui_test.menu.select_context_menu("Copy Hash")
        await ui_test.human_delay(5)
        copied_text = omni.kit.clipboard.paste()
        self.assertEqual(copied_text, mesh_hash)

        # grab other items in the selection tree that should not have copy menus
        add_items = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_prims), 2)
        instance_group_item = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_group'")
        self.assertEqual(len(item_prims), 2)

        # test no copy menu for "Add new reference..." button
        await add_items[0].click(right_click=True)
        await ui_test.human_delay()
        self.assertIsNone(ui.Menu.get_current())

        # test no copy menu for "Add new stage light..." button
        await add_items[1].click(right_click=True)
        await ui_test.human_delay()
        self.assertIsNone(ui.Menu.get_current())

        # test no copy meny for the instance group
        await instance_group_item[0].click(right_click=True)
        await ui_test.human_delay()
        self.assertIsNone(ui.Menu.get_current())

        await self.__destroy(_window, _wid)

    @unittest.skip("`Duplicate` trips because `/deps` assets not yet considered as within project dir - REMIX-4099")
    async def test_shift_select_multiple_refs_and_prims(self):
        # setup
        _window, _wid = await self.__setup_widget(height=400)  # Keep in memory during test
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # duplicate so we have multiple to select
        duplicate_ref_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].name=='Duplicate'")
        for _ in range(3):
            await duplicate_ref_image.click()
            await ui_test.human_delay(human_delay_speed=3)

        # ensure we have the desired items
        # grab the ref items (ref items also use "item_prim" as identifier)
        item_refs_and_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertEqual(len(item_refs_and_prims), 5)

        # select first (top) ref and then shift + click the ref below
        await item_refs_and_prims[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_SHIFT):
            await item_refs_and_prims[1].click()

        # ensure that the proper refs are selected within the tree view
        tree_view = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        tree_model_items = tree_view.widget.model.get_all_items()

        # no use case for multi select, so will just get last selection
        self.assertEqual(len(tree_view.widget.selection), 1)
        self.assertEqual(tree_view.widget.selection, [tree_model_items[3]])

        # expand two other references to see more prims
        expand_ref_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='Expand'")
        for i in range(1, 4):
            await expand_ref_images[i].click()
            await ui_test.human_delay(human_delay_speed=1)

        # select the bottom item and shift + click the item two above
        item_refs_and_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_refs_and_prims[5].click()
        await ui_test.human_delay(human_delay_speed=1)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_SHIFT):
            await item_refs_and_prims[2].click()

        # ensure that the proper items are selected within the tree view
        self.assertEqual(len(tree_view.widget.selection), 3)
        self.assertEqual(
            set(tree_view.widget.selection),
            {tree_model_items[4], tree_model_items[5], tree_model_items[6]},
        )

        # ensure that the proper prims are selected within the usd context
        selected_prim_paths = sorted(usd_context.get_selection().get_selected_prim_paths())
        instance_selection = _wid.get_instance_selection()

        self.assertEqual(len(selected_prim_paths), 3)
        self.assertEqual(len(instance_selection), 1)
        self.assertEqual(os.path.dirname(os.path.dirname(selected_prim_paths[0])), instance_selection[0].path)
        self.assertEqual(os.path.dirname(os.path.dirname(selected_prim_paths[1])), instance_selection[0].path)

        await self.__destroy(_window, _wid)

    async def test_shift_select_multiple_lights(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertFalse(item_prims)
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/lights/light_9907D0B07D040077"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # add new stage light
        item_add_buttons = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_add_button'")
        self.assertEqual(len(item_add_buttons), 1)
        await item_add_buttons[0].click()
        await ui_test.human_delay(human_delay_speed=1)

        light_disk_button = ui_test.find("Light creator//Frame/**/Button[*].name=='LightDisk'")
        await light_disk_button.click()
        await ui_test.human_delay(human_delay_speed=3)

        # duplicate so we have multiple to select
        duplicate_ref_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].name=='Duplicate'")
        for _ in range(3):
            await duplicate_ref_image.click()
            await ui_test.human_delay(human_delay_speed=3)

        # ensure only the bottom light is selected to start within the tree view
        tree_view = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        tree_model_items = tree_view.widget.model.get_all_items()

        self.assertEqual(len(tree_view.widget.selection), 1)
        self.assertListEqual(tree_view.widget.selection, [tree_model_items[5]])

        # ensure only the bottom light is selected to start within the usd context
        selected_prim_paths = usd_context.get_selection().get_selected_prim_paths()
        self.assertEqual(len(selected_prim_paths), 1)
        self.assertEqual(os.path.dirname(selected_prim_paths[0]), _wid.get_instance_selection()[0].path)

        # select second light and then shift + click the fourth light
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_prims[1].click()
        await ui_test.human_delay(human_delay_speed=1)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_SHIFT):
            await item_prims[3].click()

        # ensure that the three proper lights are selected within the tree view
        self.assertEqual(len(tree_view.widget.selection), 3)
        self.assertListEqual(
            tree_view.widget.selection, [tree_model_items[3], tree_model_items[4], tree_model_items[5]]
        )

        # ensure that the proper prims are selected within the usd context
        selected_prim_paths = usd_context.get_selection().get_selected_prim_paths()
        instance_selection = _wid.get_instance_selection()

        self.assertEqual(len(selected_prim_paths), 3)
        self.assertEqual(len(instance_selection), 1)

        for prim_path in selected_prim_paths:
            self.assertEqual(os.path.dirname(prim_path), instance_selection[0].path)

        await self.__destroy(_window, _wid)

    async def test_shift_select_multiple_instances(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"], False
        )
        await ui_test.human_delay(human_delay_speed=3)

        # save the original primary selection
        original_selection = _wid._tree_view.selection

        # grab the instance meshes
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 3)

        # click the first instance mesh and the shift click the third
        await item_instances[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_SHIFT):
            await item_instances[2].click()

        # ensure all three instances and the group are selected and the original prim is still selected
        self.assertEqual(len(_wid.get_instance_selection(include_instance_group=True)), 4)
        self.assertListEqual(original_selection, _wid._tree_view.selection)

        # click the last instance mesh and shift click the second
        await item_instances[2].click()
        await ui_test.human_delay(human_delay_speed=3)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_SHIFT):
            await item_instances[1].click()

        # ensure all three instances are selected and the original prim is still selected
        self.assertEqual(len(_wid.get_instance_selection()), 2)
        self.assertListEqual(original_selection, _wid._tree_view.selection)

        await self.__destroy(_window, _wid)

    async def test_ctrl_select_multiple_instances(self):
        # setup
        _window, _wid = await self.__setup_widget()  # Keep in memory during test
        usd_context = omni.usd.get_context()

        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"], False
        )
        await ui_test.human_delay(human_delay_speed=3)

        # save the original primary selection
        original_selection = _wid._tree_view.selection

        # grab the instance meshes
        item_instances = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_instance'")
        self.assertEqual(len(item_instances), 3)

        # click the first instance mesh and the ctrl click the third
        await item_instances[0].click()
        await ui_test.human_delay(human_delay_speed=3)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_CONTROL):
            await item_instances[2].click()

        # ensure all three instances are selected and the original prim is still selected
        self.assertEqual(len(_wid.get_instance_selection()), 2)
        self.assertListEqual(original_selection, _wid._tree_view.selection)

        # click the last instance mesh and ctrl click the second and first
        await item_instances[2].click()
        await ui_test.human_delay(human_delay_speed=3)

        async with ModifierKeyDownScope(key=KeyboardInput.LEFT_CONTROL):
            await item_instances[1].click()
            await ui_test.human_delay(human_delay_speed=3)
            await item_instances[0].click()

        # ensure all three instances and the group are selected and the original prim is still selected
        self.assertEqual(len(_wid.get_instance_selection(include_instance_group=True)), 4)
        self.assertListEqual(original_selection, _wid._tree_view.selection)

        await self.__destroy(_window, _wid)

    @open_test_project(_PROJECT_PATH)
    async def test_nickname_double_click_edit(self):
        """Save a nickname from the Selection Tree editor."""
        window, widget = await self.__setup_widget()
        selection = omni.usd.get_context("").get_selection()
        self.addCleanup(omni.kit.undo.clear_history)

        # Select a capture instance. Its prototype row shows the prim name.
        instance_path = (
            "/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01"
        )
        selection.set_selected_prim_paths([instance_path], False)
        field = await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH)
        self.assertEqual(field.widget.text, "Cube_01")

        # Double-click the row and press Enter to save the new nickname.
        await self.__enter_nickname(window.title, field, "New Nickname")
        await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH, text="New Nickname")

        await self.__destroy(window, widget)

    @open_test_project(_PROJECT_PATH)
    async def test_nickname_edit_keeps_next_external_selection(self):
        """Keep the next external instance selection after a nickname edit."""
        window, widget = await self.__setup_widget()
        selection = omni.usd.get_context("").get_selection()
        self.addCleanup(omni.kit.undo.clear_history)

        # Select the prototype, double-click its row, and press Enter to save the nickname.
        selection.set_selected_prim_paths([_NICKNAME_PROTOTYPE_PATH], False)
        field = await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH)
        await self.__enter_nickname(window.title, field, "New Nickname")
        await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH, text="New Nickname")

        # Select a different instance from outside the tree. Wait until the tree selects that instance.
        instance_path = (
            "/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01"
        )
        selection_changed = asyncio.Event()

        def on_tree_selection_changed(items):
            if any(isinstance(item, _ItemInstance) and instance_path.startswith(f"{item.path}/") for item in items):
                selection_changed.set()

        self._selection_subscription = widget.subscribe_tree_selection_changed(on_tree_selection_changed)
        selection.set_selected_prim_paths([instance_path], False)
        await asyncio.wait_for(selection_changed.wait(), timeout=self._SELECTION_TIMEOUT_SECONDS)
        self.assertListEqual(selection.get_selected_prim_paths(), [instance_path])

        await self.__destroy(window, widget)

    @open_test_project(_PROJECT_PATH)
    async def test_nickname_attribute_change(self):
        """Show an external nickname edit without a change in scroll position."""
        window, widget = await self.__setup_widget(height=220)
        context = omni.usd.get_context("")

        # Select the prototype and wait for the tree to scroll to its row.
        context.get_selection().set_selected_prim_paths([_NICKNAME_PROTOTYPE_PATH], False)
        field = await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH)
        self.assertEqual(field.widget.text, "Cube_01")
        scroll = ui_test.find(
            f"{window.title}//Frame/**/ScrollingFrame[*].identifier=='TreeSelectionScrollFrame'"
        ).widget
        app = omni.kit.app.get_app()
        async with asyncio.timeout(self._SELECTION_TIMEOUT_SECONDS):
            while scroll.scroll_y <= 0:
                await app.next_update_async()

        # Scroll toward the start of the tree, but keep the prototype row in view.
        centered_scroll = scroll.scroll_y
        centered_row_y = field.center.y
        scroll.scroll_y = centered_scroll - min(centered_scroll / 2, field.widget.computed_height)
        async with asyncio.timeout(self._SELECTION_TIMEOUT_SECONDS):
            while field.center.y == centered_row_y:
                await app.next_update_async()
        self.assertLess(scroll.scroll_y, centered_scroll)
        scroll_position = scroll.scroll_y
        row_y = field.center.y
        self.assertLess(scroll.screen_position_y, row_y)
        self.assertLess(row_y, scroll.screen_position_y + scroll.computed_height)

        # Author the nickname in the copied replacement layer without the nickname command.
        stage = context.get_stage()
        replacement_layer = Sdf.Layer.FindRelativeToLayer(stage.GetRootLayer(), "./replacements.usda")
        self.assertIsNotNone(replacement_layer)
        prim = stage.GetPrimAtPath(_NICKNAME_PROTOTYPE_PATH)
        self.assertTrue(prim.IsValid())
        with Usd.EditContext(stage, replacement_layer):
            self.assertTrue(
                prim.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True).Set("New Nickname")
            )

        # The new label appears at the same viewport position.
        field = await self.__wait_for_tree_row(window.title, _NICKNAME_PROTOTYPE_PATH, text="New Nickname")
        self.assertAlmostEqual(scroll.scroll_y, scroll_position, delta=0.5)
        self.assertAlmostEqual(field.center.y, row_y, delta=0.5)

        await self.__destroy(window, widget)

    @open_test_project(_PROJECT_PATH)
    async def test_nickname_indicator_click_toggles_name(self):
        """Switch the clicked prim name and update the dot tooltip without help from the row."""
        window, widget = await self.__setup_widget()
        context = omni.usd.get_context("")
        core = _get_prim_name_core_instance()
        self.addCleanup(omni.kit.undo.clear_history)
        prim_path = _NICKNAME_PROTOTYPE_PATH
        other_path = str(Sdf.Path(prim_path).ReplaceName("Cube"))
        self.assertTrue(core.is_global_display_on())
        initial_visibility = core.is_nickname_shown(prim_path)

        def restore_visibility():
            if core.is_nickname_shown(prim_path) != initial_visibility:
                core.toggle_local(prim_path)

        self.addCleanup(restore_visibility)
        if not initial_visibility:
            core.toggle_local(prim_path)
        self.assertTrue(core.set_nickname(prim_path, "Hero Cube"))
        self.assertTrue(core.set_nickname(other_path, "Other Cube"))
        nickname_tooltip = 'Nickname shown: "Hero Cube". Click the dot to show the prim name "Cube_01".'
        prim_name_tooltip = 'Prim name shown: "Cube_01". Click the dot to show the nickname "Hero Cube".'

        def find_dot(label: ui_test.WidgetRef) -> ui_test.WidgetRef:
            """Return the nickname dot on the same row as the label."""
            dots = ui_test.find_all(f"{window.title}//Frame/**/VStack[*].identifier=='prim_nickname_indicator'")
            return next(dot for dot in dots if abs(dot.center.y - label.center.y) < 4 and dot.center.x > label.center.x)

        # Select the prototype. Both the selected row and its neighbor show their nicknames.
        context.get_selection().set_selected_prim_paths([prim_path], False)
        label = await self.__wait_for_tree_row(window.title, prim_path, text="Hero Cube")
        await self.__wait_for_tree_row(window.title, other_path, text="Other Cube")
        self.assertEqual(find_dot(label).widget.tooltip, nickname_tooltip)

        # Click the dot twice. The neighbor keeps its nickname.
        for expected_name, expected_tooltip in (("Cube_01", prim_name_tooltip), ("Hero Cube", nickname_tooltip)):
            await find_dot(label).click()
            label = await self.__wait_for_tree_row(window.title, prim_path, text=expected_name)
            await self.__wait_for_tree_row(window.title, other_path, text="Other Cube")
            self.assertEqual(find_dot(label).widget.tooltip, expected_tooltip)

        await self.__destroy(window, widget)

    async def __enter_nickname(self, window_title: str, field: ui_test.WidgetRef, nickname: str):
        await field.double_click()
        selector = f"{window_title}//Frame/**/StringField[*].identifier=='item_prim'"
        async with asyncio.timeout(self._SELECTION_TIMEOUT_SECONDS):
            while (editor := ui_test.find(selector)) is None:
                await omni.kit.app.get_app().next_update_async()
        await editor.input(nickname, end_key=KeyboardInput.ENTER)


class ModifierKeyDownScope:
    """
    A context creator to emulate the holding down of modifier keys within a scope. This is a workaround to using
    KeyDownScope which did not directly work with modifiers such as left shift.
    """

    def __init__(self, key: KeyboardInput, human_delay_speed: int = 2):
        self._key = key
        self._human_delay_speed = human_delay_speed

    async def __aenter__(self):
        # The key must be passed as both key and modifier to get the modifier effect to work
        await self.emulate_keyboard(carb.input.KeyboardEventType.KEY_PRESS, self._key, self._key)
        await ui_test.human_delay(self._human_delay_speed)

    async def __aexit__(self, exc_type, exc, tb):
        # No modifier should be passed so the modifier effect does not get stuck
        await self.emulate_keyboard(carb.input.KeyboardEventType.KEY_RELEASE, self._key)
        await ui_test.human_delay(self._human_delay_speed)

    async def emulate_keyboard(self, event_type: KeyboardEventType, key: KeyboardInput, modifier: KeyboardInput = 0):
        keyboard = omni.appwindow.get_default_app_window().get_keyboard()
        carb.input.acquire_input_provider().buffer_keyboard_key_event(keyboard, event_type, key, modifier)
