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

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from unittest import mock

import omni.kit.undo
import omni.kit.usd.layers as layers
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from carb.input import KEYBOARD_MODIFIER_FLAG_CONTROL, KeyboardInput
from lightspeed.common.constants import PARTICLE_SCHEMA_NAME
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.contexts.extension import get_instance as _get_context_manager
from lightspeed.trex.contexts.setup import Contexts as _Contexts
from lightspeed.trex.hotkeys import TrexHotkeyEvent as _TrexHotkeyEvent
from lightspeed.trex.hotkeys import get_global_hotkey_manager as _get_global_hotkey_manager
from lightspeed.trex.properties_pane.particle.widget.particle_lookup_table import (
    get_particle_lookup_table as _get_particle_lookup_table,
)
from lightspeed.trex.properties_pane.widget import AssetReplacementsPane as _AssetReplacementsPane
from lightspeed.trex.properties_pane.widget import setup_ui
from omni.flux.property_widget_builder.model.usd import USDAttributeItem
from omni.flux.property_widget_builder.model.usd import USDAttrListItem
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.flux.layer_tree.usd.widget import LayerTransferTarget as _LayerTransferTarget
from omni.flux.property_widget_builder.widget import ItemGroup
from omni.flux.property_widget_builder.widget import PropertyWidget
from omni.flux.utils.tests.projects import copy_test_project_to_temp
from omni.flux.utils.widget.file_pickers import destroy_file_picker
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import arrange_windows, open_stage
from omni.kit.ui_test import Vec2
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade

__all__ = ["TestAssetReplacementsWidget"]

_PARTICLE_GRADIENT_EDITOR_TITLE = "Min Color Values - Gradient Editor"
_EDITOR_IDENTITY = "###PropertyPanelFloatingEditor_"
_CREATE_MESH_EMITTER_BUTTON = "create_mesh_emitter_button"
_CREATE_MATERIAL_EMITTER_BUTTON = "create_material_emitter_button"
_PARTICLE_GRAVITY_ATTRIBUTE = "primvars:particle:gravityForce"

NUM_PIN_ICONS = 4  # Object, Material, Particles, Logic
NUM_COLLAPSABLE_FRAMES = 7  # Object, Material, Particles, Logic, Selection Tree, Bookmark Tree, History
_TRANSFER_ALL_MODIFICATIONS_LABEL = "Transfer All Property Modifications to Layer..."
_TRANSFER_MATERIAL_MESH_PATH = "/RootNode/meshes/transfer_workflow_material_mesh/mesh"
_TRANSFER_MATERIAL_SHADER_PATH = "/RootNode/Looks/transfer_workflow_material/Shader"
_TRANSFER_WINDOW_TITLES = (
    "Transfer Modification to Layer",
    "Transfer Definition to Layer",
    "Transfer Layer Changes to Layer",
)


