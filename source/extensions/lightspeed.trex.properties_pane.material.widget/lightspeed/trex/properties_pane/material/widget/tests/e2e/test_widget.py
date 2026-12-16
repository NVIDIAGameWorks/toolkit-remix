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

import os
import shutil
import tempfile
from enum import Enum
from pathlib import Path

import carb
import carb.eventdispatcher
import carb.input
import carb.settings
import carb.tokens
import omni.appwindow
import omni.client
import omni.kit.clipboard
import omni.kit.undo
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from carb.input import KeyboardInput
from lightspeed.common import constants as _constants
from lightspeed.hdremix.renderer_settings.dlss_settings import SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.contexts import get_instance as _trex_contexts_instance
from lightspeed.trex.contexts.setup import Contexts as _Contexts
from lightspeed.trex.properties_pane.material.widget import SetupUI as _MaterialPropertiesWidget
from omni.flux.utils.common import path_utils as _path_utils
from omni.flux.utils.common.interactive_usd_notices import register_objects_changed_listener as _register_listener
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.projects import copy_test_project_to_temp
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.flux.validator.factory import BASE_HASH_KEY
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import arrange_windows, open_stage
from pxr import Gf, Sdf, Usd, UsdShade

MATERIAL_HASH = "BC868CE5A075ABB1"
MATERIAL_ROOT_PATH = "/RootNode/Looks/"
RELATIVE_SOURCE_TEXTURE_PATH = "project_example/sources/textures/"
RELATIVE_CAPTURE_TEXTURE_PATH = "project_example/deps/captures/materials/textures/"
METAL_WALL_ASSET_PARTIAL_BASENAME = "T_MetalPanelWall_HeavyRust_"
DLSS_MATERIAL_GROUP_PREFIXES = (
    "DLSS 3D-Guided Neural Rendering",
    "DLSS 3D-Guided Neural Generation",
    "DLSS Neural Rendering",
)
# Map of property name to whether it has a texture attribute set in the test material
PROPERTY_BRANCHES_MAP = {
    "Base Material": True,
    "Iridescence": False,
    "Specular": True,
    "Emission": False,
    "Animation": False,
    "Texture Transform": False,
    "Remix Flags": False,
    "Alpha Blending": False,
    "Filtering": False,
    "Normal": True,
    "Displacement": False,
    "Subsurface": False,
    "DLSS Neural Rendering": False,
}
BRANCHES_TO_EXPAND: list[bool] = list(PROPERTY_BRANCHES_MAP.values())
# texture types in order that they appear
TEXTURE_TYPES = ("albedo", "roughness", "metallic", "normal")


def _push_window_drop_event(asset_path):
    app_window = omni.appwindow.get_default_app_window()
    payload = dict(app_window.get_event_key())
    payload["paths"] = [asset_path]
    carb.eventdispatcher.get_eventdispatcher().dispatch_event(omni.appwindow.GLOBAL_EVENT_WINDOW_DROP, payload)


async def _wait_for_material_actions(max_updates: int = 300) -> None:
    """Wait until the open material menu replaces its loading item with the material actions.

    The menu loads its actions asynchronously from the MDL subidentifier of each shader. A cold MDL cache on a CI
    runner can make this load take seconds, so a fixed number of frames is not enough.

    Args:
        max_updates: Maximum number of app updates to wait before the caller checks the menu content.
    """
    for _ in range(max_updates):
        menu = ui.Menu.get_current()
        if menu is not None and all(
            child.identifier != "material_actions_loading" for child in ui.Inspector.get_children(menu)
        ):
            return
        await ui_test.human_delay(1)


class TestComponents(Enum):
    """
    Simple Enum used to find the components of interest during tests
    """

    CANCEL_BUTTON = 1
    PREVIOUS_BUTTON = 2
    NEXT_BUTTON = 3
    OPEN_OPTION = 4
    CREATE_OPTION = 5
    EDIT_OPTION = 6
    REMASTER_OPTION = 7
    PROJECT_STRING_FIELD = 8
    REMIX_STRING_FIELD = 9
    PROJECT_FILE_ICON = 0
    REMIX_FILE_ICON = 11
    CAPTURE_TREE = 12
    AVAILABLE_MODS_TREE = 13
    SELECTED_MODS_TREE = 14
    FILE_PICKER_DIRECTORY = 15
    FILE_PICKER_FILENAME = 16
    FILE_PICKER_OPEN = 17
    FILE_PICKER_CANCEL = 18


class TestMaterialPropertyWidget(AsyncTestCase):
    # Before running each test
    async def setUp(self):
        settings = carb.settings.get_settings()
        policy = "/persistent/app/material/dragDropMaterialPath"
        previous = settings.get(policy)
        if previous is None:
            self.addCleanup(settings.destroy_item, policy)
        else:
            self.addCleanup(settings.set, policy, previous)
        settings.set_string(policy, "relative")
        await arrange_windows()
        await open_stage(_get_test_data("usd/project_example/combined.usda"))
        # be sure that the replacement layer is the target layer
        layer_manager = _LayerManagerCore()
        layer_manager.set_edit_target_layer_of_type(_LayerType.replacement)

    # After running each test
    async def tearDown(self):
        pass

    async def __open_temp_project(self):
        temp_project_dir, stage_url = await copy_test_project_to_temp(
            "usd/project_example/combined.usda", "lightspeed.trex.app.resources"
        )
        self.addCleanup(temp_project_dir.cleanup)
        await open_stage(stage_url.path)
        layer_manager = _LayerManagerCore()
        layer_manager.set_edit_target_layer_of_type(_LayerType.replacement)

    async def __setup_widget(self, width=500):
        window = ui.Window("TestMaterialPropertyWidgetUI", height=800, width=width)
        with window.frame:
            with ui.HStack():
                mat_property_wid = _MaterialPropertiesWidget("")
                mat_property_wid.show(True)

        usd_context = omni.usd.get_context()

        # Create Material Property refresher for USD selection changed events
        def on_stage_event(_event):
            # Grab the USD selected prims
            prim_paths = list(set(usd_context.get_selection().get_selected_prim_paths()))
            items = [usd_context.get_stage().GetPrimAtPath(prim_path) for prim_path in prim_paths]

            # Grab prims and refresh the material properties
            mat_property_wid.refresh(items)  # NOTE: This occurs from AssetReplacementsPane in app

        # Subscribe to USD selection changes
        self._stage_event_delegate = get_eventdispatcher().observe_event(
            event_name=usd_context.stage_event_name(omni.usd.StageEventType.SELECTION_CHANGED),
            on_event=on_stage_event,
            observer_name="lightspeed.trex.properties_pane.material.widget:TestMaterialPropertyWidget.__setup_widget",
        )

        await ui_test.human_delay(human_delay_speed=1)

        return window, mat_property_wid

    async def __find_file_picker_buttons(self, window_title):
        components = {
            TestComponents.FILE_PICKER_DIRECTORY: ui_test.find(
                f"{window_title}//Frame/**/StringField[*].identifier=='filepicker_directory_path'"
            ),
            TestComponents.FILE_PICKER_FILENAME: ui_test.find(
                f"{window_title}//Frame/**/StringField[*].style_type_name_override=='Field'"
            ),
            TestComponents.FILE_PICKER_OPEN: ui_test.find(f"{window_title}//Frame/**/Button[*].text=='Choose'"),
            TestComponents.FILE_PICKER_CANCEL: (
                ui_test.find_all(f"{window_title}//Frame/**/Button[*].text=='Cancel'")[0]
                if ui_test.find_all(f"{window_title}//Frame/**/Button[*].text=='Cancel'")
                else None
            ),
        }

        for component, button in components.items():
            self.assertIsNotNone(button, msg=f"Unexpectedly None: {component}")

        return components

    def __check_override_exists(self, prim_spec, attr_name):
        # return false if there is no prim_spec in first place
        if not prim_spec:
            return False

        # check if the attribute exists in the prim spec
        if attr_name in prim_spec.attributes:
            attr_spec = prim_spec.attributes[attr_name]
            # check if it has a value
            if attr_spec.default is not None:
                return True
        return False

    async def __destroy(self, window, material_property_wid):
        self._stage_event_delegate = None

        material_property_wid.destroy()
        window.destroy()

        # destroy prompt dialogs to avoid unwanted references
        for other_window in ui.Workspace.get_windows():
            if other_window.title in {
                _constants.ASSET_NEED_INGEST_WINDOW_TITLE,
                _constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE,
            }:
                prompt_dialog_window = ui_test.find(other_window.title)
                if prompt_dialog_window:
                    prompt_dialog_window.widget.destroy()

    async def _get_texture_file_fields(self, _window):
        # expand all the property branches in reverse order to make sure buttons don't go offscreen
        property_branches = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_branch'")
        for index in range(len(property_branches) - 1, -1, -1):
            if BRANCHES_TO_EXPAND[index]:
                await property_branches[index].click()
                await ui_test.human_delay(7)

        # ensure the string fields exists: albedo,  metallic, roughness, normal
        texture_file_fields = ui_test.find_all(
            f"{_window.title}//Frame/**/StringField[*].identifier=='file_texture_string_field'"
        )
        self.assertEqual(len(texture_file_fields), len(TEXTURE_TYPES))

        return texture_file_fields

    async def _get_group_texture_file_fields(self, _window, group):
        group_index = list(PROPERTY_BRANCHES_MAP.keys()).index(group)
        property_branches = []
        for _ in range(20):
            property_branches = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_branch'")
            if len(property_branches) > group_index:
                break
            await ui_test.wait_n_updates(1)

        # We expand
        self.assertGreater(len(property_branches), group_index)
        await property_branches[group_index].click()
        await ui_test.human_delay(human_delay_speed=10)
        texture_file_fields = ui_test.find_all(
            f"{_window.title}//Frame/**/StringField[*].identifier=='file_texture_string_field'"
        )
        await ui_test.human_delay(4)
        self.assertTrue(texture_file_fields)

        return texture_file_fields

    async def test_select_one_prim_mesh(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)

            await ui_test.human_delay(human_delay_speed=3)

            # the frame material is visible
            none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
            frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
            for frame_none in none_frames:
                self.assertFalse(frame_none.widget.visible)
            self.assertTrue(frame_material.widget.visible)

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_set_dlss_neural_rendering_availability_updates_material_group_visibility(self):
        settings = carb.settings.get_settings()
        original_availability = settings.get(SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE)
        settings.set(SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE, False)
        _window = None
        _material_property_wid = None

        try:
            _window, _material_property_wid = await self.__setup_widget()
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
            await ui_test.human_delay(human_delay_speed=3)

            labels = [
                item.widget.text
                for item in ui_test.find_all(f"{_window.title}//Frame/**/Label[*]")
                if item.widget.visible
            ]
            self.assertIn("Base Material", labels)
            self.assertFalse(any(label.startswith(DLSS_MATERIAL_GROUP_PREFIXES) for label in labels))

            settings.set(SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE, True)
            await ui_test.human_delay(human_delay_speed=3)

            labels = [
                item.widget.text
                for item in ui_test.find_all(f"{_window.title}//Frame/**/Label[*]")
                if item.widget.visible
            ]
            self.assertEqual(
                sum(label.startswith(DLSS_MATERIAL_GROUP_PREFIXES) for label in labels),
                1,
            )
        finally:
            if _window is not None and _material_property_wid is not None:
                await self.__destroy(_window, _material_property_wid)
            if original_availability is None:
                settings.destroy_item(SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE)
            else:
                settings.set(SETTINGS_DLSS_NEURAL_RENDERING_AVAILABLE, original_availability)

    async def test_material_property_field_stays_inside_narrow_panel_when_shown_after_hidden_build(self):
        _window, _material_property_wid = await self.__setup_widget(width=240)

        try:
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")

            frame_material = ui_test.find(
                f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'"
            ).widget
            field_widget = texture_file_fields[0].widget
            field_right = field_widget.screen_position_x + field_widget.computed_width
            frame_right = frame_material.screen_position_x + frame_material.computed_width
            self.assertGreater(frame_material.computed_width, 0, "Material property panel has no rendered width")
            self.assertGreater(field_widget.computed_width, 0, "Material property field has no rendered width")
            self.assertGreaterEqual(
                field_widget.screen_position_x,
                frame_material.screen_position_x - 1,
                "Material property field begins outside the property panel",
            )
            self.assertLessEqual(
                field_right,
                frame_right + 1,
                f"Material property field right edge {field_right} exceeded panel right edge {frame_right}",
            )
        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_material_texture_string_field_emits_one_refresh_on_enter(self):
        _window, _material_property_wid = await self.__setup_widget()

        try:
            # Select a real material prim so the texture field group is populated.
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
            await ui_test.human_delay(human_delay_speed=3)

            # Open the Base Material group and use an existing ingested texture path.
            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")
            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds")
            notices = []
            subscription = _register_listener(
                usd_context.get_stage(), lambda notice, stage: notices.append((notice, stage))
            )
            try:
                # Type into the actual texture StringField and commit with Enter.
                await texture_file_fields[0].click()
                await ui_test.emulate_keyboard_press(
                    carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL
                )
                await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
                await texture_file_fields[0].input(asset_path, end_key=KeyboardInput.ENTER)
                for _ in range(60):
                    if notices:
                        break
                    await ui_test.wait_n_updates(1)

                # The committed edit should emit one grouped refresh notice.
                self.assertEqual(len(notices), 1)
                await ui_test.wait_n_updates(10)
                self.assertEqual(len(notices), 1)
            finally:
                subscription.Revoke()
        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_select_instance_mesh_prim(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"],
                False,
            )

            await ui_test.human_delay(human_delay_speed=3)

            # the frame material is visible
            none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
            frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
            for frame_none in none_frames:
                self.assertFalse(frame_none.widget.visible)
            self.assertTrue(frame_material.widget.visible)

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_select_nothing(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths([], False)

            await ui_test.human_delay(human_delay_speed=3)

            # the frame material is not visible
            none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
            frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
            for frame_none in none_frames:
                self.assertTrue(frame_none.widget.visible)
            self.assertFalse(frame_material.widget.visible)

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_on_captured_asset(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)
            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")

            # ensure the override is not yet on RootNode/Looks/...
            target_layer = usd_context.get_stage().GetEditTarget().GetLayer()
            prim_spec = target_layer.GetPrimAtPath("/RootNode/Looks/mat_BC868CE5A075ABB1/Shader")
            self.assertFalse(self.__check_override_exists(prim_spec, "asset inputs:diffuse_texture"))

            # we add a new texture
            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds")
            await texture_file_fields[0].click()
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
            await texture_file_fields[0].input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # ensure override is now on RootNode/Looks/...
            prim_spec = target_layer.GetPrimAtPath("/RootNode/Looks/mat_BC868CE5A075ABB1/Shader")
            self.assertTrue(self.__check_override_exists(prim_spec, "inputs:diffuse_texture"))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_on_replaced_asset_with_material(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"],
                False,
            )
            await ui_test.human_delay(human_delay_speed=10)
            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")

            # ensure the override is not yet on RootNode/meshes/...
            target_layer = usd_context.get_stage().GetEditTarget().GetLayer()
            prim_spec = target_layer.GetPrimAtPath(
                "/RootNode/meshes/mesh_BAC90CAA733B0859/"
                "ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Looks/CubeMaterial/Shader"
            )
            self.assertFalse(self.__check_override_exists(prim_spec, "asset inputs:diffuse_texture"))

            # we add a new texture
            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds")
            await texture_file_fields[0].click()
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
            await texture_file_fields[0].input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # ensure override is now on RootNode/meshes/...
            prim_spec = target_layer.GetPrimAtPath(
                "/RootNode/meshes/mesh_BAC90CAA733B0859/"
                "ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Looks/CubeMaterial/Shader"
            )
            self.assertTrue(self.__check_override_exists(prim_spec, "inputs:diffuse_texture"))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_ingested_texture(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )

            await ui_test.human_delay(human_delay_speed=10)
            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")

            # we add a new texture
            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds")
            await texture_file_fields[0].click()
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
            await texture_file_fields[0].input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # no ingestion window warning
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNone(ignore_ingestion_button)
            self.assertIsNone(cancel_ingestion_button)

            # The authored relative reference and displayed field still identify the entered texture.
            attribute = texture_file_fields[0].widget.model.attributes[-1]
            authored = (
                usd_context.get_stage().GetEditTarget().GetLayer().GetAttributeAtPath(attribute.GetPath()).default
            )
            self.assertFalse(Path(authored.path).is_absolute())
            self.assertEqual(texture_file_fields[0].widget.model.get_value_as_string(), authored.path)
            self.assertEqual(Path(attribute.Get().resolvedPath), Path(asset_path))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_not_ingested_texture_cancel(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )

            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")

            # we add a new texture
            original_text = texture_file_fields[0].widget.model.get_value_as_string()
            asset_path = _get_test_data("usd/project_example/sources/textures/not_ingested/16px_Diffuse.dds")
            await texture_file_fields[0].click()
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
            await texture_file_fields[0].input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # no ingestion window warning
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

            # text should go back like before
            self.assertEqual(original_text, texture_file_fields[0].widget.model.get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_not_ingested_texture_ignore(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")
            diffuse_texture_file_field = texture_file_fields[0]

            # we add a new texture
            asset_path = _get_test_data("usd/project_example/sources/textures/not_ingested/16px_Diffuse.dds")
            await diffuse_texture_file_field.click()
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
            await diffuse_texture_file_field.input(asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # no ingestion window warning
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNotNone(ignore_ingestion_button)
            self.assertIsNotNone(cancel_ingestion_button)

            await ignore_ingestion_button.click()
            await ui_test.human_delay(20)

            # Ignore permits the edit; formatting preserves the same un-ingested texture's identity.
            attribute = diffuse_texture_file_field.widget.model.attributes[-1]
            authored = (
                usd_context.get_stage().GetEditTarget().GetLayer().GetAttributeAtPath(attribute.GetPath()).default
            )
            self.assertFalse(Path(authored.path).is_absolute())
            self.assertEqual(diffuse_texture_file_field.widget.model.get_value_as_string(), authored.path)
            self.assertEqual(Path(attribute.Get().resolvedPath), Path(asset_path))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_ingested_texture_outside_project_dir_cancel(self):
        # Setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # Select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )

            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")
            diffuse_texture_file_field = texture_file_fields[0]

            # Create a temp directory to mimic a location for an external asset
            with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
                shutil.copy(_get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds"), temp_dir)
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds.meta"), temp_dir
                )
                await ui_test.human_delay(50)

                # We add a new texture
                original_text = diffuse_texture_file_field.widget.model.get_value_as_string()
                asset_path = _get_test_data(f"{temp_dir}/16px_Diffuse.dds")
                await diffuse_texture_file_field.click()
                await ui_test.emulate_keyboard_press(
                    carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL
                )
                await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
                await diffuse_texture_file_field.input(asset_path, end_key=KeyboardInput.ENTER)
                await ui_test.human_delay(3)

            # Ensure there is no ingestion window warning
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

            # Cancel import
            await cancel_external_asset_button.click()
            await ui_test.human_delay(5)

            # Text field should revert to the original path
            self.assertEqual(original_text, diffuse_texture_file_field.widget.model.get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_ingested_texture_outside_project_dir_copy_and_re_ref(self):
        # Setup
        # Temp project copy required because copy/re-ref writes the external texture into the opened project folder.
        await self.__open_temp_project()
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # Select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")
            diffuse_texture_file_field = texture_file_fields[0]

            # Create a temp directory to mimic a location for an external asset
            with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
                shutil.copy(_get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds"), temp_dir)
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds.meta"), temp_dir
                )
                await ui_test.human_delay(50)

                # We add a new texture
                asset_path = _get_test_data(f"{temp_dir}/16px_Diffuse.dds")
                await diffuse_texture_file_field.click()
                await ui_test.emulate_keyboard_press(
                    carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL
                )
                await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
                await diffuse_texture_file_field.input(asset_path, end_key=KeyboardInput.ENTER)
                await ui_test.human_delay(3)

                # Ensure there is no ingestion window warning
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

                # The original (external) asset path should not equal the field text
                self.assertNotEqual(asset_path, diffuse_texture_file_field.widget.model.get_value_as_string())

                # Make sure the metadata matches
                self.assertTrue(_path_utils.hash_match_metadata(file_path=asset_path, key=BASE_HASH_KEY))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_override_texture_not_ingested_texture_outside_project_dir_no_metadata_cancel(self):
        # Setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # Select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )

            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Base Material")
            diffuse_texture_file_field = texture_file_fields[0]

            # Create a temp directory to mimic a location for an external asset
            with tempfile.TemporaryDirectory(dir=_get_test_data("usd/")) as temp_dir:
                shutil.copy(_get_test_data("usd/project_example/sources/textures/ingested/16px_Diffuse.dds"), temp_dir)
                await ui_test.human_delay(50)

                # We add a new texture
                original_text = diffuse_texture_file_field.widget.model.get_value_as_string()
                asset_path = _get_test_data(f"{temp_dir}/16px_Diffuse.dds")
                await diffuse_texture_file_field.click()
                await ui_test.emulate_keyboard_press(
                    carb.input.KeyboardInput.A, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL
                )
                await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.DEL)
                await diffuse_texture_file_field.input(asset_path, end_key=KeyboardInput.ENTER)
                await ui_test.human_delay(3)

            # Make sure the ingestion window appears
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNone(ignore_ingestion_button)
            self.assertIsNotNone(cancel_ingestion_button)

            # Make sure the copy asset popup buttons do not exist
            copy_external_asset_button = ui_test.find(
                f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_external_asset_button = ui_test.find(
                f"{_constants.ASSET_OUTSIDE_OF_PROJ_DIR_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNone(copy_external_asset_button)
            self.assertIsNone(cancel_external_asset_button)

            # Cancel import
            await cancel_ingestion_button.click()
            await ui_test.human_delay(5)

            # Text should go back like before
            self.assertEqual(original_text, diffuse_texture_file_field.widget.model.get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_drop_texture(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test
        _material_property_wid.set_external_drag_and_drop(window_name=_window.title)

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Specular")

            context_inst = _trex_contexts_instance()
            context_inst.set_current_context(_Contexts.STAGE_CRAFT)

            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds")
            _push_window_drop_event(asset_path)
            await ui_test.human_delay(20)

            action_button = ui_test.find_all("Texture Assignment//Frame/**/Button[*].identifier=='AssignButton'")
            await action_button[0].click()
            await ui_test.human_delay(3)

            # no ingestion window warning
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNone(ignore_ingestion_button)
            self.assertIsNone(cancel_ingestion_button)

            # text should be the asset path
            rel_path = omni.client.normalize_url(
                omni.usd.make_path_relative_to_current_edit_target(asset_path)
            ).replace("\\", "/")
            self.assertEqual(rel_path, texture_file_fields[1].widget.model.get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_drop_texture_with_all_invalid_extensions_does_not_crash(self):
        # Arrange
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test
        _material_property_wid.set_external_drag_and_drop(window_name=_window.title)

        try:
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            context_inst = _trex_contexts_instance()
            context_inst.set_current_context(_Contexts.STAGE_CRAFT)

            # Act: drop a file whose extension is not in _SUPPORTED_TEXTURE_EXTENSIONS
            # — all payloads are filtered out, leaving dropped_paths empty.
            invalid_path = str(Path(tempfile.mkdtemp()) / "not_a_texture.txt")
            _push_window_drop_event(invalid_path)
            await ui_test.human_delay(20)

            # Assert: the drop was silently ignored — no texture assignment dialog opened
            action_button = ui_test.find_all("Texture Assignment//Frame/**/Button[*].identifier=='AssignButton'")
            self.assertEqual(len(action_button), 0)

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_texture_set_assignment(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            asset_path = _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds")
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_group_texture_file_fields(_window, "Specular")

            assign_button = ui_test.find_all(
                f"{_window.title}//Frame/**/Button[*].identifier=='AssignTextureSetButton'"
            )

            # Check that the texture in a similar texture set is also assigned
            await assign_button[0].click()
            await ui_test.human_delay(3)

            picker_buttons = await self.__find_file_picker_buttons("Select Texture Set")
            await ui_test.human_delay(50)
            await picker_buttons[TestComponents.FILE_PICKER_DIRECTORY].input(asset_path, end_key=KeyboardInput.ENTER)
            await picker_buttons[TestComponents.FILE_PICKER_OPEN].click()
            await ui_test.human_delay(10)

            action_button = ui_test.find_all("Texture Assignment//Frame/**/Button[*].identifier=='AssignButton'")
            await action_button[0].click()
            await ui_test.human_delay(3)

            rel_path = omni.usd.make_path_relative_to_current_edit_target(asset_path)
            self.assertEqual(
                OmniUrl(rel_path).path, OmniUrl(texture_file_fields[1].widget.model.get_value_as_string()).path
            )

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_texture_set_assignment_preserves_hidden_emissive_texture(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            with tempfile.TemporaryDirectory(
                dir=_get_test_data("usd/project_example/sources/textures/ingested/")
            ) as temp_dir:
                temp_dir_obj = Path(temp_dir)
                source_texture = _get_test_data(
                    "usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds"
                )
                source_texture_meta = _get_test_data(
                    "usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds.meta"
                )
                asset_path = temp_dir_obj / "test_emissive.e.rtex.dds"
                shutil.copy(source_texture, asset_path)
                shutil.copy(source_texture_meta, temp_dir_obj / "test_emissive.e.rtex.dds.meta")

                # select
                usd_context = omni.usd.get_context()
                usd_context.get_selection().set_selected_prim_paths(
                    ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
                )
                await ui_test.human_delay(human_delay_speed=10)

                material_items = {
                    value_model.attributes[0].GetName(): item
                    for item in _material_property_wid._material_properties_widget.property_model.get_all_items(
                        include_hidden=True
                    )
                    for value_model in item.value_models
                }
                enable_emission_item = material_items["inputs:enable_emission"]
                emissive_texture_item = material_items["inputs:emissive_mask_texture"]
                self.assertTrue(emissive_texture_item.hidden)

                assign_button = ui_test.find_all(
                    f"{_window.title}//Frame/**/Button[*].identifier=='AssignTextureSetButton'"
                )

                # Check that hidden texture fields are assigned before they are made visible
                await assign_button[0].click()
                await ui_test.human_delay(3)

                picker_buttons = await self.__find_file_picker_buttons("Select Texture Set")
                await ui_test.human_delay(50)
                await picker_buttons[TestComponents.FILE_PICKER_DIRECTORY].input(
                    str(asset_path), end_key=KeyboardInput.ENTER
                )
                await picker_buttons[TestComponents.FILE_PICKER_OPEN].click()
                await ui_test.human_delay(10)

                action_button = ui_test.find_all("Texture Assignment//Frame/**/Button[*].identifier=='AssignButton'")
                await action_button[0].click()
                await ui_test.human_delay(3)

                enable_emission_item.value_models[0].set_value(True)
                await ui_test.human_delay(3)

                rel_path = omni.client.normalize_url(
                    omni.usd.make_path_relative_to_current_edit_target(str(asset_path))
                ).replace("\\", "/")
                self.assertFalse(emissive_texture_item.hidden)
                self.assertEqual(rel_path, emissive_texture_item.value_models[0].get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_texture_set_multiple_assignment(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # Create a temp directory to create a variety of files
            with tempfile.TemporaryDirectory(
                dir=_get_test_data("usd/project_example/sources/textures/ingested/")
            ) as temp_dir:
                temp_dir_obj = Path(temp_dir)
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds"),
                    temp_dir_obj / "testa_metallic.m.rtex.dds",
                )
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds.meta"),
                    temp_dir_obj / "testa_metallic.m.rtex.dds.meta",
                )
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds"),
                    temp_dir_obj / "testb_metallic.m.rtex.dds",
                )
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_metallic.m.rtex.dds"),
                    temp_dir_obj / "testc_metallic.m.rtex.dds",
                )
                shutil.copy(
                    _get_test_data(
                        "usd/project_example/sources/textures/ingested/16px_normal_OTH_Normal.n.rtex.dds.meta"
                    ),
                    temp_dir_obj / "testa_normal_OTH_Normal.n.rtex.dds",
                )
                shutil.copy(
                    _get_test_data(
                        "usd/project_example/sources/textures/ingested/16px_normal_OTH_Normal.n.rtex.dds.meta"
                    ),
                    temp_dir_obj / "testa_normal_OTH_Normal.n.rtex.dds.meta",
                )
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_normal_OTH_Normal.n.rtex.dds"),
                    temp_dir_obj / "testb_normal_OTH_Normal.n.rtex.dds",
                )
                shutil.copy(
                    _get_test_data("usd/project_example/sources/textures/ingested/16px_normal_OTH_Normal.n.rtex.dds"),
                    temp_dir_obj / "testc_normal_OTH_Normal.n.rtex.dds",
                )

                # select
                usd_context = omni.usd.get_context()
                usd_context.get_selection().set_selected_prim_paths(
                    ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
                )
                asset_path = temp_dir_obj / "testa_metallic.m.rtex.dds"

                await ui_test.human_delay(human_delay_speed=10)
                texture_file_fields = await self._get_texture_file_fields(_window)

                assign_button = ui_test.find_all(
                    f"{_window.title}//Frame/**/Button[*].identifier=='AssignTextureSetButton'"
                )

                # Check that the texture in a similar texture set is also assigned
                await assign_button[0].click()
                await ui_test.human_delay(3)

                picker_buttons = await self.__find_file_picker_buttons("Select Texture Set")
                await ui_test.human_delay(50)
                await picker_buttons[TestComponents.FILE_PICKER_DIRECTORY].input(
                    str(asset_path), end_key=KeyboardInput.ENTER
                )
                await picker_buttons[TestComponents.FILE_PICKER_OPEN].click()
                await ui_test.human_delay(20)

                action_button = ui_test.find("Texture Assignment//Frame/**/Button[*].identifier=='AssignButton'")
                await action_button.click()
                await ui_test.human_delay(3)

                ignore_ingestion_button = ui_test.find(
                    f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
                )
                await ignore_ingestion_button.click()
                await ui_test.human_delay(3)

                texture_names = {
                    "testa_metallic.m.rtex.dds": 2,
                    "testa_normal_OTH_Normal.n.rtex.dds": 3,
                }

                for texture_name, index in texture_names.items():
                    dirname = Path(asset_path).parent
                    texture = dirname / texture_name
                    rel_path = omni.client.normalize_url(
                        omni.usd.make_path_relative_to_current_edit_target(str(texture))
                    ).replace("\\", "/")
                    with self.subTest(name=rel_path):
                        self.assertEqual(rel_path, texture_file_fields[index].widget.model.get_value_as_string())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_copy_from_material_label_copy_menu(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            # ensure the material label exists
            material_name_label = ui_test.find(f"{_window}//Frame/**/Label[*].identifier=='material_label'")
            self.assertIsNotNone(material_name_label)

            # test path copy
            await material_name_label.click(right_click=True)
            await ui_test.human_delay(5)
            await omni.kit.ui_test.menu.select_context_menu("Copy Material Path")
            await ui_test.human_delay(15)
            copied_text = omni.kit.clipboard.paste()
            self.assertEqual(copied_text, f"{MATERIAL_ROOT_PATH}mat_{MATERIAL_HASH}")

            # test hash copy
            await material_name_label.click(right_click=True)
            await ui_test.human_delay(5)
            await omni.kit.ui_test.menu.select_context_menu("Copy Material Hash")
            await ui_test.human_delay(15)
            copied_text = omni.kit.clipboard.paste()
            self.assertEqual(copied_text, MATERIAL_HASH)

            # test hash copy
            await material_name_label.click(right_click=True)
            await ui_test.human_delay(5)
            await omni.kit.ui_test.menu.select_context_menu("Copy Material MDL Path")
            await ui_test.human_delay(15)
            copied_text = omni.kit.clipboard.paste()
            self.assertTrue(copied_text.endswith("AperturePBR_Opacity.mdl"))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_copy_from_texture_string_field_copy_menu(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_texture_file_fields(_window)

            # test diffuse material full file path copy
            await texture_file_fields[0].click(right_click=True)
            await ui_test.human_delay(5)
            await omni.kit.ui_test.menu.select_context_menu("Copy Full File Path")
            await ui_test.human_delay(15)
            copied_text = omni.kit.clipboard.paste()

            full_path = os.path.abspath(copied_text)
            start_index = full_path.find("project_example")
            relative_path = full_path[start_index:].replace(os.sep, "/")
            self.assertEqual(relative_path, f"{RELATIVE_CAPTURE_TEXTURE_PATH}{MATERIAL_HASH}.dds")

            # test diffuse material hash copy
            await texture_file_fields[0].click(right_click=True)
            await ui_test.human_delay(5)
            await omni.kit.ui_test.menu.select_context_menu("Copy File Path Hash")
            await ui_test.human_delay(15)
            copied_text = omni.kit.clipboard.paste()
            self.assertEqual(copied_text, MATERIAL_HASH)

            # test maps
            for index, texture_type in enumerate(TEXTURE_TYPES[1:], start=1):
                # test full file path copy
                await texture_file_fields[index].click(right_click=True)
                await ui_test.human_delay(5)
                await omni.kit.ui_test.menu.select_context_menu("Copy Full File Path")
                await ui_test.human_delay(5)
                copied_text = omni.kit.clipboard.paste()
                await ui_test.human_delay(10)

                full_path = os.path.abspath(copied_text)
                start_index = full_path.find("project_example")
                relative_path = full_path[start_index:].replace(os.sep, "/")
                self.assertEqual(
                    relative_path,
                    f"{RELATIVE_SOURCE_TEXTURE_PATH}{METAL_WALL_ASSET_PARTIAL_BASENAME}{texture_type}.png",
                )

                # ensure material hash copy is disabled
                await texture_file_fields[index].click(right_click=True)
                await ui_test.human_delay(5)
                context_menu = await omni.kit.ui_test.menu.get_context_menu()
                await ui_test.human_delay(5)
                self.assertFalse("Copy File Path Hash" in context_menu.get("_"))

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_texture_transform_vector_controls_author_and_reset_material_defaults(self):
        """Discover pinned material vector defaults, edit their controls, and reset the authored values."""
        for material_name in ("AperturePBR_Opacity", "AperturePBR_Translucent"):
            with self.subTest(title=material_name):
                await self.__open_temp_project()
                context = omni.usd.get_context("")
                stage = context.get_stage()
                shader_path = f"{MATERIAL_ROOT_PATH}mat_{MATERIAL_HASH}/Shader"
                material_definition = Path(
                    carb.tokens.get_tokens_interface().resolve(
                        f"${{lightspeed.trex.app.resources}}/deps/omni_core_materials/Base/{material_name}.mdl"
                    )
                )
                self.assertTrue(material_definition.is_file())
                stage.GetAttributeAtPath(f"{shader_path}.info:mdl:sourceAsset").Set(
                    Sdf.AssetPath(material_definition.as_posix())
                )
                stage.GetAttributeAtPath(f"{shader_path}.info:mdl:sourceAsset:subIdentifier").Set(material_name)
                window, material_widget = await self.__setup_widget()
                try:
                    # Select the fixture mesh with the pinned MDL, then expand its discovered material group.
                    context.get_selection().set_selected_prim_paths(
                        ["/RootNode/instances/inst_CED45075A077A49A_0/mesh"], False
                    )
                    await ui_test.human_delay()
                    group_label_query = f"{window.title}//Frame/**/Label[*].text=='Texture Transform'"
                    group_label = await ui_test.find_with_retry(group_label_query)
                    self.assertIsNotNone(group_label)
                    group_label.widget.scroll_here_y(0.1)
                    # Material refresh can replace the label before its new layout has been computed.
                    branches = []
                    for _ in range(30):
                        group_label = ui_test.find(group_label_query)
                        if (
                            group_label is not None
                            and group_label.widget.computed_width > 0
                            and group_label.widget.computed_height > 0
                        ):
                            branches = [
                                branch
                                for branch in ui_test.find_all(
                                    f"{window.title}//Frame/**/Image[*].identifier=='property_branch'"
                                )
                                if abs(branch.center.y - group_label.center.y) <= 8
                                and branch.center.x < group_label.center.x
                            ]
                            if branches:
                                break
                        await ui_test.wait_n_updates(1)
                    self.assertTrue(
                        branches,
                        f"Texture Transform label and expansion icon did not finish layout for {material_name}",
                    )
                    branch = min(branches, key=lambda entry: group_label.center.x - entry.center.x)
                    if branch.widget.style_type_name_override == "TreeView.Item.Plus":
                        await branch.click()
                        await ui_test.human_delay()

                    for name, display_name, default_value in (
                        ("texture_scale", "Texture Scale", Gf.Vec2f(1, 1)),
                        ("texture_offset", "Texture Offset", Gf.Vec2f(0, 0)),
                    ):
                        with self.subTest(title=f"{material_name}.{name}"):
                            attribute_path = f"{shader_path}.inputs:{name}"
                            fields = [
                                field
                                for field in ui_test.find_all(f"{window.title}//Frame/**/FloatBoundedDrag[*]")
                                if attribute_path in field.widget.identifier.split(",")
                            ]
                            self.assertEqual(len(fields), 2)
                            fields.sort(key=lambda field: field.center.x)
                            self.assertEqual(
                                [field.widget.model.get_value_as_float() for field in fields], list(default_value)
                            )
                            attribute = stage.GetAttributeAtPath(attribute_path)
                            self.assertFalse(attribute and attribute.HasAuthoredValue())

                            # Editing Y through its drag field must preserve X and the material's reset defaults.
                            fields[1].widget.scroll_here_y(0.5)
                            await ui_test.human_delay()
                            await fields[1].drag_and_drop(fields[1].center + ui_test.Vec2(40, 0))
                            await ui_test.human_delay()
                            attribute = stage.GetAttributeAtPath(attribute_path)
                            self.assertTrue(attribute.HasAuthoredValue())
                            self.assertEqual(attribute.Get()[0], default_value[0])
                            self.assertNotEqual(attribute.Get()[1], default_value[1])
                            self.assertAlmostEqual(attribute.Get()[1], fields[1].widget.model.get_value_as_float())

                            # Click the row's reset indicator and verify the complete authored vector is restored.
                            reset_indicators = [
                                indicator
                                for indicator in ui_test.find_all(f"{window.title}//Frame/**/Circle[*]")
                                if display_name in indicator.widget.tooltip
                                and indicator.widget.style_type_name_override == "OverrideIndicator"
                            ]
                            self.assertEqual(len(reset_indicators), 1)
                            await reset_indicators[0].click()
                            await ui_test.human_delay()
                            self.assertEqual(stage.GetAttributeAtPath(attribute_path).Get(), default_value)
                finally:
                    try:
                        await self.__destroy(window, material_widget)
                    finally:
                        await context.close_stage_async()

    async def test_burger_menu_populates(self):
        """Resolve the selected material's MDL file, convert through its menu, and undo."""
        await self.__open_temp_project()
        _window, _material_property_wid = await self.__setup_widget()

        try:
            # select
            usd_context = omni.usd.get_context("")
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(10)

            # The copied path must already resolve on the first selection, before opening the conversion menu.
            material_name_label = ui_test.find(f"{_window.title}//Frame/**/Label[*].identifier=='material_label'")
            self.assertIsNotNone(material_name_label)
            omni.kit.clipboard.copy("")
            await material_name_label.click(right_click=True)
            await ui_test.human_delay(5)
            await ui_test.menu.select_context_menu("Copy Material MDL Path")
            await ui_test.human_delay(15)
            copied_mdl_path = Path(omni.kit.clipboard.paste())
            expected_mdl_path = Path(
                carb.tokens.get_tokens_interface().resolve(
                    "${lightspeed.trex.app.resources}/deps/omni_core_materials/Base/AperturePBR_Opacity.mdl"
                )
            )
            self.assertTrue(copied_mdl_path.is_file(), f"First selection copied an invalid MDL path: {copied_mdl_path}")
            self.assertEqual(copied_mdl_path.resolve(), expected_mdl_path.resolve())

            # grab burger menu and click
            # NOTE: There are value grabbing limitations with `omni.kit.ui_test.menu`
            menu_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='menu_burger_image'")
            self.assertIsNotNone(menu_image)
            await menu_image.click()
            await _wait_for_material_actions()

            # grab hamburger menu and ensure it is populated correctly
            context_menu = await omni.kit.ui_test.menu.get_context_menu()
            self.assertIn("_", context_menu, f"No enabled material actions after first selection: {context_menu}")
            self.assertIn("Convert to Translucent", context_menu["_"])

            # Covers populated-menu dismissal; pending-work dismissal through user input is not covered.
            await ui_test.emulate_mouse_move_and_click(menu_image.position - ui_test.Vec2(10, 0))
            await ui_test.human_delay(10)
            self.assertIsNone(_material_property_wid._SetupUI__menu)
            self.assertIsNone(_material_property_wid._material_menu_task)

            # select something different
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_CED45075A077A49A_0/mesh"], False
            )
            await ui_test.human_delay(10)

            # grab burger menu and click
            menu_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='menu_burger_image'")
            self.assertIsNotNone(menu_image)
            await menu_image.click()
            await _wait_for_material_actions()

            # grab hamburger menu and ensure it is populated correctly
            context_menu = await omni.kit.ui_test.menu.get_context_menu()
            self.assertIn("_", context_menu, f"No enabled material actions after changing selection: {context_menu}")
            self.assertIn("Convert to Translucent", context_menu["_"])
            self.assertTrue(
                any(
                    "/RootNode/instances/inst_CED45075A077A49A_0/mesh" in child.tooltip
                    for child in ui.Inspector.get_children(ui.Menu.get_current())
                )
            )

            # Convert through the reopened menu and verify the authored material reference.
            stage = usd_context.get_stage()

            def refresh_material_properties():
                """Use the app's synchronous material-change refresh wiring during conversion."""
                selected_paths = usd_context.get_selection().get_selected_prim_paths()
                _material_property_wid.refresh([stage.GetPrimAtPath(path) for path in selected_paths])

            _material_changed_subscription = _material_property_wid.subscribe_on_material_changed(
                refresh_material_properties
            )
            replacement_layer = Sdf.Layer.FindOrOpen(stage.GetRootLayer().ComputeAbsolutePath("./replacements.usda"))
            self.assertIsNotNone(replacement_layer)
            self.assertEqual(stage.GetEditTarget().GetLayer(), replacement_layer)
            material_path = f"{MATERIAL_ROOT_PATH}mat_{MATERIAL_HASH}"
            material_spec = replacement_layer.GetPrimAtPath(material_path)
            self.assertIsNotNone(material_spec)
            references_before = material_spec.GetInfo(Sdf.PrimSpec.ReferencesKey)
            source_path = f"{material_path}/Shader.info:mdl:sourceAsset"
            identifier_path = f"{source_path}:subIdentifier"
            source_before = stage.GetAttributeAtPath(source_path).Get().path
            identifier_before = stage.GetAttributeAtPath(identifier_path).Get()
            self.assertEqual(source_before, "AperturePBR_Opacity.mdl")
            self.assertEqual(identifier_before, "AperturePBR_Opacity")

            await ui_test.menu.select_context_menu("Convert to Translucent")
            await ui_test.human_delay()
            for _ in range(120):
                if (
                    stage.GetAttributeAtPath(source_path).Get().path == "AperturePBR_Translucent.mdl"
                    and stage.GetAttributeAtPath(identifier_path).Get() == "AperturePBR_Translucent"
                ):
                    break
                await ui_test.human_delay(1)
            else:
                self.fail(
                    "Convert to Translucent did not update the material source and subidentifier within 120 updates"
                )

            self.assertEqual(stage.GetAttributeAtPath(identifier_path).Get(), "AperturePBR_Translucent")
            self.assertEqual(stage.GetAttributeAtPath(source_path).Get().path, "AperturePBR_Translucent.mdl")
            references = replacement_layer.GetPrimAtPath(material_path).referenceList.explicitItems
            self.assertEqual(len(references), 1)
            self.assertEqual(Path(references[0].assetPath).as_posix(), "materials/AperturePBR_Translucent.usda")
            self.assertEqual(references[0].primPath, Sdf.Path("/Looks/mat_AperturePBR_Translucent"))
            self.assertIsNone(_material_property_wid._SetupUI__menu)
            self.assertIsNone(_material_property_wid._material_menu_task)

            # One undo restores the complete reference list-op and the original opaque shader.
            omni.kit.undo.undo()
            await ui_test.human_delay()
            for _ in range(120):
                if (
                    stage.GetAttributeAtPath(source_path).Get().path == source_before
                    and stage.GetAttributeAtPath(identifier_path).Get() == identifier_before
                ):
                    break
                await ui_test.human_delay(1)
            else:
                self.fail("Undo did not restore the material source and subidentifier within 120 updates")

            self.assertEqual(
                replacement_layer.GetPrimAtPath(material_path).GetInfo(Sdf.PrimSpec.ReferencesKey),
                references_before,
            )
            self.assertEqual(stage.GetAttributeAtPath(source_path).Get().path, source_before)
            self.assertEqual(stage.GetAttributeAtPath(identifier_path).Get(), identifier_before)

            # The restored material still has a working menu that releases ownership when dismissed.
            menu_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='menu_burger_image'")
            self.assertIsNotNone(menu_image)
            await menu_image.click()
            await _wait_for_material_actions()
            context_menu = await ui_test.menu.get_context_menu()
            self.assertIn("_", context_menu, f"No enabled material actions after undo: {context_menu}")
            self.assertIn("Convert to Translucent", context_menu["_"])
            self.assertIs(_material_property_wid._SetupUI__menu, ui.Menu.get_current())
            await ui_test.emulate_mouse_move_and_click(menu_image.position - ui_test.Vec2(10, 0))
            await ui_test.human_delay(10)
            self.assertIsNone(_material_property_wid._SetupUI__menu)
            self.assertIsNone(_material_property_wid._material_menu_task)

        finally:
            try:
                await self.__destroy(_window, _material_property_wid)
            finally:
                await omni.usd.get_context("").close_stage_async()

    async def test_material_menu_entries_write_the_material_type_they_name(self):
        """Create a cube's override and convert a shared material through the menu, each to the type it names."""
        await self.__open_temp_project()
        _window, _material_property_wid = await self.__setup_widget()
        usd_context = omni.usd.get_context("")
        stage = usd_context.get_stage()
        part = "ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"
        cube = stage.GetPrimAtPath(f"/RootNode/meshes/mesh_BAC90CAA733B0859/{part}")
        shared_identifier = f"{MATERIAL_ROOT_PATH}mat_{MATERIAL_HASH}/Shader.info:mdl:sourceAsset:subIdentifier"

        def get_cube_override_type() -> str | None:
            """Get the MDL material of the cube's own override, or None while the cube has none."""
            material, _ = UsdShade.MaterialBindingAPI(cube).ComputeBoundMaterial()
            if material.GetPath().GetParentPath() != cube.GetPath():
                return None
            return UsdShade.Shader(material.GetPrim().GetChild("Shader")).GetSourceAssetSubIdentifier("mdl")

        async def choose(prim_path: str, entry: str) -> None:
            """Select an object, open the material menu and pick an entry, as the user does."""
            usd_context.get_selection().set_selected_prim_paths([prim_path], False)
            await ui_test.human_delay(10)
            menu_image = ui_test.find(f"{_window.title}//Frame/**/Image[*].identifier=='menu_burger_image'")
            self.assertIsNotNone(menu_image)
            await menu_image.click()
            await _wait_for_material_actions()
            await ui_test.menu.select_context_menu(entry)
            await ui_test.human_delay()

        async def wait_for(read, expected: str, entry: str) -> None:
            """Wait until the stage shows what an entry wrote."""
            for _ in range(120):
                if read() == expected:
                    return
                await ui_test.human_delay(1)
            self.fail(f"{entry} did not write {expected} within 120 updates")

        try:
            # On a cube of a replacement, each Create Material Override entry gives it its own material of that type.
            for entry, expected in (
                ("Create Material Override (Translucent)", "AperturePBR_Translucent"),
                ("Create Material Override (Opaque)", "AperturePBR_Opacity"),
            ):
                await choose(f"/RootNode/instances/inst_BAC90CAA733B0859_0/{part}", entry)
                await wait_for(get_cube_override_type, expected, entry)

            # On a captured object, each Convert entry changes the shared capture material to that type.
            for entry, expected in (
                ("Convert to Translucent", "AperturePBR_Translucent"),
                ("Convert to Opaque", "AperturePBR_Opacity"),
            ):
                await choose("/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh", entry)
                await wait_for(lambda: stage.GetAttributeAtPath(shared_identifier).Get(), expected, entry)
        finally:
            try:
                await self.__destroy(_window, _material_property_wid)
            finally:
                await omni.usd.get_context("").close_stage_async()

    async def test_texture_string_field_tooltips_set_and_update(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_texture_file_fields(_window)

            # test diffuse material tooltip in comparison to the asset path
            string_field_mouse_offset = ui_test.Vec2(10, 10)
            await ui_test.emulate_mouse_move(texture_file_fields[0].position + string_field_mouse_offset)
            await ui_test.human_delay(5)
            asset_path = _get_test_data(f"usd/{RELATIVE_CAPTURE_TEXTURE_PATH}{MATERIAL_HASH}.dds")
            self.assertEqual(texture_file_fields[0].widget.tooltip.lower(), asset_path.lower())

            # check that each of the string fields have tooltips after mouse hovered - tooltip is set upon initial hover
            for index, texture_type in enumerate(TEXTURE_TYPES[1:], start=1):
                # move cursor directly over the string field
                await ui_test.emulate_mouse_move(texture_file_fields[index].position + string_field_mouse_offset)
                await ui_test.human_delay(5)

                # ensure that the tooltips are accurate with the asset path
                asset_path = _get_test_data(
                    f"usd/{RELATIVE_SOURCE_TEXTURE_PATH}{METAL_WALL_ASSET_PARTIAL_BASENAME}{texture_type}.png"
                )
                self.assertEqual(texture_file_fields[index].widget.tooltip.lower(), asset_path.lower())

            # change the metallic texture to roughness asset
            roughness_texture_asset_path = _get_test_data(
                f"usd/{RELATIVE_SOURCE_TEXTURE_PATH}{METAL_WALL_ASSET_PARTIAL_BASENAME}roughness.png"
            )
            await texture_file_fields[1].input(roughness_texture_asset_path, end_key=KeyboardInput.ENTER)
            await ui_test.human_delay(3)

            # no ingestion window warning
            ignore_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='confirm_button'"
            )
            cancel_ingestion_button = ui_test.find(
                f"{_constants.ASSET_NEED_INGEST_WINDOW_TITLE}//Frame/**/Button[*].name=='cancel_button'"
            )
            self.assertIsNotNone(ignore_ingestion_button)
            self.assertIsNotNone(cancel_ingestion_button)
            await ignore_ingestion_button.click()
            await ui_test.human_delay(10)

            # move mouse off
            await ui_test.emulate_mouse_move(texture_file_fields[1].position - string_field_mouse_offset)
            await ui_test.human_delay(5)

            # check that the tooltip got updated
            await ui_test.emulate_mouse_move(texture_file_fields[1].position + string_field_mouse_offset)
            await ui_test.human_delay(5)
            self.assertEqual(texture_file_fields[1].widget.tooltip.lower(), roughness_texture_asset_path.lower())

        finally:
            await self.__destroy(_window, _material_property_wid)

    async def test_texture_string_field_tooltips_with_different_layer_and_edit_target(self):
        # setup
        _window, _material_property_wid = await self.__setup_widget()  # Keep in memory during test

        try:
            # select
            usd_context = omni.usd.get_context()
            usd_context.get_selection().set_selected_prim_paths(
                ["/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"], False
            )
            await ui_test.human_delay(human_delay_speed=10)

            texture_file_fields = await self._get_texture_file_fields(_window)

            # test diffuse material tooltip
            string_field_mouse_offset = ui_test.Vec2(10, 10)
            await ui_test.emulate_mouse_move(texture_file_fields[0].position + string_field_mouse_offset)
            await ui_test.human_delay(5)
            asset_path = _get_test_data(f"usd/{RELATIVE_CAPTURE_TEXTURE_PATH}{MATERIAL_HASH}.dds")
            self.assertEqual(texture_file_fields[0].widget.tooltip.lower(), asset_path.lower())

            # change edit target to the root layer
            stage = usd_context.get_stage()
            root_layer = stage.GetRootLayer()
            stage.SetEditTarget(root_layer)

            # test diffuse material tooltip with a different edit target (root layer)
            await ui_test.emulate_mouse_move(texture_file_fields[0].position + string_field_mouse_offset)
            await ui_test.human_delay(5)
            asset_path = _get_test_data(f"usd/{RELATIVE_CAPTURE_TEXTURE_PATH}{MATERIAL_HASH}.dds")
            self.assertEqual(texture_file_fields[0].widget.tooltip.lower(), asset_path.lower())

            # move mouse off
            await ui_test.emulate_mouse_move(texture_file_fields[0].position - string_field_mouse_offset)
            await ui_test.human_delay(5)

            # find a less powerful sublayer and set it as the edit target
            sublayer = None
            for sublayer_path in root_layer.subLayerPaths:
                if "/captures/capture.usda" in sublayer_path:
                    sublayer = Sdf.Layer.FindOrOpenRelativeToLayer(root_layer, sublayer_path)
                    break

            self.assertIsNotNone(sublayer)
            stage.SetEditTarget(Usd.EditTarget(sublayer))

            # test diffuse material tooltip with a different edit target (sublayer)
            await ui_test.emulate_mouse_move(texture_file_fields[0].position + string_field_mouse_offset)
            await ui_test.human_delay(5)
            asset_path = _get_test_data(f"usd/{RELATIVE_CAPTURE_TEXTURE_PATH}{MATERIAL_HASH}.dds")
            self.assertEqual(texture_file_fields[0].widget.tooltip.lower(), asset_path.lower())

        finally:
            await self.__destroy(_window, _material_property_wid)