class TestAssetReplacementsWidget(AsyncTestCase):
    PARTICLE_MESH_PATH = "/RootNode/meshes/transfer_workflow_particle_definition/mesh"
    SECOND_PARTICLE_MESH_PATH = "/RootNode/meshes/transfer_workflow_particle_override/mesh"
    NON_PARTICLE_INSTANCE_MESH_PATH = "/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh"
    NON_PARTICLE_PROTOTYPE_MESH_PATH = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
    MATERIAL_PATH = "/RootNode/Looks/mat_BC868CE5A075ABB1"
    LIGHT_PATH = "/RootNode/lights/light_9907D0B07D040077"

    async def test_frame_prim_event_frames_active_viewport(self):
        prim = mock.Mock()
        prim.GetPath.return_value = Sdf.Path("/World/Prim")
        pane = _AssetReplacementsPane.__new__(_AssetReplacementsPane)

        with mock.patch.object(setup_ui, "_get_active_viewport") as viewport:
            pane._on_frame_prim(prim)

        viewport.return_value.frame_viewport_selection.assert_called_once_with(["/World/Prim"])

    async def test_frame_prim_event_without_active_viewport_does_not_get_prim_path(self):
        prim = mock.Mock()
        pane = _AssetReplacementsPane.__new__(_AssetReplacementsPane)

        with mock.patch.object(setup_ui, "_get_active_viewport", return_value=None) as viewport:
            pane._on_frame_prim(prim)

        viewport.assert_called_once_with()
        prim.GetPath.assert_not_called()

    # Before running each test
    async def setUp(self):
        await arrange_windows()
        await open_stage(_get_test_data("usd/project_example/combined.usda"))
        self.temp_dir = tempfile.TemporaryDirectory()
        self._test_windows = []
        self._test_widgets = []

    async def tearDown(self):
        try:
            for wid in reversed(self._test_widgets):
                wid.destroy()
            for window in reversed(self._test_windows):
                window.destroy()
        finally:
            self._test_widgets.clear()
            self._test_windows.clear()
            self.__destroy_transfer_windows()
            if omni.usd.get_context().get_stage():
                await omni.usd.get_context().close_stage_async()
            self.temp_dir.cleanup()

    async def __setup_widget(self, title: str):
        window = ui.Window(title, height=800, width=500)
        with window.frame:
            wid = _AssetReplacementsPane("")
            wid.show(True)
        self._test_windows.append(window)
        self._test_widgets.append(wid)

        await ui_test.human_delay(human_delay_speed=2)  # test re-runs will fail if speed < 2

        return window, wid

    async def __destroy(self, window, wid):
        try:
            wid.destroy()
        finally:
            window.destroy()
            if window in self._test_windows:
                self._test_windows.remove(window)
            if wid in self._test_widgets:
                self._test_widgets.remove(wid)

    @staticmethod
    def __destroy_transfer_windows() -> None:
        for title in _TRANSFER_WINDOW_TITLES:
            transfer_window = ui.Workspace.get_window(title)
            if transfer_window:
                transfer_window.destroy()

    async def __wait_until(self, condition, failure_message: str, max_updates: int = 600):
        """Wait one frame at a time until a condition is true, then return its result.

        CI runners draw frames up to 4 times slower than a workstation, so fixed frame waits are either too short on
        slow runners or waste time on fast ones. This wait stops at the first frame where the condition is true.

        Args:
            condition: Callable that returns a truthy value when the UI is ready.
            failure_message: Message of the test failure when the condition stays false.
            max_updates: Maximum number of frames to wait.

        Returns:
            The first truthy result of the condition.
        """
        for _ in range(max_updates):
            result = condition()
            if result:
                return result
            await ui_test.human_delay(1)
        self.fail(failure_message)
        raise AssertionError("unreachable")

    async def __set_selection(self, prim_paths: list[str], human_delay_speed: int = 10):
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(prim_paths, False)
        await ui_test.human_delay(human_delay_speed=human_delay_speed)

    async def __assert_no_horizontal_side_scroll(self, window: ui.Window, selection_name: str):
        scrolling_frames = ui_test.find_all(f"{window.title}//Frame/**/ScrollingFrame[*]")
        frame_details = []
        for frame_ref in scrolling_frames:
            frame = frame_ref.widget
            if not frame.visible:
                continue
            frame.scroll_x = 0
            await ui_test.emulate_mouse_move(frame_ref.center)
            await ui_test.input.emulate_mouse_scroll(Vec2(-1200, 0))
            await ui_test.human_delay(human_delay_speed=2)
            if frame.scroll_x > 1:
                frame_details.append(
                    f"{frame.name or '<unnamed>'}: scroll_x={frame.scroll_x}, "
                    f"scroll_x_max={frame.scroll_x_max}, width={frame.computed_width}"
                )

        self.assertListEqual(
            frame_details,
            [],
            f"{selection_name} properties pane allowed empty horizontal side scrolling: " + "; ".join(frame_details),
        )

    async def test_properties_pane_disables_horizontal_scrollbar(self):
        _window, _wid = await self.__setup_widget("test_properties_pane_disables_horizontal_scrollbar")

        self.assertEqual(
            _wid._root_scrolling_frame.horizontal_scrollbar_policy,
            ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF,
        )

        await self.__destroy(_window, _wid)

    async def test_properties_pane_prevents_empty_horizontal_side_scroll(self):
        _window, _wid = await self.__setup_widget("test_properties_pane_prevents_empty_horizontal_side_scroll")

        _window.width = 340
        for selection_name, prim_path in [
            ("mesh", self.NON_PARTICLE_INSTANCE_MESH_PATH),
            ("material", self.MATERIAL_PATH),
            ("particle", self.PARTICLE_MESH_PATH),
            ("light", self.LIGHT_PATH),
        ]:
            with self.subTest(selection_name=selection_name):
                await self.__set_selection([prim_path])
                await self.__assert_no_horizontal_side_scroll(_window, selection_name)

        await self.__destroy(_window, _wid)

    async def test_light_transform_empty_space_does_not_select_position_row(self):
        _window, _wid = await self.__setup_widget("test_light_transform_empty_space_does_not_select_position_row")

        await self.__set_selection([self.LIGHT_PATH])
        await ui_test.human_delay(human_delay_speed=10)

        position_labels = [
            label
            for label in ui_test.find_all(f"{_window.title}//Frame/**/Label[*].name=='PropertiesWidgetLabel'")
            if label.widget.text == "Position  X"
        ]
        self.assertTrue(position_labels, "Expected a Position X transform row")
        position_label = position_labels[0]
        position_y = position_label.center.y

        position_row_fields = [
            field
            for field in ui_test.find_all(f"{_window.title}//Frame/**/FloatBoundedDrag[*]")
            if field.widget.screen_position_y
            <= position_y
            <= field.widget.screen_position_y + field.widget.computed_height
        ]
        self.assertTrue(position_row_fields, "Expected transform drag fields on the Position X row")
        field_right = max(field.widget.screen_position_x + field.widget.computed_width for field in position_row_fields)
        panel_right = _window.frame.screen_position_x + _window.frame.computed_width
        click_x = min(field_right + 20, panel_right - 5)
        self.assertGreater(click_x, field_right)

        transform_tree = _wid._mesh_properties_widget._transformation_widget._property_widget.tree_view
        transform_tree.selection = []
        await ui_test.emulate_mouse_move_and_click(Vec2(click_x, position_y))
        await ui_test.human_delay(human_delay_speed=2)

        self.assertListEqual(
            list(transform_tree.selection),
            [],
            "Clicking empty space to the right of the transform fields selected the Position X row",
        )

        await self.__destroy(_window, _wid)

    @staticmethod
    def __visible(selector: str):
        return [
            widget
            for widget in ui_test.find_all(selector)
            if widget.widget.visible and widget.widget.computed_width > 0 and widget.widget.computed_height > 0
        ]

    def __label(self, window_title: str, *, text: str | None = None, tooltip: str | None = None):
        for label in self.__visible(f"{window_title}//Frame/**/Label[*]"):
            if text is not None and label.widget.text == text:
                return label
            if tooltip is not None and label.widget.tooltip == tooltip:
                return label
        return None

    async def __wait_for_stable_position(self, widget_ref):
        """Wait until a scroll request is applied and the widget stays at the same position for two frames.

        Args:
            widget_ref: Widget that a scroll request moves.
        """
        positions = []
        for _ in range(60):
            await ui_test.human_delay(1)
            positions.append(widget_ref.center)
            if len(positions) >= 3 and positions[-1] == positions[-2] == positions[-3]:
                return
        self.fail(f"Expected {widget_ref} to stop moving")

    async def __scroll_to_label(self, window_title: str, label_text: str, alignment: float = 0.1):
        scroll_frame = ui_test.find(f"{window_title}//Frame/**/ScrollingFrame[*].name=='WorkspaceBackground'")
        self.assertIsNotNone(scroll_frame)
        for _ in range(12):
            label = self.__label(window_title, text=label_text)
            if label:
                label.widget.scroll_here_y(alignment)
                await self.__wait_for_stable_position(label)
                frame_top = scroll_frame.widget.screen_position_y
                frame_bottom = frame_top + scroll_frame.widget.computed_height
                if not frame_top <= label.center.y <= frame_bottom:
                    target_y = frame_top + scroll_frame.widget.computed_height * alignment
                    scroll_frame.widget.scroll_y += label.center.y - target_y
                    await self.__wait_for_stable_position(label)
                return label
            scroll_frame.widget.scroll_y += 80
            await ui_test.human_delay(human_delay_speed=4)
        self.fail(f"Could not find label {label_text!r}")
        raise AssertionError("unreachable")

    async def __expand_group(self, window_title: str, group_label: str):
        label = await self.__scroll_to_label(window_title, group_label)
        branches = [
            branch
            for branch in self.__visible(f"{window_title}//Frame/**/Image[*].identifier=='property_branch'")
            if abs(branch.center.y - label.center.y) <= 8 and branch.center.x < label.center.x
        ]
        self.assertGreater(len(branches), 0)
        label_count = len(self.__visible(f"{window_title}//Frame/**/Label[*]"))
        await min(branches, key=lambda branch: label.center.x - branch.center.x).click()
        await self.__wait_until(
            lambda: len(self.__visible(f"{window_title}//Frame/**/Label[*]")) > label_count,
            f"Expected the {group_label!r} group to show its properties",
        )

    def __float_drags_for_attribute(self, window_title: str, attribute_path: str):
        fields = []
        for widget_type in ("FloatBoundedDrag", "FloatDrag"):
            for field in self.__visible(f"{window_title}//Frame/**/{widget_type}[*]"):
                if attribute_path in field.widget.identifier.split(","):
                    fields.append(field)
        self.assertGreater(len(fields), 0)
        return sorted(fields, key=lambda field: field.center.x)

    @staticmethod
    def __remove_property_specs(layer: Sdf.Layer, property_paths: tuple[str, ...]) -> None:
        with Sdf.ChangeBlock():
            for property_path in property_paths:
                path = Sdf.Path(property_path)
                prop_spec = layer.GetPropertyAtPath(path)
                if prop_spec is None:
                    continue
                prim_spec = layer.GetPrimAtPath(path.GetPrimPath())
                if prim_spec is not None:
                    prim_spec.RemoveProperty(prop_spec)

    async def __confirm_transfer(self, transfer_window_title: str, target_layer: Sdf.Layer):
        target_layer_frame = await self.__wait_until(
            lambda: ui_test.find(f"{transfer_window_title}//Frame/**/Frame[*].tooltip=='{target_layer.identifier}'"),
            f"Expected the {transfer_window_title!r} window to list {target_layer.identifier}",
        )
        # The window expands its layer tree one frame after it opens, which moves the rows
        await self.__wait_for_stable_position(target_layer_frame)
        await target_layer_frame.click()

        transfer_button = ui_test.find(
            f"{transfer_window_title}//Frame/**/Button[*].identifier=='property_transfer_confirm'"
        )
        self.assertIsNotNone(transfer_button)
        await self.__wait_until(
            lambda: transfer_button.widget.enabled,
            f"Expected the {transfer_window_title!r} transfer button to become enabled",
        )
        await transfer_button.click()
        await self.__wait_until(
            lambda: not ui.Workspace.get_window(transfer_window_title).visible,
            f"Expected the {transfer_window_title!r} window to close after the transfer",
        )
        self.__destroy_transfer_windows()

    async def __transfer_property(
        self,
        window_title: str,
        target_layer: Sdf.Layer,
        *,
        text=None,
        tooltip=None,
        menu_label="Transfer This Property Modification to Layer...",
    ):
        label = self.__label(window_title, text=text, tooltip=tooltip)
        if label is None and text is not None:
            label = await self.__scroll_to_label(window_title, text)
        self.assertIsNotNone(label)

        more_buttons = [
            image
            for image in self.__visible(f"{window_title}//Frame/**/Image[*].identifier=='override_more_menu_button'")
            if abs(image.center.y - label.center.y) <= 8 and image.center.x < label.center.x
        ]
        self.assertGreater(len(more_buttons), 0)
        await min(more_buttons, key=lambda image: label.center.x - image.center.x).click()
        # select_context_menu waits until the context menu is shown
        await ui_test.select_context_menu(menu_label)
        await self.__confirm_transfer("Transfer Modification to Layer", target_layer)

    async def __transfer_action(self, window_title: str, target_layer: Sdf.Layer, identifier: str, menu_label: str):
        actions = [
            image
            for image in self.__visible(f"{window_title}//Frame/**/Image[*].identifier=='{identifier}'")
            if image.widget.name == "More"
        ]
        self.assertGreater(len(actions), 0)
        action = actions[0]
        action.widget.scroll_here_y(0.5)
        await self.__wait_for_stable_position(action)
        await action.click()
        # select_context_menu waits until the context menu is shown
        await ui_test.select_context_menu(menu_label)
        await self.__confirm_transfer(
            "Transfer Definition to Layer" if "definition" in menu_label else "Transfer Modification to Layer",
            target_layer,
        )

    @classmethod
    def __property_widgets(cls, widget):
        if widget is None:
            return []

        if isinstance(widget, PropertyWidget):
            return [widget]

        property_widgets = []
        for property_group_widget in widget._iter_property_group_widgets():
            property_widgets.extend(cls.__property_widgets(property_group_widget))
        return property_widgets

    @classmethod
    def __property_item_groups(cls, widget):
        item_groups = []
        for property_widget in cls.__property_widgets(widget):
            item_groups.extend(
                (property_widget, item)
                for item in property_widget._model.get_all_items()
                if isinstance(item, ItemGroup) and property_widget._model.get_item_children(item)
            )
        return item_groups

    async def __wait_for_property_groups_expanded(self, widget, expanded):
        def groups_match():
            item_groups = self.__property_item_groups(widget)
            return item_groups and all(
                property_widget.tree_view.is_expanded(item) == expanded for property_widget, item in item_groups
            )

        await self.__wait_until(groups_match, f"Expected every property group of {widget} to have expanded={expanded}")

    async def __wait_for_property_item_groups(self, widget):
        return await self.__wait_until(
            lambda: self.__property_item_groups(widget), "Expected real property groups to be created"
        )

    async def __open_header_menu(self, window_title, header_text, identifier):
        await self.__scroll_to_label(window_title, header_text, alignment=0.5)
        actions = self.__visible(f"{window_title}//Frame/**/Image[*].identifier=='{identifier}'")
        self.assertGreater(len(actions), 0)
        self.assertEqual(actions[0].widget.name, "More")
        await actions[0].click()
        await ui_test.human_delay()
        return actions[0], await ui_test.menu.get_context_menu()

    async def __select_header_menu_item(self, window_title, header_text, identifier, menu_label):
        _, context_menu = await self.__open_header_menu(window_title, header_text, identifier)
        self.assertTrue(menu_label in context_menu.get("_"))
        await ui_test.menu.select_context_menu(menu_label, offset=ui_test.Vec2(10, 10))

    @asynccontextmanager
    async def __open_transfer_project(self, title):
        async with open_test_project(
            "usd/project_example/combined.usda", ext_name="lightspeed.trex.app.resources", context_name=""
        ) as project_url:
            project_dir = Path(project_url.path).parent
            source = Sdf.Layer.FindOrOpen(str(project_dir / "replacements.usda"))
            target = Sdf.Layer.FindOrOpen(str(project_dir / "transfer_workflow_target.usda"))
            window, widget = await self.__setup_widget(title)
            try:
                yield window, widget, source, target
            finally:
                try:
                    self.__destroy_transfer_windows()
                    await self.__destroy(window, widget)
                finally:
                    omni.kit.undo.clear_stack()
                    omni.kit.undo.clear_history()

    async def test_transfer_single_row_with_referenced_definition_moves_only_override(self):
        """Transfer only the stronger opinion of a material property composed through a reference."""
        async with self.__open_transfer_project("test_transfer_single_row") as (window, _, source, target):
            stage = omni.usd.get_context("").get_stage()
            shader_path = f"{self.MATERIAL_PATH}/Shader"
            definition_path = "/TransferWorkflowShaderDefinition"
            attribute = stage.GetAttributeAtPath(f"{shader_path}.inputs:metallic_texture")
            override_path = attribute.GetPath()
            original_asset = source.GetAttributeAtPath(override_path).default
            # Compose an eligible definition at a separate authored path beneath the local override.
            with Usd.EditContext(stage, source):
                definition = stage.DefinePrim(definition_path, "Shader")
                definition.CreateAttribute(attribute.GetName(), attribute.GetTypeName()).Set(Sdf.AssetPath())
                shader = stage.GetPrimAtPath(shader_path)
                self.assertTrue(shader.GetReferences().AddInternalReference(definition.GetPath()))
            definition_property_path = Sdf.Path(definition_path).AppendProperty(attribute.GetName())
            self.assertCountEqual(
                [override_path, definition_property_path],
                [spec.path for spec in attribute.GetPropertyStack() if spec.layer == source],
            )

            # Transfer the single row through its modification menu and preserve the referenced source definition.
            await self.__set_selection([self.MATERIAL_PATH])
            await self.__expand_group(window.title, "Specular")
            await self.__transfer_property(window.title, target, text="Metallic Map")
            self.assertEqual(source.GetPropertyAtPath(definition_property_path).default, Sdf.AssetPath())
            self.assertIsNone(target.GetPropertyAtPath(definition_property_path))
            self.assertIsNone(source.GetPropertyAtPath(override_path))
            moved_asset = target.GetAttributeAtPath(override_path).default
            self.assertEqual(
                target.ComputeAbsolutePath(moved_asset.path), source.ComputeAbsolutePath(original_asset.path)
            )

    async def test_transfer_single_row_with_two_materials_moves_both_opinions(self):
        """Transfer the eligible opinion for each material represented by a common row."""
        async with self.__open_transfer_project("test_transfer_two_materials") as (window, _, source, target):
            stage = omni.usd.get_context("").get_stage()
            input_name = "inputs:metallic_texture"
            override_path = Sdf.Path(f"{self.MATERIAL_PATH}/Shader").AppendProperty(input_name)
            texture_path = source.ComputeAbsolutePath(source.GetAttributeAtPath(override_path).default.path)
            asset = Sdf.AssetPath(texture_path)
            # Use the same absolute asset on the capture override and the replacement definition.
            with Usd.EditContext(stage, source):
                stage.GetAttributeAtPath(override_path).Set(asset)
                shader = stage.GetPrimAtPath(_TRANSFER_MATERIAL_SHADER_PATH)
                definition = shader.CreateAttribute(input_name, Sdf.ValueTypeNames.Asset)
                definition.Set(asset)
                definition.SetDisplayName("Metallic Map")
                definition.SetDisplayGroup("Specular")
                definition.SetHidden(False)
            definition_path = definition.GetPath()
            self.assertEqual(source.GetPrimAtPath(override_path.GetPrimPath()).specifier, Sdf.SpecifierOver)
            self.assertEqual(source.GetPrimAtPath(definition_path.GetPrimPath()).specifier, Sdf.SpecifierDef)

            # Transfer the common Metallic Map row for both selected materials.
            await self.__set_selection([self.MATERIAL_PATH, _TRANSFER_MATERIAL_MESH_PATH])
            await self.__expand_group(window.title, "Specular")
            await self.__transfer_property(window.title, target, text="Metallic Map")

            # Both independent edits must move, even though just one was authored on an over.
            for path in (override_path, definition_path):
                self.assertIsNone(source.GetPropertyAtPath(path))
                moved_asset = target.GetAttributeAtPath(path).default
                self.assertEqual(target.ComputeAbsolutePath(moved_asset.path), texture_path)

    def __add_transfer_material_rows(self, source: Sdf.Layer):
        stage = omni.usd.get_context("").get_stage()
        shader = stage.GetPrimAtPath(_TRANSFER_MATERIAL_SHADER_PATH)
        # Give the shader three overrides and a visible row with only a root-layer value.
        with Usd.EditContext(stage, stage.GetRootLayer()):
            unmodified_attribute = shader.CreateAttribute("inputs:transferWorkflowUnmodified", Sdf.ValueTypeNames.Float)
            unmodified_attribute.Set(0.5)
        with Usd.EditContext(stage, source):
            for suffix, value in (("Second", 0.25), ("Third", 0.75)):
                attribute = shader.CreateAttribute(f"inputs:transferWorkflow{suffix}", Sdf.ValueTypeNames.Float)
                attribute.Set(value)
                attribute.SetMetadata("displayName", f"Transfer Workflow {suffix}")
                attribute.SetMetadata("displayGroup", "Specular")
                attribute.SetMetadata("hidden", False)
            unmodified_attribute.SetDisplayName("Transfer Workflow Unmodified")
            unmodified_attribute.SetDisplayGroup("Specular")
            unmodified_attribute.SetHidden(False)
        unmodified_path = unmodified_attribute.GetPath()
        unmodified_spec_before = source.GetPropertyAtPath(unmodified_path)
        self.assertIsNotNone(unmodified_spec_before)
        self.assertFalse(unmodified_spec_before.HasDefaultValue())
        material_paths = tuple(
            f"{_TRANSFER_MATERIAL_SHADER_PATH}.inputs:transferWorkflow{suffix}"
            for suffix in ("Roughness", "Second", "Third")
        )
        return material_paths, unmodified_path

    async def __assert_transfer_undo_redo(self, source, target, before_source, before_target):
        moved_source, moved_target = source.ExportToString(), target.ExportToString()
        omni.kit.undo.undo()
        await ui_test.human_delay()
        self.assertEqual(source.ExportToString(), before_source)
        self.assertEqual(target.ExportToString(), before_target)
        omni.kit.undo.redo()
        await ui_test.human_delay()
        self.assertEqual(source.ExportToString(), moved_source)
        self.assertEqual(target.ExportToString(), moved_target)
        omni.kit.undo.undo()
        await ui_test.human_delay()

    async def test_transfer_section_with_collapsed_groups_moves_all_modifications(self):
        """Transfer each section's overrides and verify cancel, undo, and redo."""
        for selection, header, identifier in (
            (
                "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01",
                "OBJECT PROPERTIES",
                "object_properties_group_menu",
            ),
            (
                _TRANSFER_MATERIAL_MESH_PATH,
                "MATERIAL PROPERTIES",
                "material_properties_group_menu",
            ),
        ):
            with self.subTest(header=header):
                async with self.__open_transfer_project("test_transfer_property_section") as (
                    window,
                    _,
                    source,
                    target,
                ):
                    material_paths, unmodified_path = self.__add_transfer_material_rows(source)
                    object_paths = tuple(
                        f"/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.{name}"
                        for name in ("xformOp:translate", "xformOp:rotateXYZ", "xformOp:scale", "xformOpOrder")
                    )
                    paths = object_paths if header == "OBJECT PROPERTIES" else material_paths
                    definition = Sdf.Layer.FindOrOpen(
                        str(Path(source.realPath).parent / "sources/transfer_workflow_cube.usda")
                    )
                    definition_before = definition.ExportToString()
                    unmodified_spec_before = source.GetPropertyAtPath(unmodified_path)
                    # Collapsed property groups must participate; cancelling the dialog must change nothing.
                    await self.__set_selection([selection])
                    await self.__select_header_menu_item(window.title, header, identifier, "Collapse All")
                    before_source, before_target = source.ExportToString(), target.ExportToString()
                    values = {path: source.GetPropertyAtPath(path).default for path in paths}
                    await self.__select_header_menu_item(
                        window.title, header, identifier, _TRANSFER_ALL_MODIFICATIONS_LABEL
                    )
                    cancel = ui_test.find(
                        "Transfer Modification to Layer//Frame/**/Button[*].identifier=='property_transfer_cancel'"
                    )
                    self.assertIsNotNone(cancel)
                    await cancel.click()
                    await self.__wait_until(
                        lambda: not ui.Workspace.get_window("Transfer Modification to Layer").visible,
                        "Expected Cancel to close the transfer dialog",
                    )
                    self.assertEqual(source.ExportToString(), before_source)
                    self.assertEqual(target.ExportToString(), before_target)

                    # Confirming the header action moves every owned override and preserves its authored value.
                    await self.__select_header_menu_item(
                        window.title, header, identifier, _TRANSFER_ALL_MODIFICATIONS_LABEL
                    )
                    await self.__confirm_transfer("Transfer Modification to Layer", target)
                    for path, value in values.items():
                        self.assertIsNone(source.GetPropertyAtPath(path))
                        self.assertEqual(target.GetPropertyAtPath(path).default, value)
                    self.assertEqual(definition.ExportToString(), definition_before)
                    self.assertEqual(source.GetPrimAtPath(_TRANSFER_MATERIAL_SHADER_PATH).typeName, "Shader")
                    self.assertEqual(source.GetPropertyAtPath(unmodified_path), unmodified_spec_before)
                    self.assertIsNone(target.GetPropertyAtPath(unmodified_path))
                    unrelated_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight.inputs:intensity"
                    self.assertEqual(source.GetAttributeAtPath(unrelated_path).default, 1200)
                    self.assertEqual(target.GetAttributeAtPath(unrelated_path).default, 2400)

                    # Undo restores both complete layers; redo restores the exact transferred state as one action.
                    await self.__assert_transfer_undo_redo(source, target, before_source, before_target)

                    if header == "OBJECT PROPERTIES":
                        # A reference-file selection must not offer the previous object's property transfers.
                        reference_row = await self.__scroll_to_label(
                            window.title, "transfer_workflow_cube.usda", alignment=0.5
                        )
                        await reference_row.click()
                        await ui_test.human_delay()
                        await self.__wait_until(
                            lambda: self.__visible(f"{window.title}//Frame/**/Frame[*].identifier=='frame_mesh_ref'"),
                            "Expected the selected reference to display file properties",
                        )
                        action, context_menu = await self.__open_header_menu(window.title, header, identifier)
                        self.assertNotIn(_TRANSFER_ALL_MODIFICATIONS_LABEL, context_menu.get("_", ()))
                        await ui_test.emulate_mouse_move_and_click(action.position - ui_test.Vec2(10, 0))
                        await ui_test.human_delay()
                        self.assertEqual(source.ExportToString(), before_source)
                        self.assertEqual(target.ExportToString(), before_target)

    async def test_transfer_with_selected_rows_respects_clicked_row_membership(self):
        """Use individually clicked rows or the selected batch according to the clicked row."""
        for clicked_name, menu_label, moved_range in (
            ("Third", "Transfer This Property Modification to Layer...", slice(2, None)),
            ("Roughness", "Transfer Selected Property Modifications to Layer...", slice(0, 2)),
        ):
            with self.subTest(clicked_row=clicked_name):
                async with self.__open_transfer_project("test_transfer_selected_rows") as (
                    window,
                    widget,
                    source,
                    target,
                ):
                    material_paths, unmodified_path = self.__add_transfer_material_rows(source)
                    unmodified_spec_before = source.GetPropertyAtPath(unmodified_path)
                    stage = omni.usd.get_context("").get_stage()
                    moved_paths = material_paths[moved_range]
                    # Expand the material groups and select two overrides and one metadata-only row.
                    await self.__set_selection([_TRANSFER_MATERIAL_MESH_PATH])
                    await self.__select_header_menu_item(
                        window.title, "MATERIAL PROPERTIES", "material_properties_group_menu", "Expand All"
                    )
                    first = await self.__scroll_to_label(window.title, "Transfer Workflow Roughness", alignment=0.5)
                    await first.click()
                    await ui_test.human_delay()
                    async with ui_test.KeyDownScope(KeyboardInput.LEFT_CONTROL):
                        second = await self.__scroll_to_label(window.title, "Transfer Workflow Second", alignment=0.5)
                        await second.click()
                        await ui_test.human_delay()
                        unmodified = await self.__scroll_to_label(
                            window.title, "Transfer Workflow Unmodified", alignment=0.5
                        )
                        await unmodified.click()
                    await ui_test.human_delay()
                    self.assertIn(
                        Sdf.Path(unmodified_path),
                        {
                            prop.GetPath()
                            for property_widget in self.__property_widgets(widget._material_properties_widget)
                            for row in property_widget.tree_view.selection
                            for prop in row.get_owned_properties()
                        },
                    )
                    before_source, before_target = source.ExportToString(), target.ExportToString()
                    values = {path: source.GetPropertyAtPath(path).default for path in material_paths}
                    # The unselected row moves alone. A selected row moves the highlighted overrides together.
                    await self.__transfer_property(
                        window.title, target, text=f"Transfer Workflow {clicked_name}", menu_label=menu_label
                    )
                    for path, value in values.items():
                        if path in moved_paths:
                            self.assertIsNone(source.GetPropertyAtPath(path))
                            self.assertEqual(target.GetPropertyAtPath(path).default, value)
                        else:
                            self.assertEqual(source.GetPropertyAtPath(path).default, value)
                            self.assertIsNone(target.GetPropertyAtPath(path))
                    self.assertEqual(source.GetPropertyAtPath(unmodified_path), unmodified_spec_before)
                    self.assertIsNone(target.GetPropertyAtPath(unmodified_path))
                    self.assertEqual(stage.GetAttributeAtPath(unmodified_path).Get(), 0.5)

                    # Both the unselected single row and selected batch must occupy exactly one undo entry.
                    await self.__assert_transfer_undo_redo(source, target, before_source, before_target)

    async def test_transfer_material_section_with_selection_changes_resolves_current_or_pinned_target(self):
        """Resolve material transfer targets through empty, collapsed, and pinned selection changes."""
        async with self.__open_transfer_project("test_transfer_material_section_targets") as (
            window,
            _,
            source,
            target,
        ):
            material_paths, _ = self.__add_transfer_material_rows(source)
            values = {path: source.GetPropertyAtPath(path).default for path in material_paths}
            # Clearing an expanded material section keeps the action visible but disables it.
            header = "MATERIAL PROPERTIES"
            identifier = "material_properties_group_menu"
            await self.__set_selection([_TRANSFER_MATERIAL_MESH_PATH])
            before_source, before_target = source.ExportToString(), target.ExportToString()
            await self.__set_selection([])
            action, _ = await self.__open_header_menu(window.title, header, identifier)
            transfer_item = next(
                child
                for child in ui.Inspector.get_children(ui.Menu.get_current())
                if isinstance(child, ui.MenuItem) and child.identifier == "material_properties_transfer_all"
            )
            self.assertTrue(transfer_item.visible)
            self.assertFalse(transfer_item.enabled)
            await ui_test.emulate_mouse_move_and_click(action.position - ui_test.Vec2(10, 0))
            await ui_test.human_delay()
            self.assertEqual(source.ExportToString(), before_source)
            self.assertEqual(target.ExportToString(), before_target)

            # Collapsing the section and selecting a different material must use that material's overrides.
            await self.__set_selection([_TRANSFER_MATERIAL_MESH_PATH])
            material_header = await self.__scroll_to_label(window.title, header, alignment=0.5)
            await material_header.click()
            await ui_test.human_delay()
            await self.__set_selection([self.MATERIAL_PATH])
            other_shader_path = f"{self.MATERIAL_PATH}/Shader"
            other_values = {spec.path: spec.default for spec in source.GetPrimAtPath(other_shader_path).attributes}
            await self.__select_header_menu_item(window.title, header, identifier, _TRANSFER_ALL_MODIFICATIONS_LABEL)
            await self.__confirm_transfer("Transfer Modification to Layer", target)
            other_material_path = f"{other_shader_path}.inputs:metallic_texture"
            self.assertIsNone(source.GetPropertyAtPath(other_material_path))
            self.assertIsNotNone(target.GetPropertyAtPath(other_material_path))
            for path in material_paths:
                self.assertEqual(source.GetPropertyAtPath(path).default, values[path])
                self.assertIsNone(target.GetPropertyAtPath(path))
            omni.kit.undo.undo()
            await ui_test.human_delay()
            self.assertEqual(
                {spec.path: spec.default for spec in source.GetPrimAtPath(other_shader_path).attributes},
                other_values,
            )
            for path in material_paths:
                self.assertEqual(source.GetPropertyAtPath(path).default, values[path])
            self.assertEqual(target.ExportToString(), before_target)

            # Pin the material, collapse the section, and clear the selection. Transfer still uses the pinned target.
            await self.__set_selection([_TRANSFER_MATERIAL_MESH_PATH])
            material_header = await self.__scroll_to_label(window.title, header, alignment=0.5)
            await material_header.click()
            await ui_test.human_delay()
            await self.__wait_until(
                lambda: self.__visible(f"{window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'"),
                "Expected the material to display before pinning it",
            )
            material_header = await self.__scroll_to_label(window.title, header, alignment=0.5)
            pin_icons = self.__visible(f"{window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
            await min(pin_icons, key=lambda icon: abs(icon.center.y - material_header.center.y)).click()
            await ui_test.human_delay()
            material_header = await self.__scroll_to_label(window.title, header, alignment=0.5)
            await material_header.click()
            await ui_test.human_delay()
            await self.__set_selection([])
            await self.__select_header_menu_item(window.title, header, identifier, _TRANSFER_ALL_MODIFICATIONS_LABEL)
            await self.__confirm_transfer("Transfer Modification to Layer", target)
            for path in material_paths:
                self.assertIsNone(source.GetPropertyAtPath(path))
                self.assertEqual(target.GetPropertyAtPath(path).default, values[path])
            self.assertIsNotNone(source.GetPropertyAtPath(other_material_path))
            self.assertIsNone(target.GetPropertyAtPath(other_material_path))

    async def test_transfer_full_property_pane_workflow_uses_project_fixture_cases(self):
        object_selection_path = "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01"
        object_property_paths = (
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:translate",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:rotateXYZ",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:scale",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOpOrder",
        )
        material_selection_path = "/RootNode/meshes/transfer_workflow_material_mesh/mesh"
        material_property_path = "/RootNode/Looks/transfer_workflow_material/Shader.inputs:transferWorkflowRoughness"
        reference_parent_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001"
        reference_prim_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override"
        light_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight"
        light_intensity_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight.inputs:intensity"
        particle_definition_path = "/RootNode/meshes/transfer_workflow_particle_definition/mesh"
        particle_definition_gravity_path = (
            "/RootNode/meshes/transfer_workflow_particle_definition/mesh.primvars:particle:gravityForce"
        )
        particle_definition_override_path = (
            "/RootNode/meshes/transfer_workflow_particle_definition/mesh.primvars:particle:maxNumParticles"
        )
        particle_override_path = "/RootNode/meshes/transfer_workflow_particle_override/mesh"
        particle_property_path = (
            "/RootNode/meshes/transfer_workflow_particle_override/mesh.primvars:particle:maxNumParticles"
        )
        logic_mesh_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh"
        logic_graph_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh/TransferWorkflowLogicGraph"
        logic_node_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh/TransferWorkflowLogicGraph/MeshProximity"
        logic_property_path = (
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh/TransferWorkflowLogicGraph/MeshProximity.inputs:target"
        )

        source_layer = Sdf.Layer.FindOrOpen(_get_test_data("usd/project_example/replacements.usda"))
        self.assertIsNotNone(source_layer)
        target_layer = Sdf.Layer.FindOrOpen(_get_test_data("usd/project_example/transfer_workflow_target.usda"))
        self.assertIsNotNone(target_layer)
        particle_definition_override_layer = Sdf.Layer.FindOrOpen(
            _get_test_data("usd/project_example/transfer_workflow_particle_overrides.usda")
        )
        particle_override_layer = Sdf.Layer.FindOrOpen(
            _get_test_data("usd/project_example/transfer_workflow_second_particle_overrides.usda")
        )
        self.assertIsNotNone(particle_definition_override_layer)
        self.assertIsNotNone(particle_override_layer)

        stage = omni.usd.get_context().get_stage()
        target_light_intensity = target_layer.GetAttributeAtPath(light_intensity_path).default
        self.assertIsNotNone(target_light_intensity)
        particle_info = _get_particle_lookup_table()[particle_property_path.rsplit(".", 1)[-1]]
        particle_composed_value = stage.GetAttributeAtPath(particle_property_path).Get()
        _window, _wid = await self.__setup_widget("test_transfer_full_property_pane_workflow")

        try:
            # Transfer the transform rows from the object panel; these must move as one group.
            source_layer_before = source_layer.ExportToString()
            target_layer_before = target_layer.ExportToString()
            await self.__set_selection([object_selection_path])
            await self.__transfer_property(_window.title, target_layer, tooltip="xformOp:translate")
            for property_path in object_property_paths:
                self.assertIsNone(source_layer.GetPropertyAtPath(property_path))
                self.assertIsNotNone(target_layer.GetPropertyAtPath(property_path))

            # Undo/redo of one real UI property transfer covers the modal command flow.
            omni.kit.undo.undo()
            await ui_test.human_delay(human_delay_speed=4)
            self.assertEqual(source_layer.ExportToString(), source_layer_before)
            self.assertEqual(target_layer.ExportToString(), target_layer_before)

            omni.kit.undo.redo()
            await ui_test.human_delay(human_delay_speed=4)
            for property_path in object_property_paths:
                self.assertIsNone(source_layer.GetPropertyAtPath(property_path))
                self.assertIsNotNone(target_layer.GetPropertyAtPath(property_path))

            # Transfer a material property from the native material-property row menu.
            await self.__set_selection([material_selection_path])
            await self.__expand_group(_window.title, "Specular")
            await self.__transfer_property(_window.title, target_layer, text="Transfer Workflow Roughness")
            self.assertIsNone(source_layer.GetPropertyAtPath(material_property_path))
            self.assertIsNotNone(target_layer.GetPropertyAtPath(material_property_path))

            # Transfer a non-captured reference override from the reference action button.
            await self.__set_selection([reference_parent_path])
            await self.__transfer_action(
                _window.title, target_layer, "reference_transfer_overrides", "Transfer modification to..."
            )
            source_reference_spec = source_layer.GetPrimAtPath(reference_prim_path)
            target_reference_spec = target_layer.GetPrimAtPath(reference_prim_path)
            self.assertTrue(source_reference_spec is None or not source_reference_spec.hasReferences)
            self.assertIsNotNone(target_reference_spec)
            self.assertTrue(target_reference_spec.hasReferences)

            # Transfer a stage-light definition while preserving the existing target-layer intensity override.
            await self.__set_selection(["/RootNode/instances/inst_FEE1DEADF00D0001_0/TransferWorkflowLight"])
            self.assertEqual(target_layer.GetAttributeAtPath(light_intensity_path).default, target_light_intensity)
            await self.__transfer_action(
                _window.title, target_layer, "stage_light_transfer_overrides", "Transfer definition to..."
            )

            self.assertIsNone(source_layer.GetPrimAtPath(light_path))
            self.assertIsNotNone(target_layer.GetPrimAtPath(light_path))
            self.assertEqual(target_layer.GetAttributeAtPath(light_intensity_path).default, target_light_intensity)

            # Transfer a particle system definition without touching overrides authored on other layers.
            particle_definition_override_before = particle_definition_override_layer.ExportToString()
            await self.__set_selection([particle_definition_path])
            await self.__scroll_to_label(_window.title, "PARTICLE PROPERTIES")
            await self.__transfer_action(
                _window.title, target_layer, "particle_properties_transfer_overrides", "Transfer definition to..."
            )

            self.assertIsNone(source_layer.GetPrimAtPath(particle_definition_path))
            self.assertEqual(particle_definition_override_layer.ExportToString(), particle_definition_override_before)
            self.assertAlmostEqual(
                target_layer.GetAttributeAtPath(particle_definition_gravity_path).default,
                9.8,
                places=5,
            )
            target_particle_definition_override = target_layer.GetAttributeAtPath(particle_definition_override_path)
            if target_particle_definition_override:
                self.assertNotEqual(target_particle_definition_override.default, 64)

            # Transfer a particle property override while preserving the particle system definition.
            await self.__set_selection([particle_override_path])
            await self.__scroll_to_label(_window.title, "PARTICLE PROPERTIES")
            await self.__expand_group(_window.title, particle_info["group"])
            await self.__transfer_property(_window.title, target_layer, text=particle_info["name"])

            particle_definition_spec = source_layer.GetPrimAtPath(particle_override_path)
            self.assertIsNotNone(particle_definition_spec)
            self.assertTrue(particle_definition_spec.HasInfo(Usd.Tokens.apiSchemas))
            self.assertIsNone(source_layer.GetPropertyAtPath(particle_property_path))
            self.assertIsNone(particle_override_layer.GetPropertyAtPath(particle_property_path))
            self.assertEqual(target_layer.GetAttributeAtPath(particle_property_path).default, particle_composed_value)

            # Transfer a logic-node property through the row menu.
            await self.__set_selection([logic_node_path])
            await self.__scroll_to_label(_window.title, "LOGIC PROPERTIES")
            await self.__transfer_property(_window.title, target_layer, text="Target")
            self.assertIsNone(source_layer.GetPropertyAtPath(logic_property_path))
            self.assertIsNotNone(target_layer.GetPropertyAtPath(logic_property_path))

            # Transfer the logic graph definition and verify the previously moved property remains on the target.
            await self.__set_selection([logic_mesh_path])
            await self.__scroll_to_label(_window.title, "TransferWorkflowLogicGraph", alignment=0.5)
            await self.__transfer_action(
                _window.title, target_layer, "logic_graph_transfer_overrides", "Transfer definition to..."
            )
            self.assertIsNone(source_layer.GetPrimAtPath(logic_graph_path))
            self.assertIsNotNone(target_layer.GetPrimAtPath(logic_graph_path))
            self.assertIsNotNone(target_layer.GetPropertyAtPath(logic_property_path))
        finally:
            await self.__destroy(_window, _wid)

    async def test_xform_double_click_does_not_author_override_until_value_changes(self):
        object_selection_path = "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01"
        object_property_paths = (
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:translate",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:rotateXYZ",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:scale",
            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOpOrder",
        )
        layer_manager = _LayerManagerCore(context_name="")
        replacement_layer = layer_manager.get_layer_of_type(_LayerType.replacement)
        self.assertIsNotNone(replacement_layer)
        replacement_layer_before = replacement_layer.ExportToString()
        stage = omni.usd.get_context().get_stage()
        translate_attr = stage.GetAttributeAtPath(object_property_paths[0])
        self.assertIsNotNone(translate_attr)
        _window, _wid = await self.__setup_widget(
            "test_xform_double_click_does_not_author_override_until_value_changes"
        )

        try:
            layer_manager.set_edit_target_layer_of_type(_LayerType.replacement, do_undo=False)
            self.__remove_property_specs(replacement_layer, object_property_paths)
            await self.__set_selection([object_selection_path])

            x_field, *_ = self.__float_drags_for_attribute(_window.title, object_property_paths[0])
            await x_field.double_click(human_delay_speed=2)
            await ui_test.emulate_keyboard_press(KeyboardInput.TAB)
            await ui_test.human_delay(human_delay_speed=8)

            self.assertEqual(
                [],
                [path for path in object_property_paths if replacement_layer.GetPropertyAtPath(path) is not None],
            )

            x_field, *_ = self.__float_drags_for_attribute(_window.title, object_property_paths[0])
            await x_field.double_click(human_delay_speed=2)
            await ui_test.emulate_char_press("2.0")
            await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
            await ui_test.human_delay(human_delay_speed=8)

            translate_value = translate_attr.Get()
            self.assertAlmostEqual(translate_value[0], 2.0)
            self.assertEqual(
                set(object_property_paths),
                {path for path in object_property_paths if replacement_layer.GetPropertyAtPath(path) is not None},
            )
        finally:
            replacement_layer.ImportFromString(replacement_layer_before)
            omni.kit.undo.clear_stack()
            omni.kit.undo.clear_history()
            await self.__destroy(_window, _wid)

    async def test_grouped_transform_link_copies_x_and_updates_all_axes(self):
        object_selection_path = "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01"
        translate_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01.xformOp:translate"
        stage = omni.usd.get_context().get_stage()
        translate_attr = stage.GetAttributeAtPath(translate_path)
        self.assertTrue(translate_attr)
        original_value = translate_attr.Get()
        layer_manager = _LayerManagerCore(context_name="")
        replacement_layer = layer_manager.get_layer_of_type(_LayerType.replacement)
        self.assertIsNotNone(replacement_layer)
        replacement_layer_before = replacement_layer.ExportToString()
        _window, _wid = await self.__setup_widget("test_grouped_transform_link_copies_x_and_updates_all_axes")
        # This pane-only fixture omits Stagecraft's normal undo subscriber; keep the user-facing Ctrl+Z route intact.
        undo_hotkey_sub = _get_global_hotkey_manager().subscribe_hotkey_event(
            _TrexHotkeyEvent.CTRL_Z, omni.kit.undo.undo, context=_Contexts.STAGE_CRAFT
        )

        try:
            layer_manager.set_edit_target_layer_of_type(_LayerType.replacement, do_undo=False)
            omni.kit.undo.clear_stack()
            omni.kit.undo.clear_history()
            await self.__set_selection([object_selection_path])

            position_label = self.__label(_window.title, text="Position  X")
            self.assertIsNotNone(position_label)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual(len(group_links), 2)
            self.assertEqual([link.widget.name for link in group_links], ["LinkOff", "LinkOff"])

            await group_links[0].click()
            await ui_test.human_delay(human_delay_speed=4)

            position_label = self.__label(_window.title, text="Position  X")
            self.assertIsNotNone(position_label)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            fields = self.__float_drags_for_attribute(_window.title, translate_path)
            self.assertEqual([link.widget.name for link in group_links], ["Link", "Link"])
            self.assertEqual(position_label.widget.style_type_name_override, "PropertiesWidgetLabelSelected")
            self.assertTrue(all("Selected" not in field.widget.style_type_name_override for field in fields))
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            visible_inline_editors = [editor for editor in inline_editors if editor.widget.visible]
            self.assertEqual(len(visible_inline_editors), 1)

            linked_value = type(original_value)(original_value[0])
            self.assertEqual(translate_attr.Get(), linked_value)

            await ui_test.emulate_char_press("6.25")
            await ui_test.human_delay()
            await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
            await ui_test.human_delay(human_delay_speed=8)

            self.assertSequenceEqual(tuple(translate_attr.Get()), (6.25, 6.25, 6.25))
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            self.assertFalse(any(editor.widget.visible for editor in inline_editors))
            await position_label.click()
            await ui_test.human_delay()
            with mock.patch.object(_get_context_manager(), "get_current_context", return_value=_Contexts.STAGE_CRAFT):
                await ui_test.emulate_keyboard_press(KeyboardInput.Z, KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.human_delay(human_delay_speed=8)
            self.assertEqual(translate_attr.Get(), linked_value)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["Link", "Link"])

            # Dragging any visible axis while linked changes all three axes through the real UI path.
            fields = self.__float_drags_for_attribute(_window.title, translate_path)
            target = fields[1].center
            target.x += 200
            await ui_test.emulate_mouse_drag_and_drop(fields[1].center, target)
            await ui_test.human_delay(human_delay_speed=8)
            dragged_value = translate_attr.Get()
            self.assertNotEqual(dragged_value[0], linked_value[0])
            self.assertSequenceEqual(tuple(dragged_value), (dragged_value[0],) * 3)

            await group_links[1].click()
            await ui_test.human_delay(human_delay_speed=4)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["LinkOff", "LinkOff"])
            self.assertEqual(translate_attr.Get(), dragged_value)
        finally:
            del undo_hotkey_sub
            replacement_layer.ImportFromString(replacement_layer_before)
            omni.kit.undo.clear_stack()
            omni.kit.undo.clear_history()
            await self.__destroy(_window, _wid)

    async def test_grouped_transform_multi_selection_discards_dirty_text_on_unlink_and_escape(self):
        instance_root = "/RootNode/instances/inst_BAC90CAA733B0859_1/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root"
        prototype_root = "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root"
        selection_paths = (
            f"{instance_root}/Cube",
            f"{instance_root}/Cube_01",
        )
        translate_paths = (
            f"{prototype_root}/Cube.xformOp:translate",
            f"{prototype_root}/Cube_01.xformOp:translate",
        )
        stage = omni.usd.get_context().get_stage()
        translate_attrs = tuple(stage.GetAttributeAtPath(path) for path in translate_paths)
        self.assertTrue(all(translate_attrs))
        layer_manager = _LayerManagerCore(context_name="")
        replacement_layer = layer_manager.get_layer_of_type(_LayerType.replacement)
        self.assertIsNotNone(replacement_layer)
        replacement_layer_before = replacement_layer.ExportToString()
        _window, _wid = await self.__setup_widget(
            "test_grouped_transform_multi_selection_discards_dirty_text_on_unlink_and_escape"
        )

        try:
            layer_manager.set_edit_target_layer_of_type(_LayerType.replacement, do_undo=False)
            omni.kit.undo.clear_stack()
            omni.kit.undo.clear_history()
            await self.__set_selection(list(selection_paths))

            # Linking through the visible Position control intentionally copies each selected object's X to Y and Z.
            position_label = self.__label(_window.title, text="Position  X")
            self.assertIsNotNone(
                position_label,
                [label.widget.text for label in self.__visible(f"{_window.title}//Frame/**/Label[*]")],
            )
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["LinkOff", "LinkOff"])
            await group_links[0].click()
            await ui_test.human_delay(human_delay_speed=8)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["Link", "Link"])
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            self.assertEqual(len([editor for editor in inline_editors if editor.widget.visible]), 1)
            linked_values = tuple(attribute.Get() for attribute in translate_attrs)
            self.assertSequenceEqual(tuple(linked_values[0]), (-100.0, -100.0, -100.0))
            self.assertSequenceEqual(tuple(linked_values[1]), (100.0, 100.0, 100.0))
            linked_layer = replacement_layer.ExportToString()

            # Unlinking while text is dirty cancels the pending edit before focus loss can commit it.
            await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.human_delay()
            await ui_test.emulate_keyboard_press(KeyboardInput.BACKSPACE)
            await ui_test.human_delay()
            await ui_test.emulate_char_press("999.0")
            await ui_test.human_delay()
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            await group_links[1].click()
            await ui_test.human_delay(human_delay_speed=8)
            self.assertEqual(tuple(attribute.Get() for attribute in translate_attrs), linked_values)
            self.assertEqual(replacement_layer.ExportToString(), linked_layer)
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            self.assertFalse(any(editor.widget.visible for editor in inline_editors))

            # Escape also cancels dirty linked text, hides the editor, and leaves the persistent link enabled.
            # First make the unlinked row non-uniform so re-linking performs the normal X-to-all synchronization.
            fields = self.__float_drags_for_attribute(_window.title, translate_paths[0])
            drag_target = fields[1].center
            drag_target.x += 50
            await ui_test.emulate_mouse_drag_and_drop(fields[1].center, drag_target)
            await ui_test.human_delay(human_delay_speed=8)
            self.assertTrue(any(value[1] != value[0] for value in (attribute.Get() for attribute in translate_attrs)))
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            await group_links[0].click()
            await ui_test.human_delay(human_delay_speed=8)
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["Link", "Link"])
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            self.assertEqual(len([editor for editor in inline_editors if editor.widget.visible]), 1)
            escape_values = tuple(attribute.Get() for attribute in translate_attrs)
            escape_layer = replacement_layer.ExportToString()
            await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.human_delay()
            await ui_test.emulate_keyboard_press(KeyboardInput.BACKSPACE)
            await ui_test.human_delay()
            await ui_test.emulate_char_press("888.0")
            await ui_test.human_delay()
            await ui_test.emulate_keyboard_press(KeyboardInput.ESCAPE)
            await ui_test.human_delay(human_delay_speed=8)
            self.assertEqual(tuple(attribute.Get() for attribute in translate_attrs), escape_values)
            self.assertEqual(replacement_layer.ExportToString(), escape_layer)
            inline_editors = ui_test.find_all(
                f"{_window.title}//Frame/**/FloatField[*].identifier=='linked_drag_field_inline_editor'"
            )
            self.assertFalse(any(editor.widget.visible for editor in inline_editors))
            group_links = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='linked_drag_field_link_Position  XYZ'"
            )
            self.assertEqual([link.widget.name for link in group_links], ["Link", "Link"])
        finally:
            replacement_layer.ImportFromString(replacement_layer_before)
            omni.kit.undo.clear_stack()
            omni.kit.undo.clear_history()
            await self.__destroy(_window, _wid)

    async def test_layer_project_transfer_uses_shared_transfer_window(self):
        source_layer = Sdf.Layer.FindOrOpen(
            _get_test_data("usd/project_example/transfer_workflow_second_particle_overrides.usda")
        )
        target_layer = Sdf.Layer.FindOrOpen(_get_test_data("usd/project_example/transfer_workflow_target.usda"))
        source_property_path = (
            "/RootNode/meshes/transfer_workflow_particle_override/mesh.primvars:particle:maxNumParticles"
        )
        self.assertIsNotNone(source_layer)
        self.assertIsNotNone(target_layer)
        self.assertIsNotNone(source_layer.GetPropertyAtPath(source_property_path))

        source_layer_before = source_layer.ExportToString()
        target_layer_before = target_layer.ExportToString()
        _window, _wid = await self.__setup_widget("test_layer_project_transfer_uses_shared_transfer_window")

        try:
            source_item = None
            for _ in range(8):
                source_item = _wid._layer_tree_widget._model.find_item(
                    source_layer.identifier,
                    lambda item, identifier: item.data.get("layer") and item.data["layer"].identifier == identifier,
                )
                if source_item:
                    break
                await ui_test.human_delay(human_delay_speed=4)
            self.assertIsNotNone(source_item)

            # Open the project-layer transfer path from the layer panel. It must use the shared transfer modal.
            _wid._layer_tree_widget._on_transfer_layer_changes(source_item, _LayerTransferTarget.PROJECT_LAYER)
            await ui_test.human_delay(human_delay_speed=8)

            self.assertIsNotNone(ui.Workspace.get_window("Transfer Layer Changes to Layer"))
            self.assertIsNone(ui.Workspace.get_window("Transfer Layer Changes"))

            # Choose an existing project layer target and transfer all authored changes from the source layer.
            await self.__confirm_transfer("Transfer Layer Changes to Layer", target_layer)
            self.assertIsNone(source_layer.GetPropertyAtPath(source_property_path))
            self.assertIsNotNone(target_layer.GetPropertyAtPath(source_property_path))

            # Undo restores the whole layer transfer as one user action.
            omni.kit.undo.undo()
            await ui_test.human_delay(human_delay_speed=4)
            self.assertEqual(source_layer.ExportToString(), source_layer_before)
            self.assertEqual(target_layer.ExportToString(), target_layer_before)
        finally:
            self.__destroy_transfer_windows()
            source_layer.ImportFromString(source_layer_before)
            target_layer.ImportFromString(target_layer_before)
            await self.__destroy(_window, _wid)

    async def test_widget_destroy_closes_open_transfer_modal(self):
        object_selection_path = "/RootNode/instances/inst_FEE1DEADF00D0001_0/reference_override/Cube_01"
        _window, _wid = await self.__setup_widget("test_widget_destroy_closes_open_transfer_modal")
        destroyed = False

        try:
            # Open a transfer modal from the property row menu.
            await self.__set_selection([object_selection_path])
            label = self.__label(_window.title, tooltip="xformOp:translate")
            self.assertIsNotNone(label)
            more_buttons = [
                image
                for image in self.__visible(
                    f"{_window.title}//Frame/**/Image[*].identifier=='override_more_menu_button'"
                )
                if abs(image.center.y - label.center.y) <= 8 and image.center.x < label.center.x
            ]
            self.assertGreater(len(more_buttons), 0)
            await min(more_buttons, key=lambda image: label.center.x - image.center.x).click()
            await ui_test.human_delay(human_delay_speed=4)
            await ui_test.select_context_menu("Transfer This Property Modification to Layer...", human_delay_speed=8)
            await ui_test.human_delay(human_delay_speed=8)

            self.assertIsNotNone(ui.Workspace.get_window("Transfer Modification to Layer"))

            # Destroying the parent property widget must close any owned transfer modal.
            await self.__destroy(_window, _wid)
            destroyed = True
            await ui_test.human_delay(human_delay_speed=8)

            self.assertIsNone(ui.Workspace.get_window("Transfer Modification to Layer"))
        finally:
            self.__destroy_transfer_windows()
            if not destroyed:
                await self.__destroy(_window, _wid)

    async def test_property_rows_keep_override_menu_disabled_without_authored_specs(self):
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        _window, _wid = await self.__setup_widget("test_property_rows_keep_override_menu_disabled")

        try:
            # Select an unmodified mesh and collect the visible row more-menu buttons.
            await self.__set_selection([mesh_path])
            more_images = self.__visible(f"{_window.title}//Frame/**/Image[*].identifier=='override_more_menu_button'")

            # The button remains visible for consistency, but it is disabled when no spec can transfer.
            self.assertGreater(len(more_images), 0)
            self.assertEqual(more_images[0].widget.name, "MoreDisabled")
        finally:
            self.__destroy_transfer_windows()
            await self.__destroy(_window, _wid)

    async def test_property_section_header_menus_show_expand_and_collapse_all_actions(self):
        _window, _wid = await self.__setup_widget("test_property_section_header_menus")

        async def assert_header_menu(header_text: str, identifier: str):
            await self.__scroll_to_label(_window.title, header_text, alignment=0.5)
            actions = self.__visible(f"{_window.title}//Frame/**/Image[*].identifier=='{identifier}'")
            self.assertGreater(len(actions), 0)
            self.assertEqual(actions[0].widget.name, "More")

            await actions[0].click()
            await ui_test.human_delay(human_delay_speed=8)

            context_menu = await ui_test.menu.get_context_menu()
            self.assertTrue("Expand All" in context_menu.get("_"))
            self.assertTrue("Collapse All" in context_menu.get("_"))
            await ui_test.emulate_mouse_move_and_click(actions[0].position - ui_test.Vec2(10, 0))
            await ui_test.human_delay(human_delay_speed=4)

        try:
            await assert_header_menu("OBJECT PROPERTIES", "object_properties_group_menu")
            await assert_header_menu("MATERIAL PROPERTIES", "material_properties_group_menu")
            await assert_header_menu("PARTICLE PROPERTIES", "particle_properties_transfer_overrides")
            await assert_header_menu("LOGIC PROPERTIES", "logic_properties_group_menu")
        finally:
            await self.__destroy(_window, _wid)

    async def test_property_section_header_menus_expand_and_collapse_real_property_sections(self):
        object_selection_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        material_selection_path = "/RootNode/meshes/transfer_workflow_material_mesh/mesh"
        logic_node_path = "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh/TransferWorkflowLogicGraph/MeshProximity"

        _window, _wid = await self.__setup_widget("test_property_section_header_group_expansion")

        async def assert_header_menu_updates_property_groups(
            selection_paths,
            header_text,
            identifier,
            property_group_widget,
        ):
            await self.__set_selection(selection_paths)
            await self.__wait_for_property_item_groups(property_group_widget)

            await self.__select_header_menu_item(
                _window.title,
                header_text,
                identifier,
                "Expand All",
            )
            await self.__wait_for_property_groups_expanded(property_group_widget, True)

            await self.__select_header_menu_item(
                _window.title,
                header_text,
                identifier,
                "Collapse All",
            )
            await self.__wait_for_property_groups_expanded(property_group_widget, False)

            await self.__select_header_menu_item(
                _window.title,
                header_text,
                identifier,
                "Expand All",
            )
            await self.__wait_for_property_groups_expanded(property_group_widget, True)

        try:
            await self.__set_selection([object_selection_path])
            self.assertEqual(self.__property_item_groups(_wid._mesh_properties_widget), [])
            await self.__select_header_menu_item(
                _window.title,
                "OBJECT PROPERTIES",
                "object_properties_group_menu",
                "Expand All",
            )
            await self.__select_header_menu_item(
                _window.title,
                "OBJECT PROPERTIES",
                "object_properties_group_menu",
                "Collapse All",
            )
            frame_mesh_prim = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_prim'")
            self.assertIsNotNone(frame_mesh_prim)
            self.assertTrue(frame_mesh_prim.widget.visible)

            await assert_header_menu_updates_property_groups(
                [material_selection_path],
                "MATERIAL PROPERTIES",
                "material_properties_group_menu",
                _wid._material_properties_widget,
            )
            await assert_header_menu_updates_property_groups(
                [self.PARTICLE_MESH_PATH],
                "PARTICLE PROPERTIES",
                "particle_properties_transfer_overrides",
                _wid._particle_properties_widget,
            )
            await assert_header_menu_updates_property_groups(
                [logic_node_path],
                "LOGIC PROPERTIES",
                "logic_properties_group_menu",
                _wid._logic_properties_widget,
            )
        finally:
            await self.__destroy(_window, _wid)

    @staticmethod
    def __get_particle_widgets(_window):
        particle_frame = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_particle_widget'")
        create_frame = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_particle_create'")
        create_button = ui_test.find(f"{_window.title}//Frame/**/Button[*].identifier=='{_CREATE_MESH_EMITTER_BUTTON}'")
        return particle_frame, create_frame, create_button

    async def test_collapse_frames_here(self):
        # setup
        _window, _wid = await self.__setup_widget("test_collapse_frames_here")  # Keep in memory during test
        collapsable_frames = ui_test.find_all(
            f"{_window.title}//Frame/**/CollapsableFrame[*].identifier=='PropertyCollapsableFrame'"
        )
        self.assertEqual(len(collapsable_frames), NUM_COLLAPSABLE_FRAMES)
        await self.__destroy(_window, _wid)

    async def test_collapse_refresh_object_property_when_collapsed(self):
        # setup
        _window, _wid = await self.__setup_widget("test_collapse_refresh_object_property_when_collapsed")

        collapsable_frame_arrows = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='PropertyCollapsableFrameArrow'"
        )
        frame_mesh_ref = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_ref'")
        frame_mesh_prim = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_prim'")

        self.assertEqual(len(collapsable_frame_arrows), NUM_COLLAPSABLE_FRAMES)
        self.assertIsNotNone(frame_mesh_ref)
        self.assertIsNotNone(frame_mesh_prim)

        # by default, no frame are visible
        self.assertFalse(frame_mesh_prim.widget.visible)
        self.assertFalse(frame_mesh_ref.widget.visible)

        # we close the object property frame
        await collapsable_frame_arrows[4].click()

        # we select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=3)

        # we re-open the object property frame
        await collapsable_frame_arrows[4].click()

        # no we should see the mesh property
        self.assertTrue(frame_mesh_prim.widget.visible)
        self.assertFalse(frame_mesh_ref.widget.visible)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreaterEqual(len(item_prims), 2)

        # we close the object property frame
        await collapsable_frame_arrows[4].click()

        # we select the mesh ref
        await item_prims[0].click()

        # we re-open the object property frame
        await collapsable_frame_arrows[4].click()

        # no we should see the ref property
        self.assertFalse(frame_mesh_prim.widget.visible)
        self.assertTrue(frame_mesh_ref.widget.visible)
        await self.__destroy(_window, _wid)

    async def test_collapse_refresh_material_property_when_collapsed(self):
        # setup
        _window, _wid = await self.__setup_widget("test_collapse_refresh_material_property_when_collapsed")

        collapsable_frame_arrows = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='PropertyCollapsableFrameArrow'"
        )
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")

        self.assertEqual(len(collapsable_frame_arrows), NUM_COLLAPSABLE_FRAMES)
        self.assertIsNotNone(frame_material)

        # by default, no frame are visible
        self.assertFalse(frame_material.widget.visible)

        # we close the material property frame
        await collapsable_frame_arrows[4].click()

        # we select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=20)

        # we re-open the material property frame
        collapsable_frame_arrows = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='PropertyCollapsableFrameArrow'"
        )
        await collapsable_frame_arrows[4].click()

        # no we should see the material property
        self.assertTrue(frame_material.widget.visible)

        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertGreaterEqual(len(item_prims), 2)

        # we close the material property frame
        await collapsable_frame_arrows[4].click()

        # we select the mesh ref
        await item_prims[0].click()

        # we re-open the material property frame
        # because the size of the frame change, we need to re-grab the widgets
        collapsable_frame_arrows = ui_test.find_all(
            f"{_window.title}//Frame/**/Image[*].identifier=='PropertyCollapsableFrameArrow'"
        )
        await collapsable_frame_arrows[4].click()

        # we still not see the material property
        self.assertFalse(frame_material.widget.visible)
        await self.__destroy(_window, _wid)

    async def test_object_properties_cleared_when_none_selected(self):
        # setup
        _window, _wid = await self.__setup_widget("test_object_properties_cleared_when_none_selected")

        # ensure the proper frames exist
        frame_mesh_ref = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_ref'")

        # ensure the none frames exist and the relevant one is visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        self.assertEqual(len(none_frames), 3)
        self.assertTrue(none_frames[0].widget.visible)

        # select a mesh prim
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_prims[0].click()

        # ensure the none frame is no longer visible
        self.assertFalse(none_frames[0].widget.visible)

        # ensure the mesh ref frame is visible
        self.assertTrue(frame_mesh_ref.widget.visible)

        # we un-select
        await item_prims[1].click()
        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the none frame is now visible and ref frame is not
        self.assertTrue(none_frames[0].widget.visible)
        self.assertFalse(frame_mesh_ref.widget.visible)

        await self.__destroy(_window, _wid)

    async def test_material_properties_cleared_when_none_selected(self):
        # setup
        _window, _wid = await self.__setup_widget("test_material_properties_cleared_when_none_selected")

        # ensure the proper frames exist
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # ensure the none frames exist and the relevant one is visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        self.assertEqual(len(none_frames), 3)
        self.assertTrue(none_frames[1].widget.visible)

        # we select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the none frame is no longer visible
        self.assertFalse(none_frames[1].widget.visible)

        # the material properties should be visible
        self.assertTrue(frame_material.widget.visible)

        # we un-select
        usd_context.get_selection().clear_selected_prim_paths()
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the none frame is visible and material property frame is not
        self.assertTrue(none_frames[1].widget.visible)
        self.assertFalse(frame_material.widget.visible)

        await self.__destroy(_window, _wid)

    async def test_select_material_prim_populates_material_properties(self):
        # setup
        _window, _wid = await self.__setup_widget("test_select_material_prim_populates_material_properties")

        # ensure the proper frames exist
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # ensure the none frames exist and all are visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        self.assertEqual(len(none_frames), 3)
        self.assertTrue(none_frames[0].widget.visible)  # selection tree
        self.assertTrue(none_frames[1].widget.visible)  # object properties
        self.assertTrue(none_frames[2].widget.visible)  # material properties

        # ensure selection tree is empty still
        selection_tree = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        self.assertEqual(len(selection_tree.widget.selection), 0)

        # select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/Looks/mat_BC868CE5A075ABB1"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the respective none frames are visible/invisible and material widget is visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertTrue(none_frames[0].widget.visible)  # selection tree
        self.assertTrue(none_frames[1].widget.visible)  # object properties
        self.assertFalse(none_frames[2].widget.visible)  # material properties
        self.assertTrue(frame_material.widget.visible)  # material widget

        # ensure the selection tree is still not occupied since direct mat selection
        self.assertEqual(len(selection_tree.widget.selection), 0)

        await self.__destroy(_window, _wid)

    async def test_select_mesh_prim_populates_widgets(self):
        # setup
        _window, _wid = await self.__setup_widget("test_select_mesh_prim_populates_widgets")

        # ensure the proper frames exist
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # ensure the none frames exist and all are visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        self.assertEqual(len(none_frames), 3)
        self.assertTrue(none_frames[0].widget.visible)  # selection tree
        self.assertTrue(none_frames[1].widget.visible)  # object properties
        self.assertTrue(none_frames[2].widget.visible)  # material properties

        # ensure selection tree is empty still
        selection_tree = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        self.assertEqual(len(selection_tree.widget.selection), 0)

        # select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the respective none frames are not visible and material widget is visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertFalse(none_frames[0].widget.visible)  # selection tree
        self.assertFalse(none_frames[1].widget.visible)  # object properties
        self.assertFalse(none_frames[2].widget.visible)  # material properties
        self.assertTrue(frame_material.widget.visible)  # material widget

        # ensure the selection tree is occupied with the selection since mesh selection
        self.assertEqual(len(selection_tree.widget.selection), 1)

        await self.__destroy(_window, _wid)

    async def test_select_material_and_mesh_prims_populates_widgets(self):
        # setup
        _window, _wid = await self.__setup_widget("test_select_material_and_mesh_prims_populates_widgets")

        # ensure the proper frames exist
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # ensure the none frames exist and all are visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        self.assertEqual(len(none_frames), 3)
        self.assertTrue(none_frames[0].widget.visible)  # selection tree
        self.assertTrue(none_frames[1].widget.visible)  # object properties
        self.assertTrue(none_frames[2].widget.visible)  # material properties

        # ensure selection tree is empty still
        selection_tree = ui_test.find(f"{_window.title}//Frame/**/TreeView[*].identifier=='LiveSelectionTreeView'")
        self.assertEqual(len(selection_tree.widget.selection), 0)

        # select
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(
            ["/RootNode/Looks/mat_BC868CE5A075ABB1", "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False
        )
        await ui_test.human_delay(human_delay_speed=10)

        # ensure the respective none frames are not visible and material widget is visible
        none_frames = ui_test.find_all(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_none'")
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertFalse(none_frames[0].widget.visible)  # selection tree
        self.assertFalse(none_frames[1].widget.visible)  # object properties
        self.assertFalse(none_frames[2].widget.visible)  # material properties
        self.assertTrue(frame_material.widget.visible)  # material widget

        # ensure the selection tree is occupied with the selection since mesh selection
        self.assertEqual(len(selection_tree.widget.selection), 1)

        await self.__destroy(_window, _wid)

    async def test_select_replacement_mesh_with_subset_bindings_shows_subset_material_only_when_subset_selected(self):
        # Work on a temp copy of the project: replacing the reference authors into the project's replacement layer.
        temp_project_dir, stage_url = await copy_test_project_to_temp(
            "usd/project_example/combined.usda", "lightspeed.trex.app.resources"
        )
        self.addCleanup(temp_project_dir.cleanup)
        await open_stage(stage_url.path)
        _LayerManagerCore().set_edit_target_layer_of_type(_LayerType.replacement)
        subset_asset_path = Path(stage_url.path).parent / "ingested_assets/output/good/cube_subsets.usda"

        _window, _wid = await self.__setup_widget(
            "test_select_replacement_mesh_with_subset_bindings_shows_subset_material_only_when_subset_selected"
        )

        # The captured mesh binds the captured material, which every replacement under it inherits
        captured_material = self.MATERIAL_PATH
        await self.__set_selection(
            ["/RootNode/instances/inst_BAC90CAA733B0859_0/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"]
        )

        # Select the current reference in the selection tree to expose the reference file picker
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        self.assertTrue(item_prims, "Expected the selection tree to list the selected mesh reference")
        await item_prims[0].click()
        await ui_test.human_delay()

        replace_ref_open_folder = ui_test.find(
            f"{_window.title}//Frame/**/Image[*].identifier=='replace_ref_open_folder'"
        )
        self.assertIsNotNone(replace_ref_open_folder)
        self.addCleanup(destroy_file_picker)
        await replace_ref_open_folder.click()
        await ui_test.human_delay(1)

        # Pick the ingested replacement whose mesh only binds materials through its GeomSubsets
        window_name = "Select a reference file"
        select_button = ui_test.find(f"{window_name}//Frame/**/Button[*].text=='Select'")
        toolbar_field = ui_test.find(f"{window_name}//Frame/**/Rectangle[*].style_type_name_override=='ToolBar.Field'")
        self.assertIsNotNone(select_button)
        self.assertIsNotNone(toolbar_field)
        await ui_test.human_delay(10)

        # The directory StringField sits under a combobox, so focus the toolbar and tab into the path field
        field_position = toolbar_field.position
        await toolbar_field.click(pos=ui_test.Vec2(field_position.x + 1, field_position.y + 1))
        await ui_test.human_delay(1)
        await ui_test.emulate_keyboard_press(KeyboardInput.TAB)
        await ui_test.human_delay(1)
        await ui_test.emulate_char_press(str(subset_asset_path))
        await ui_test.human_delay(1)
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay(1)
        await select_button.click()
        await ui_test.human_delay(10)

        # Select the replacement mesh from the selection tree
        subset_mesh_item = self.__label(_window.title, text="SubsetCube")
        self.assertIsNotNone(subset_mesh_item, "Expected the selection tree to list the replacement mesh")
        await subset_mesh_item.click()
        await ui_test.human_delay(10)

        # The mesh materials live on its subsets, so the panel shows no material instead of the inherited captured one
        material_label = ui_test.find(f"{_window.title}//Frame/**/Label[*].identifier=='material_label'")
        self.assertIsNotNone(material_label)
        self.assertEqual(
            material_label.widget.text, "None", f"Expected no material instead of the inherited {captured_material}"
        )

        # Expand the mesh in the selection tree and select a subset to display the material it binds
        mesh_row_y = subset_mesh_item.center.y
        expand_icon = min(
            ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='Expand'"),
            key=lambda icon: abs(icon.center.y - mesh_row_y),
        )
        await expand_icon.click()
        await ui_test.human_delay(10)
        subset_item = self.__label(_window.title, text="SubsetA")
        self.assertIsNotNone(subset_item, "Expected the selection tree to list the mesh subset")
        await subset_item.click()
        await ui_test.human_delay(10)

        self.assertTrue(material_label.widget.text.endswith("/SubsetMaterialA"), material_label.widget.text)

        await self.__destroy(_window, _wid)

    async def test_select_mesh_with_material_emitter_displays_material_particle_properties(self):
        """Show the bound emitter's properties when selecting its mesh."""
        # Open the real Properties pane and give the fixture mesh a material emitter.
        window, widget = await self.__setup_widget("test_select_mesh_with_material_emitter")
        try:
            stage = omni.usd.get_context().get_stage()
            mesh_path = self.NON_PARTICLE_PROTOTYPE_MESH_PATH
            mesh = stage.GetPrimAtPath(mesh_path)
            material = UsdShade.Material(stage.GetPrimAtPath(self.MATERIAL_PATH))
            self.assertTrue(mesh)
            self.assertTrue(material)
            self.assertTrue(material.GetPrim().ApplyAPI(PARTICLE_SCHEMA_NAME))
            UsdShade.MaterialBindingAPI.Apply(mesh).Bind(material)

            # Select only the mesh, as a viewport click would, without selecting a material row.
            await self.__set_selection([mesh_path])

            # Properties must display the existing material emitter instead of offering creation.
            particle_frame, create_frame, _ = self.__get_particle_widgets(window)
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [material.GetPath()]
                ),
                "Expected the selected mesh's material emitter to finish refreshing",
            )
            self.assertTrue(particle_frame.widget.visible)
            self.assertFalse(create_frame.widget.visible)
            self.assertFalse(mesh.HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertEqual(widget._particle_properties_widget.property_model.prim_paths, [material.GetPath()])
        finally:
            await self.__destroy(window, widget)

    async def __setup_particle_workflow_widget(self, title: str):
        window, widget = await self.__setup_widget(title)
        window.position_y = 0
        window.height = min(window.height, ui.Workspace.get_main_window_height() - 40)
        await ui_test.human_delay()
        for header_text in ("LAYERS", "OBJECT PROPERTIES", "MATERIAL PROPERTIES"):
            header = await self.__scroll_to_label(window.title, header_text)
            await header.click()
            await ui_test.human_delay()
        return window, widget

    async def __scroll_particle_control_into_view(self, widget, control):
        control.widget.scroll_here_y(0.5)
        await self.__wait_for_stable_position(control)
        scroll_frame = widget._root_scrolling_frame
        frame_top = scroll_frame.screen_position_y
        frame_bottom = min(frame_top + scroll_frame.computed_height, ui.Workspace.get_main_window_height())
        scroll_frame.scroll_y += control.center.y - (frame_top + frame_bottom) / 2
        await self.__wait_for_stable_position(control)
        self.assertTrue(
            frame_top <= control.center.y <= frame_bottom,
            f"Expected particle control at {control.center.y} within visible pane {frame_top}..{frame_bottom}",
        )

    async def __edit_particle_gravity(self, window, widget, prim: Usd.Prim, value: float):
        display_info = _get_particle_lookup_table()[_PARTICLE_GRAVITY_ATTRIBUTE]
        await self.__expand_group(window.title, display_info["group"])
        await self.__scroll_to_label(window.title, display_info["name"], alignment=0.5)
        field, *_ = self.__float_drags_for_attribute(
            window.title, str(prim.GetPath().AppendProperty(_PARTICLE_GRAVITY_ATTRIBUTE))
        )
        await self.__scroll_particle_control_into_view(widget, field)
        await field.double_click(human_delay_speed=2)
        await ui_test.emulate_char_press(str(value))
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        await self.__wait_until(
            lambda: prim.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get() == value,
            f"Expected the particle property edit to reach {prim.GetPath()}",
        )

    async def test_select_instance_local_schema_creates_and_edits_prototype_emitter(self):
        """Keep a local instance schema from hiding the runtime-supported prototype creation action."""
        # Keep an unsupported local definition so creation and editing can prove they leave it unchanged.
        window, widget = await self.__setup_particle_workflow_widget("Instance Particle Emitter Properties")
        stage = omni.usd.get_context("").get_stage()
        edit_target = stage.GetEditTarget()
        session_layer = stage.GetSessionLayer()
        stage.SetEditTarget(session_layer)
        try:
            instance = stage.GetPrimAtPath(self.NON_PARTICLE_INSTANCE_MESH_PATH)
            prototype = stage.GetPrimAtPath(self.NON_PARTICLE_PROTOTYPE_MESH_PATH)
            self.assertTrue(instance.ApplyAPI(PARTICLE_SCHEMA_NAME))
            instance.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Set(3.0)
            instance_schemas = session_layer.GetPrimAtPath(instance.GetPath()).GetInfo("apiSchemas")
            self.assertFalse(prototype.HasAPI(PARTICLE_SCHEMA_NAME))

            # A viewport-style selection must offer prototype creation despite the instance-local schema.
            await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH])
            particle_frame, create_frame, mesh_button = self.__get_particle_widgets(window)
            await self.__wait_until(
                lambda: (
                    create_frame.widget.visible
                    and mesh_button.widget.enabled
                    and not widget._particle_properties_widget.property_model.prim_paths
                ),
                "Expected prototype creation to remain available for an instance-local schema",
            )
            self.assertFalse(particle_frame.widget.visible)

            # Create the supported mesh emitter and display its canonical prototype path.
            await self.__scroll_particle_control_into_view(widget, mesh_button)
            await mesh_button.click()
            await ui_test.human_delay()
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [prototype.GetPath()]
                ),
                "Expected the newly created prototype emitter to finish refreshing",
            )
            self.assertFalse(create_frame.widget.visible)
            self.assertTrue(prototype.HasAPI(PARTICLE_SCHEMA_NAME))

            # Edit the displayed prototype field while preserving the instance's own API and value opinions.
            await self.__edit_particle_gravity(window, widget, prototype, 12.5)
            self.assertEqual(instance.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get(), 3.0)
            self.assertEqual(session_layer.GetPrimAtPath(instance.GetPath()).GetInfo("apiSchemas"), instance_schemas)
        finally:
            stage.SetEditTarget(edit_target)
            await self.__destroy(window, widget)

    async def test_select_referenced_asset_material_creates_and_edits_canonical_emitter(self):
        """Author a referenced asset's emitter on its canonical material through mesh and material selection."""
        # Build a real asset whose internal material binding is remapped by each reference namespace.
        asset_path = Path(self.temp_dir.name) / "particle_material_asset.usda"
        asset_stage = Usd.Stage.CreateNew(str(asset_path))
        asset = UsdGeom.Xform.Define(asset_stage, "/Asset")
        asset_stage.SetDefaultPrim(asset.GetPrim())
        asset_mesh = UsdGeom.Mesh.Define(asset_stage, "/Asset/mesh")
        asset_mesh.CreatePointsAttr([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
        asset_mesh.CreateFaceVertexCountsAttr([3])
        asset_mesh.CreateFaceVertexIndicesAttr([0, 1, 2])
        asset_mesh.CreateExtentAttr([(0.0, 0.0, 0.0), (1.0, 1.0, 0.0)])
        asset_material = UsdShade.Material.Define(asset_stage, "/Asset/Looks/Material")
        UsdShade.MaterialBindingAPI.Apply(asset_mesh.GetPrim()).Bind(asset_material)
        asset_stage.GetRootLayer().Save()

        window, widget = await self.__setup_particle_workflow_widget("Referenced Asset Material Emitter")
        stage = omni.usd.get_context("").get_stage()
        edit_target = stage.GetEditTarget()
        session_layer = stage.GetSessionLayer()
        stage.SetEditTarget(session_layer)
        try:
            prototype = UsdGeom.Xform.Define(stage, "/RootNode/meshes/mesh_DDDDDDDDDDDDDDDD").GetPrim()
            prototype.GetReferences().AddReference(str(asset_path), "/Asset")
            instance = UsdGeom.Xform.Define(stage, "/RootNode/instances/inst_DDDDDDDDDDDDDDDD_0").GetPrim()
            instance.GetReferences().AddInternalReference(prototype.GetPath())
            mesh_path = instance.GetPath().AppendChild("mesh")
            instance_material_path = instance.GetPath().AppendPath("Looks/Material")
            canonical_material = stage.GetPrimAtPath(prototype.GetPath().AppendPath("Looks/Material"))
            bound_material, _ = UsdShade.MaterialBindingAPI(stage.GetPrimAtPath(mesh_path)).ComputeBoundMaterial()
            self.assertEqual(bound_material.GetPath(), instance_material_path)
            self.assertFalse(canonical_material.HasAPI(PARTICLE_SCHEMA_NAME))

            # Selecting the instance mesh must expose material creation for its canonical asset material.
            await self.__set_selection([str(mesh_path)])
            particle_frame, create_frame, mesh_button = self.__get_particle_widgets(window)
            material_button = ui_test.find(
                f"{window.title}//Frame/**/Button[*].identifier=='{_CREATE_MATERIAL_EMITTER_BUTTON}'"
            )
            self.assertIsNotNone(material_button)
            await self.__wait_until(
                lambda: (
                    create_frame.widget.visible
                    and mesh_button.widget.enabled
                    and material_button.widget.enabled
                    and not widget._particle_properties_widget.property_model.prim_paths
                ),
                "Expected both emitter creation actions for the referenced asset's bound material",
            )

            # Direct selection of that composed material must keep the same authoring target and disable mesh creation.
            await self.__set_selection([str(instance_material_path)])
            await self.__wait_until(
                lambda: (
                    create_frame.widget.visible
                    and not mesh_button.widget.enabled
                    and material_button.widget.enabled
                    and not widget._particle_properties_widget.property_model.prim_paths
                ),
                "Expected direct instance-material selection to offer canonical material creation only",
            )
            await self.__scroll_particle_control_into_view(widget, material_button)
            await material_button.click()
            await ui_test.human_delay()
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [canonical_material.GetPath()]
                ),
                "Expected the created emitter to display the canonical referenced-asset material",
            )
            self.assertTrue(canonical_material.HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertIsNone(session_layer.GetPrimAtPath(instance_material_path))

            # Re-enter through mesh selection and edit the source emitter without adding instance-local material opinions.
            await self.__set_selection([])
            await self.__set_selection([str(mesh_path)])
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [canonical_material.GetPath()]
                ),
                "Expected instance mesh selection to display the canonical material's existing emitter",
            )
            await self.__edit_particle_gravity(window, widget, canonical_material, 12.5)
            self.assertIsNone(session_layer.GetPrimAtPath(instance_material_path))
            self.assertFalse(asset_material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
        finally:
            stage.SetEditTarget(edit_target)
            await self.__destroy(window, widget)

    async def test_select_instance_material_override_creates_and_displays_effective_emitter(self):
        """Create on the instance's bound override instead of its prototype's emitting material."""
        # Override the material of a real fixture instance while the prototype material already emits.
        window, widget = await self.__setup_particle_workflow_widget("Instance Material Emitter Override")
        stage = omni.usd.get_context("").get_stage()
        edit_target = stage.GetEditTarget()
        stage.SetEditTarget(stage.GetSessionLayer())
        try:
            instance = stage.GetPrimAtPath(self.NON_PARTICLE_INSTANCE_MESH_PATH)
            prototype = stage.GetPrimAtPath(self.NON_PARTICLE_PROTOTYPE_MESH_PATH)
            original_material = UsdShade.Material(stage.GetPrimAtPath(self.MATERIAL_PATH))
            self.assertTrue(original_material.GetPrim().ApplyAPI(PARTICLE_SCHEMA_NAME))
            UsdShade.MaterialBindingAPI.Apply(prototype).Bind(original_material)
            override = UsdShade.Material.Define(stage, "/RootNode/Looks/mat_CCCCCCCCCCCCCCCC")
            UsdShade.MaterialBindingAPI.Apply(instance).Bind(override)

            # Selecting the instance must offer creation for its unconfigured effective binding.
            await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH])
            particle_frame, create_frame, mesh_button = self.__get_particle_widgets(window)
            material_button = ui_test.find(
                f"{window.title}//Frame/**/Button[*].identifier=='{_CREATE_MATERIAL_EMITTER_BUTTON}'"
            )
            self.assertIsNotNone(material_button)
            await self.__wait_until(
                lambda: (
                    create_frame.widget.visible
                    and mesh_button.widget.enabled
                    and material_button.widget.enabled
                    and not widget._particle_properties_widget.property_model.prim_paths
                ),
                "Expected both creation actions for the instance's unconfigured material override",
            )
            self.assertFalse(particle_frame.widget.visible)

            # The material action proves its target by creating and displaying the override emitter.
            await self.__scroll_particle_control_into_view(widget, material_button)
            await material_button.click()
            await ui_test.human_delay()
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [override.GetPath()]
                ),
                "Expected the created instance material override emitter to be displayed",
            )
            self.assertFalse(create_frame.widget.visible)
            self.assertTrue(override.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertFalse(prototype.HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertFalse(instance.HasAPI(PARTICLE_SCHEMA_NAME))

            # Re-enter through selection so an existing override emitter follows the pane handoff too.
            await self.__set_selection([])
            await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH])
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [override.GetPath()]
                ),
                "Expected selecting the instance to resolve its existing override emitter",
            )
        finally:
            stage.SetEditTarget(edit_target)
            await self.__destroy(window, widget)

    async def test_select_explicitly_unbound_instance_offers_mesh_creation_on_prototype(self):
        """Keep an explicitly unbound instance from reviving the prototype material emitter."""
        # Block the fixture instance's binding after giving its prototype an emitting material.
        window, widget = await self.__setup_particle_workflow_widget("Unbound Instance Emitter Creation")
        stage = omni.usd.get_context("").get_stage()
        edit_target = stage.GetEditTarget()
        stage.SetEditTarget(stage.GetSessionLayer())
        try:
            instance = stage.GetPrimAtPath(self.NON_PARTICLE_INSTANCE_MESH_PATH)
            prototype = stage.GetPrimAtPath(self.NON_PARTICLE_PROTOTYPE_MESH_PATH)
            material = UsdShade.Material(stage.GetPrimAtPath(self.MATERIAL_PATH))
            self.assertTrue(material.GetPrim().ApplyAPI(PARTICLE_SCHEMA_NAME))
            UsdShade.MaterialBindingAPI.Apply(prototype).Bind(material)
            UsdShade.MaterialBindingAPI.Apply(instance.GetParent()).UnbindDirectBinding()
            UsdShade.MaterialBindingAPI.Apply(instance).UnbindDirectBinding()
            self.assertFalse(
                UsdShade.MaterialBindingAPI(instance).ComputeBoundMaterial()[0],
                "Expected the fixture's instance binding to be explicitly blocked before selection",
            )

            # Selecting the explicitly unbound instance must offer only mesh creation.
            await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH])
            particle_frame, create_frame, mesh_button = self.__get_particle_widgets(window)
            material_button = ui_test.find(
                f"{window.title}//Frame/**/Button[*].identifier=='{_CREATE_MATERIAL_EMITTER_BUTTON}'"
            )
            self.assertIsNotNone(material_button)
            await self.__wait_until(
                lambda: (
                    create_frame.widget.visible
                    and mesh_button.widget.enabled
                    and not material_button.widget.enabled
                    and not widget._particle_properties_widget.property_model.prim_paths
                ),
                "Expected only mesh creation for the explicitly unbound instance",
            )
            self.assertFalse(particle_frame.widget.visible)

            # Mesh creation must author and display the canonical prototype while the instance stays unbound.
            await self.__scroll_particle_control_into_view(widget, mesh_button)
            await mesh_button.click()
            await ui_test.human_delay()
            await self.__wait_until(
                lambda: (
                    particle_frame.widget.visible
                    and widget._particle_properties_widget.property_model.prim_paths == [prototype.GetPath()]
                ),
                "Expected the created prototype mesh emitter to be displayed",
            )
            self.assertTrue(prototype.HasAPI(PARTICLE_SCHEMA_NAME))
            self.assertFalse(UsdShade.MaterialBindingAPI(instance).ComputeBoundMaterial()[0])
        finally:
            stage.SetEditTarget(edit_target)
            await self.__destroy(window, widget)

    async def test_particle_create_state_visible_for_valid_non_particle_target(self):
        # Arrange
        _window, _wid = await self.__setup_widget("test_particle_create_state_visible_for_valid_non_particle_target")
        particle_frame, create_frame, create_button = self.__get_particle_widgets(_window)

        self.assertIsNotNone(particle_frame)
        self.assertIsNotNone(create_frame)
        self.assertIsNotNone(create_button)

        # Act
        await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH])

        # Assert
        self.assertFalse(particle_frame.widget.visible)
        self.assertTrue(create_frame.widget.visible)
        self.assertTrue(create_button.widget.enabled)

        await self.__destroy(_window, _wid)

    async def test_material_refresh_preserves_selection_order_after_dedupe(self):
        # Arrange
        _window, _wid = await self.__setup_widget("test_material_refresh_preserves_selection_order_after_dedupe")
        expected_paths = [self.SECOND_PARTICLE_MESH_PATH, self.PARTICLE_MESH_PATH]
        await self.__set_selection(expected_paths)

        with (
            mock.patch.object(_wid._material_properties_widget, "refresh") as refresh_mock,
        ):
            # Act
            _wid._refresh_material_properties_widget()

        # Assert
        refresh_mock.assert_called_once()
        refreshed_prims = refresh_mock.call_args.args[0]
        self.assertEqual([str(prim.GetPath()) for prim in refreshed_prims], expected_paths)

        await self.__destroy(_window, _wid)

    async def test_particle_properties_win_over_create_state_for_mixed_selection(self):
        # Arrange
        _window, _wid = await self.__setup_widget("test_particle_properties_win_over_create_state_for_mixed_selection")
        particle_frame, create_frame, _create_button = self.__get_particle_widgets(_window)

        self.assertIsNotNone(particle_frame)
        self.assertIsNotNone(create_frame)

        # Act
        await self.__set_selection([self.NON_PARTICLE_INSTANCE_MESH_PATH, self.PARTICLE_MESH_PATH])

        # Assert
        self.assertTrue(particle_frame.widget.visible)
        self.assertFalse(create_frame.widget.visible)

        await self.__destroy(_window, _wid)

    async def test_particle_mixed_attribute_uses_last_selected_value(self):
        # Arrange
        _window, _wid = await self.__setup_widget("test_particle_mixed_attribute_uses_last_selected_value")

        # Act
        await self.__set_selection([self.PARTICLE_MESH_PATH, self.SECOND_PARTICLE_MESH_PATH])

        # Assert
        all_items = _wid._particle_properties_widget.property_model.get_all_items()
        gravity_item = next(
            (
                item
                for item in all_items
                if isinstance(item, (USDAttributeItem, USDAttrListItem))
                and item.attribute_paths
                and any(str(path).endswith("primvars:particle:gravityForce") for path in item.attribute_paths)
            ),
            None,
        )
        self.assertIsNotNone(gravity_item)
        self.assertTrue(gravity_item.value_models[0].is_mixed)
        self.assertAlmostEqual(gravity_item.value_models[0].get_value_as_float(), 1.0, places=5)

        await self.__destroy(_window, _wid)

    async def test_selection_changes_close_pinned_particle_editors_without_retargeting(self):
        """Selection dismisses a pinned Gradient without retargeting its field."""
        async with open_test_project(
            "usd/project_example/combined.usda", ext_name="lightspeed.trex.app.resources", context_name=""
        ) as project_url:
            context = omni.usd.get_context("")
            stage = context.get_stage()
            selection = context.get_selection()
            layer = Sdf.Layer.FindOrOpen(str(Path(project_url.path).parent / "replacements.usda"))
            self.assertIsNotNone(layer)
            window, widget = await self.__setup_widget("Pinned Particle Editor Selection")
            gradient_selector = (
                f"{window.title}//Frame/**/Frame[*].identifier=='{self.PARTICLE_MESH_PATH}.primvars:particle:minColor:values'"
                "//Rectangle[*].name=='ColorGradientBarOverlay'"
            )

            async def open_gradient():
                """Open the rendered pinned Gradient field."""
                await self.__scroll_to_label(window.title, "Min Color Values", alignment=0.5)
                overlay = ui_test.find(gradient_selector)
                self.assertIsNotNone(overlay)
                await overlay.click()
                await ui_test.human_delay(1)
                editor = next(
                    (
                        candidate
                        for candidate in ui.Workspace.get_windows()
                        if candidate.title.startswith(f"{_PARTICLE_GRADIENT_EDITOR_TITLE}{_EDITOR_IDENTITY}")
                        and candidate.visible
                    ),
                    None,
                )
                self.assertIsNotNone(editor)
                return editor

            try:
                stage.SetEditTarget(layer)
                prim = stage.GetPrimAtPath(self.PARTICLE_MESH_PATH)
                prim.GetAttribute("primvars:particle:minColor:times").Set([0.0, 1.0])
                values = prim.GetAttribute("primvars:particle:minColor:values")
                values.Set([Gf.Vec4f(0.0, 0.0, 0.0, 1.0), Gf.Vec4f(1.0, 1.0, 1.0, 1.0)])
                await self.__set_selection([self.PARTICLE_MESH_PATH])
                await self.__select_header_menu_item(
                    window.title, "PARTICLE PROPERTIES", "particle_properties_transfer_overrides", "Expand All"
                )
                await self.__scroll_to_label(window.title, "PARTICLE PROPERTIES", alignment=0.5)
                pin_icons = ui_test.find_all(f"{window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
                self.assertEqual(len(pin_icons), NUM_PIN_ICONS)
                await pin_icons[2].click()
                await ui_test.human_delay()

                gradient = await open_gradient()

                particle_frame = widget._particle_properties_collapsable_frame.root
                header_selector = f"{window.title}//Frame/**/Label[*].text=='PARTICLE PROPERTIES'"
                self.assertFalse(particle_frame.collapsed)
                await self.__scroll_to_label(window.title, "PARTICLE PROPERTIES", alignment=0.5)
                await ui_test.find(header_selector).click()
                await ui_test.human_delay()
                self.assertTrue(particle_frame.collapsed)
                self.assertFalse(gradient.visible)

                await ui_test.find(header_selector).click()
                await ui_test.human_delay()
                self.assertFalse(particle_frame.collapsed)

                gradient = await open_gradient()
                selection.set_selected_prim_paths([], False)
                await context.selection_changed_async()
                await ui_test.human_delay(1)
                self.assertFalse(gradient.visible)

                gradient = await open_gradient()
                await ui_test.find(f"{gradient.title}//Frame/**/Image[*].name=='MenuBurger'").click()
                await ui_test.human_delay()
                await ui_test.select_context_menu("Linear Red")
                await ui_test.human_delay()
                self.assertEqual(
                    [list(value) for value in values.Get()],
                    [[0.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0]],
                )
                self.assertEqual(selection.get_selected_prim_paths(), [])
            finally:
                try:
                    try:
                        selection.set_selected_prim_paths(
                            [] if selection.get_selected_prim_paths() else [self.PARTICLE_MESH_PATH], False
                        )
                        await context.selection_changed_async()
                        await ui_test.human_delay(1)
                    finally:
                        if widget._particle_properties_collapsable_frame.pinned:
                            await self.__scroll_to_label(window.title, "PARTICLE PROPERTIES", alignment=0.5)
                            pin_icons = ui_test.find_all(
                                f"{window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'"
                            )
                            await pin_icons[2].click()
                            await ui_test.human_delay()
                finally:
                    try:
                        await self.__destroy(window, widget)
                        await ui_test.human_delay(1)
                    finally:
                        omni.kit.undo.clear_stack()
                        omni.kit.undo.clear_history()
                        await ui_test.human_delay()

    async def test_object_pinning(self):
        # setup
        _window, _wid = await self.__setup_widget("test_object_pinning")

        # ensure the mesh reference and prim frames exist
        frame_mesh_ref = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_ref'")
        frame_mesh_prim = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_mesh_prim'")
        self.assertIsNotNone(frame_mesh_ref)
        self.assertIsNotNone(frame_mesh_prim)

        # select a mesh
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)

        # select the mesh reference and ensure only the reference properties are visible
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_prims[0].click()
        self.assertTrue(frame_mesh_ref.widget.visible)
        self.assertFalse(frame_mesh_prim.widget.visible)

        # click the pin icons to pin
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        self.assertEqual(len(pin_icon_images), NUM_PIN_ICONS)
        await pin_icon_images[0].click()
        await ui_test.human_delay()

        # ensure the pin label is accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "meshes/mesh_0AB745B8BEE1F16B")

        # change the selection to the mesh prim
        await item_prims[1].click()

        # ensure the property visibility hasn't changed
        self.assertTrue(frame_mesh_ref.widget.visible)
        self.assertFalse(frame_mesh_prim.widget.visible)

        # ensure the pin label is still accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "meshes/mesh_0AB745B8BEE1F16B")

        # click the pin icons to un-pin
        await pin_icon_images[0].click()
        await ui_test.human_delay()

        # ensure that only the mesh prim widget is now visible
        self.assertFalse(frame_mesh_ref.widget.visible)
        self.assertTrue(frame_mesh_prim.widget.visible)

        # ensure the pin label is now empty
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertListEqual(pin_labels, [])

        await self.__destroy(_window, _wid)

    async def test_material_pinning_from_mesh_selection(self):
        # setup
        _window, _wid = await self.__setup_widget("test_material_pinning_from_mesh_selection")

        # ensure the material frame exists
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # select a mesh and ensure the material properties are visible
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)
        self.assertTrue(frame_material.widget.visible)

        # click the pin icons to pin
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        self.assertEqual(len(pin_icon_images), NUM_PIN_ICONS)
        await pin_icon_images[1].click()
        await ui_test.human_delay()

        # ensure the pin label is accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "Looks/mat_BC868CE5A075ABB1")

        # change selection to the mesh reference
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_prims[0].click()
        await ui_test.human_delay()

        # material properties should still be visible since pinned
        self.assertTrue(frame_material.widget.visible)

        # ensure the pin label is accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "Looks/mat_BC868CE5A075ABB1")

        # click the pin icons to un-pin
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        await pin_icon_images[1].click()
        await ui_test.human_delay()

        # material properties should no longer be visible since un-pinned
        self.assertFalse(frame_material.widget.visible)

        # ensure the pin label is now empty
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertListEqual(pin_labels, [])

        await self.__destroy(_window, _wid)

    async def test_material_pinning_from_material_selection(self):
        # setup
        _window, _wid = await self.__setup_widget("test_material_pinning_from_material_selection")

        # ensure the material frame exists
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # select a mesh and ensure the material properties are visible
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/Looks/mat_BC868CE5A075ABB1"], False)
        await ui_test.human_delay(human_delay_speed=10)
        self.assertTrue(frame_material.widget.visible)

        # click the pin icons to pin
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        self.assertEqual(len(pin_icon_images), NUM_PIN_ICONS)
        await pin_icon_images[1].click()
        await ui_test.human_delay()

        # ensure the pin label is accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "Looks/mat_BC868CE5A075ABB1")

        # change selection to the mesh reference in USD context and selection tree
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)
        item_prims = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='item_prim'")
        await item_prims[0].click()
        await ui_test.human_delay()

        # material properties should still be visible since pinned
        self.assertTrue(frame_material.widget.visible)

        # ensure the pin label is still accurate
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertEqual(pin_labels[0].widget.text, "Looks/mat_BC868CE5A075ABB1")

        # click the pin icons to un-pin
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        await pin_icon_images[1].click()
        await ui_test.human_delay()

        # material properties should no longer be visible since un-pinned
        self.assertFalse(frame_material.widget.visible)

        # ensure the pin label is now empty
        pin_labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].identifier=='pin_label_text'")
        self.assertListEqual(pin_labels, [])

        await self.__destroy(_window, _wid)

    async def test_stage_close_clears_hidden_pins_and_rebinds_rows(self):
        """Clear hidden stage-owned pins and bind reopened material rows to the new stage."""
        _window, _wid = await self.__setup_widget("test_stage_close_clears_hidden_pins_and_rebinds_rows")
        _window.position_y = 0
        await ui_test.human_delay()

        # ensure the material frame exists
        frame_material = ui_test.find(f"{_window.title}//Frame/**/Frame[*].identifier=='frame_material_widget'")
        self.assertIsNotNone(frame_material)

        # select a mesh and ensure the material properties are visible
        usd_context = omni.usd.get_context()
        usd_context.get_selection().set_selected_prim_paths(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"], False)
        await ui_test.human_delay(human_delay_speed=10)
        self.assertTrue(frame_material.widget.visible)

        # Collapse pinned sections so every subsequent pin stays inside the test window.
        pin_icon_images = ui_test.find_all(f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'")
        self.assertEqual(len(pin_icon_images), NUM_PIN_ICONS)
        for title in ("OBJECT PROPERTIES", "MATERIAL PROPERTIES", "PARTICLE PROPERTIES", "LOGIC PROPERTIES"):
            header = await self.__scroll_to_label(_window.title, title)
            pin_icon_images = ui_test.find_all(
                f"{_window.title}//Frame/**/Image[*].identifier=='property_frame_pin_icon'"
            )
            pin_icon = min(pin_icon_images, key=lambda icon: abs(icon.center.y - header.center.y))
            await pin_icon.click()
            await ui_test.human_delay()
            header = await self.__scroll_to_label(_window.title, title)
            await header.click()
            await ui_test.human_delay()

        property_frames = (
            _wid._mesh_properties_collapsable_frame,
            _wid._material_properties_collapsable_frame,
            _wid._particle_properties_collapsable_frame,
            _wid._logic_properties_collapsable_frame,
        )
        self.assertEqual([frame.pinned for frame in property_frames], [True] * NUM_PIN_ICONS)
        self.assertTrue(_wid._mesh_properties_collapsable_frame.root.collapsed)
        _wid.show(False)

        # Stage closure must clear pins without a visible pane or a selection refresh.
        await usd_context.close_stage_async()
        await ui_test.human_delay()
        self.assertTrue(all(not frame.pinned for frame in property_frames))

        await open_stage(_get_test_data("usd/project_example/combined.usda"))
        _wid.show(True)
        await ui_test.human_delay()
        self.assertTrue(_wid._mesh_properties_collapsable_frame.root.collapsed)
        self.assertEqual(usd_context.get_selection().get_selected_prim_paths(), [])
        self.assertFalse(frame_material.widget.visible)

        # Reusing the same prim path must create rows bound to the newly opened stage.
        material_header = await self.__scroll_to_label(_window.title, "MATERIAL PROPERTIES")
        await material_header.click()
        await ui_test.human_delay()
        await self.__set_selection(["/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"])
        self.assertTrue(frame_material.widget.visible)
        model = _wid._material_properties_widget._material_properties_widget.property_model
        row = next(item for item in model.get_all_items() if isinstance(item, USDAttributeItem) and item.value_models)
        self.assertEqual(row.value_models[0].stage, usd_context.get_stage())

        await self.__destroy(_window, _wid)

    async def __open_layer_file_picker(self, window, layer_button_name: str, picker_title: str, confirm_text: str):
        """Select the sublayer in the LAYERS panel, then open a file picker with one of its layer buttons.

        Args:
            window: Window that holds the properties pane.
            layer_button_name: Style name of the layer button that opens the file picker.
            picker_title: Title of the file picker window.
            confirm_text: Text of the button that confirms the file picker.

        Returns:
            The confirm button, the directory field, and the file name field of the file picker.
        """
        property_pane_items = ui_test.find_all(f"{window.title}//Frame/**/ScrollingFrame[*]=='PropertiesPaneSection'")
        await property_pane_items[1].click()

        def sublayer_items():
            items = ui_test.find_all(f"{window.title}//Frame/**/ZStack[*].identifier=='layer_item_root'")
            return items if len(items) > 1 else None

        # Layers are expanded by default, select the sublayer
        layer_items = await self.__wait_until(sublayer_items, "Expected the LAYERS panel to show a sublayer")
        await layer_items[1].click()

        layer_button = ui_test.find(f"{window.title}//Frame/**/Image[*].name=='{layer_button_name}'")
        self.assertIsNotNone(layer_button)
        await layer_button.click()

        confirm_button = await self.__wait_until(
            lambda: (
                ui.Workspace.get_window(picker_title)
                and ui_test.find(f"{picker_title}//Frame/**/Button[*].text=='{confirm_text}'")
            ),
            f"Expected the {picker_title!r} file picker to open",
        )
        dir_path_field = ui_test.find(
            f"{picker_title}//Frame/**/StringField[*].identifier=='filepicker_directory_path'"
        )
        file_name_field = ui_test.find(f"{picker_title}//Frame/**/StringField[*].style_type_name_override=='Field'")
        self.assertIsNotNone(dir_path_field)
        self.assertIsNotNone(file_name_field)
        # The file picker opens on a placeholder, then navigates to the stage directory and rebuilds its path bar.
        # Typing before that rebuild clicks where the field used to be, so the input is lost.
        await self.__wait_until(
            lambda: any(
                crumb.widget.text != "omniverse://"
                for crumb in ui_test.find_all(
                    f"{picker_title}//Frame/**/Button[*].style_type_name_override=='BreadCrumb'"
                )
            ),
            f"Expected the {picker_title!r} file picker to show its start directory",
        )
        await ui_test.human_delay(2)
        return confirm_button, dir_path_field, file_name_field

    async def __enter_file_picker_path(self, dir_path_field, file_name_field, dir_name: str, file_name: str):
        """Type a directory and a file name into an open file picker.

        Args:
            dir_path_field: Directory field of the file picker.
            file_name_field: File name field of the file picker.
            dir_name: Directory to navigate to.
            file_name: File name to type.
        """
        await dir_path_field.input(dir_name, end_key=KeyboardInput.ENTER)
        await self.__wait_until(
            lambda: dir_path_field.model._path == dir_name + "/",
            f"Expected the file picker to navigate to {dir_name!r}",
        )
        await file_name_field.input(file_name, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay()

    async def test_layer_validation_new_layer(self):
        # setup
        _window, _wid = await self.__setup_widget("test_layer_validation_new_layer")
        create_button, dir_path_field, file_name_field = await self.__open_layer_file_picker(
            _window, "CreateLayer", "Create a new layer file", "Create"
        )

        dir_path = Path(self.temp_dir.name)
        dir_name = str(dir_path.resolve())
        file_name = "test.usda"
        await self.__enter_file_picker_path(dir_path_field, file_name_field, dir_name, file_name)

        # Make sure we create the layer in the correct directory
        self.assertEqual(dir_name + "/", dir_path_field.model._path)
        self.assertEqual(file_name, file_name_field.model.get_value_as_string())

        await create_button.click()

        layer_path = dir_path / file_name
        await self.__wait_until(layer_path.exists, f"Expected the new layer file {layer_path}")

        await self.__destroy(_window, _wid)

    async def test_layer_validation_import_layer(self):
        # setup
        _window, _wid = await self.__setup_widget("test_layer_validation_import_layer")
        select_button, dir_path_field, file_name_field = await self.__open_layer_file_picker(
            _window, "ImportLayer", "Select an existing layer file", "Select"
        )

        dir_path = Path(self.temp_dir.name)
        dir_name = str(dir_path.resolve())
        file_name = "test.usda"
        layer_path = dir_path / file_name
        layer_path.touch()
        layer_path.write_text("#usda 1.0")
        await self.__enter_file_picker_path(dir_path_field, file_name_field, dir_name, file_name)

        await select_button.click()

        await self.__wait_until(
            lambda: file_name in [label.widget.text for label in self.__visible(f"{_window.title}//Frame/**/Label[*]")],
            f"Expected the imported layer {file_name!r} in the LAYERS panel",
        )

        await self.__destroy(_window, _wid)

    async def test_layer_validation_import_invalid_layer(self):
        # setup
        _window, _wid = await self.__setup_widget("test_layer_validation_import_invalid_layer")
        file_picker_window_title = "Select an existing layer file"
        select_button, dir_path_field, file_name_field = await self.__open_layer_file_picker(
            _window, "ImportLayer", file_picker_window_title, "Select"
        )

        dir_path = Path(self.temp_dir.name)
        dir_name = str(dir_path.resolve())
        file_name = "test.usda"
        layer_path = dir_path / file_name
        layer_path.touch()
        await self.__enter_file_picker_path(dir_path_field, file_name_field, dir_name, file_name)

        await select_button.click()

        def okay_buttons():
            return [
                button
                for other_window in ui.Workspace.get_windows()
                if (button := ui_test.find(f"{other_window.title}//Frame/**/Button[*].text=='Okay'"))
            ]

        # Making sure that we are hitting a message dialog
        buttons = await self.__wait_until(okay_buttons, "Expected a message dialog for the invalid layer")
        self.assertEqual(len(buttons), 1)
        await buttons[0].click()
        await ui_test.human_delay(3)

        file_browser = ui_test.find(file_picker_window_title)
        file_browser.widget.destroy()

        await self.__destroy(_window, _wid)

    async def test_layers_panel_expanded_by_default(self):
        """Test that the LAYERS panel expands root by default to show sublayers (regression test)."""
        # setup widget
        _window, _wid = await self.__setup_widget("test_layers_panel_expanded_by_default")

        def layer_labels():
            labels = ui_test.find_all(f"{_window.title}//Frame/**/Label[*].name=='PropertiesPaneSectionTreeItem'")
            return labels if len(labels) > 1 else None

        # Should have more than 1 layer visible (root layer should be expanded to show sublayers)
        await self.__wait_until(layer_labels, "Root layer should be expanded to show sublayers")

        await self.__destroy(_window, _wid)

    async def test_editor_repeated_show_reveals_working_layer_without_changing_selection(self):
        """Reveal the working layer when Editor is shown again without selecting its row."""
        # Restore the replacement edit target through the app core before opening the real Editor pane.
        _LayerManagerCore(context_name="").set_edit_target_layer_of_type(_LayerType.replacement, do_undo=False)
        stage = omni.usd.get_context("").get_stage()
        root = stage.GetRootLayer()
        original_sublayers = list(root.subLayerPaths)
        self.addCleanup(setattr, root, "subLayerPaths", original_sublayers)
        # Put the working layer beyond the short layer viewport so reveal must scroll as well as expand.
        siblings = [Sdf.Layer.CreateNew(str(Path(self.temp_dir.name) / f"sibling{i}.usda")) for i in range(12)]
        root.subLayerPaths = [layer.identifier for layer in siblings] + original_sublayers
        window, pane = await self.__setup_widget("test_editor_working_layer_reveal")
        manager = pane._layer_tree_widget
        root_identifier = root.identifier
        target_identifier = stage.GetEditTarget().GetLayer().identifier
        self.assertNotEqual(root_identifier, target_identifier)
        await self.__wait_until(
            lambda: (
                manager._refresh_task
                and manager._refresh_task.done()
                and pane._layer_reveal_task
                and pane._layer_reveal_task.done()
            ),
            "Expected the layer manager to finish its initial publication",
        )

        # Select the root and collapse its children so the working layer is no longer displayed.
        manager._layer_tree_widget._tree_scroll_frame.scroll_y = 0
        root_row = ui_test.find(f"{window.title}//Frame/**/Frame[*].tooltip=='{root_identifier}'")
        self.assertIsNotNone(root_row)
        await root_row.click()
        await self.__wait_until(
            lambda: (
                [item.data["layer"].identifier for item in manager._layer_tree_widget.selection] == [root_identifier]
            ),
            "Expected the user's root-layer row selection",
        )
        root_branch = next(
            branch
            for branch in ui_test.find_all(f"{window.title}//Frame/**/HStack[*].identifier=='expansion_stack'")
            if abs(branch.center.y - root_row.center.y) < 8
        )
        await root_branch.click()
        root_item = manager._model.get_item_children()[0]
        await self.__wait_until(
            lambda: not manager._layer_tree_widget.is_expanded(root_item),
            "Expected the root to collapse before showing Editor again",
        )

        # Use Editor's existing show entry point; only the working layer should be revealed.
        pane.show(True)

        def working_layer_revealed():
            if not pane._layer_reveal_task or not pane._layer_reveal_task.done():
                return False
            target_row = ui_test.find(f"{window.title}//Frame/**/Frame[*].tooltip=='{target_identifier}'")
            if not target_row or not manager._layer_tree_widget.is_expanded(manager._model.get_item_children()[0]):
                return False
            viewport = manager._layer_tree_widget._tree_scroll_frame
            top = viewport.screen_position_y
            return (
                viewport.scroll_y > 0
                and top <= target_row.position.y
                and target_row.position.y + target_row.size.y <= top + viewport.computed_height
            )

        await self.__wait_until(working_layer_revealed, "Expected Editor show to frame the working layer")
        self.assertEqual(
            [root_identifier],
            [item.data["layer"].identifier for item in manager._layer_tree_widget.selection],
        )
        self.assertEqual(target_identifier, stage.GetEditTarget().GetLayer().identifier)
        self.assertTrue(manager._model.edit_target_layer.data["authoring"])
        ancestor = manager._model.edit_target_layer.parent
        while ancestor:
            self.assertTrue(manager._layer_tree_widget.is_expanded(ancestor))
            ancestor = ancestor.parent
        self.assertEqual(1, len(self.__visible(f"{window.title}//Frame/**/Image[*].name=='LayerActive'")))

        # Interrupt a new reveal, spend a rendered interval hidden, then reopen the same manager on a new target.
        pane.show(True)
        pending_reveal = pane._layer_reveal_task
        self.assertFalse(pending_reveal.done())
        pane.show(False)
        window.visible = False
        await self.__wait_until(pending_reveal.done, "Expected the pending reveal to finish while Editor is hidden")
        self.assertFalse(window.visible)
        target_identifier = siblings[-1].identifier
        target_changed = []
        target_subscription = get_eventdispatcher().observe_event(
            event_name=layers.layer_event_name(layers.LayerEventType.EDIT_TARGET_CHANGED),
            filter=layers.get_layers(omni.usd.get_context("")).get_event_key(),
            on_event=lambda _: target_changed.append(True),
            observer_name="lightspeed.trex.properties_pane.widget.tests:hidden_edit_target",
        )
        try:
            stage.SetEditTarget(siblings[-1])
            await self.__wait_until(lambda: target_changed, "Expected the hidden edit-target event to be delivered")
        finally:
            del target_subscription
        window.visible = True
        pane.show(True)
        await self.__wait_until(working_layer_revealed, "Expected reopening Editor to reveal its current target")
        self.assertEqual(
            [root_identifier], [item.data["layer"].identifier for item in manager._layer_tree_widget.selection]
        )
        self.assertTrue(manager._model.edit_target_layer.data["authoring"])

        # Keep the saved section closed when Editor returns, then reveal the target only when reopened.
        header = await self.__scroll_to_label(window.title, "LAYERS")
        await header.click()
        await self.__wait_until(
            lambda: pane._layer_collapsable_frame.root.collapsed,
            "Expected the Layers section to close",
        )
        pane.show(False)
        pane.show(True)
        self.assertTrue(pane._layer_collapsable_frame.root.collapsed)
        self.assertFalse(manager._visible)
        header = await self.__scroll_to_label(window.title, "LAYERS")
        await header.click()
        await self.__wait_until(
            lambda: not pane._layer_collapsable_frame.root.collapsed and working_layer_revealed(),
            "Expected reopening Layers to frame the working layer",
        )
        self.assertEqual(
            [root_identifier],
            [item.data["layer"].identifier for item in manager._layer_tree_widget.selection],
        )

        # Restoring the open section state under a hidden parent must not show the manager prematurely.
        await header.click()
        await self.__wait_until(
            lambda: pane._layer_collapsable_frame.root.collapsed,
            "Expected the Layers section to close before hiding Editor",
        )
        pane.show(False)
        pane._layer_collapsable_frame.root.collapsed = False
        self.assertFalse(pane.window_visible)
        self.assertFalse(manager._visible)
        pane.show(True)
        await self.__wait_until(working_layer_revealed, "Expected the restored open section to reveal its target")
        self.assertEqual(
            [root_identifier],
            [item.data["layer"].identifier for item in manager._layer_tree_widget.selection],
        )
