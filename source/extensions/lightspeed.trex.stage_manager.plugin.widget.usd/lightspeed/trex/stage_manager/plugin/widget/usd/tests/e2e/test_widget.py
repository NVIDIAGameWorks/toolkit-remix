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
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import omni.kit.app
import omni.kit.commands
import omni.kit.context_menu
import omni.kit.test
import omni.kit.undo
from carb.settings import get_settings
from lightspeed.common import constants
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.trex.asset_modifiers.core import AssetModifiersCore
from lightspeed.trex.asset_modifiers.core.settings import AssetModifierSettings
from lightspeed.trex.asset_modifiers.core.tests.e2e.scale_mesh_job import ScaleMeshTestJob
from lightspeed.trex.asset_modifiers.core.tests.e2e.scale_mesh_modifier import ScaleMeshTestModifier
from lightspeed.trex.asset_modifiers.factory import get_instance as _get_asset_modifier_factory
from lightspeed.trex.asset_modifiers.widget.submitter import AssetModifierSubmitter
from lightspeed.trex.asset_pipeline.core.jobs import MeshOptimizationJob, PrepareOptimizationJob, TextureOptimizationJob
from lightspeed.trex.asset_pipeline.core.jobs.asset_replace_apply_handler import AssetReplaceApplyHandler
from lightspeed.trex.comfyui.core.api import ComfyUIAPI
from lightspeed.trex.comfyui.core.enums import RemixType
from lightspeed.trex.comfyui.core.extension import get_comfyui_core_instance
from lightspeed.trex.comfyui.core.models import Workflow, WorkflowInput, WorkflowOutput
from lightspeed.trex.comfyui.core.resolvers import (
    AllStageMeshesResolver,
    AllStageTexturesResolver,
    ConstantResolver,
    SelectedTextureResolver,
)
from lightspeed.trex.stage_manager.plugin.tree.usd.category_groups import CategoryGroupsItem as _CategoryGroupsItem
from lightspeed.trex.stage_manager.plugin.tree.usd.category_groups import CategoryGroupsModel as _CategoryGroupsModel
from lightspeed.trex.stage_manager.plugin.widget.usd.action_logic_graph import (
    LogicGraphWidgetPlugin as _LogicGraphWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.action_rename_prim import (
    PrimRenameNameActionWidgetPlugin as _PrimRenameNameActionWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.focus_in_viewport import (
    FocusInViewportActionWidgetPlugin as _FocusInViewportActionWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.state_hidden_category import (
    IsCategoryHiddenStateWidgetPlugin as _IsCategoryHiddenStateWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.state_is_capture import (
    IsCaptureStateWidgetPlugin as _IsCaptureStateWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.submit_asset_modifier_job import (
    SubmitAssetModifierJobActionWidgetPlugin,
)
from lightspeed.trex.stage_manager.plugin.widget.usd.submit_comfyui_job import (
    SubmitComfyUIJobActionWidgetPlugin as _SubmitComfyUIJobActionWidgetPlugin,
)
from omni import ui, usd
from omni.flux.job_queue.core import get_job_queue
from omni.flux.job_queue.core.enums import ApplyDisposition, JobState
from omni.flux.job_queue.core.execute import JobExecutor
from omni.flux.job_queue.core.handlers import get_apply_executor
from omni.flux.job_queue.core.models import QueueJob, UsageSnapshot
from omni.flux.job_queue.core.settings import JobQueueSettings
from omni.flux.job_queue.widget import get_display_adapter_registry
from omni.flux.prim_name.core import get_prim_name_core_instance
from omni.flux.stage_manager.core.schema import StageManagerSchema
from omni.flux.stage_manager.factory.plugins.tree_plugin import StageManagerTreeItem as _StageManagerTreeItem
from omni.flux.stage_manager.factory.plugins.tree_plugin import StageManagerTreeItemProxy as _StageManagerTreeItemProxy
from omni.flux.stage_manager.factory.plugins.tree_plugin import StageManagerTreeModel as _StageManagerTreeModel
from omni.flux.stage_manager.factory.plugins.tree_plugin import TreeRefreshResult
from omni.flux.stage_manager.plugin.tree.usd.prim_groups import PrimGroupsModel
from omni.flux.utils.common.menus import Menu, MenuGroup, MenuItem
from omni.flux.stage_manager.plugin.widget.usd.base import (
    StageManagerStateWidgetPlugin as _StageManagerStateWidgetPlugin,
)
from omni.flux.utils.tests.context_managers import open_test_project
from omni.flux.utils.widget.resources import get_test_data
from omni.kit import ui_test
from omni.kit.notification_manager import destroy_all_notifications, get_all_notifications
from omni.kit.test_suite.helpers import arrange_windows, get_test_data_path
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade
from requests import Response


class TestStageManagerPluginWidget(omni.kit.test.AsyncTestCase):
    FOCUS_IN_VIEWPORT_TOOLTIP_ENABLED = "Frame prim in the viewport (F)"
    FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED = "The prim cannot be framed in the viewport"
    NICKNAME_ATTRIBUTE = "nickname"
    SHARED_NICKNAME = "Shared nickname"
    UNRELATED_NICKNAME = "Unrelated nickname"
    SOURCE_NICKNAME = "Source nickname"
    CAPTURE_NICKNAME = "Capture nickname"
    REPLACEMENT_NICKNAME = "Replacement nickname"
    PROJECT_NICKNAME = "Project nickname"
    UNRELATED_PROPERTY = "unrelated"
    SOURCE_PROPERTY_VALUE = "Keep source property"
    INSTANCE_PROPERTY_VALUE = "Keep instance property"

    # Before running each test
    async def setUp(self):
        self.context = usd.get_context("")
        await self.context.new_stage_async()
        self.stage = self.context.get_stage()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.project_path, self.remix_dir = await self.__setup_directories()

    # After running each test
    async def tearDown(self):
        if self.context.get_stage():
            await self.context.close_stage_async()

        await self.__cleanup_directories()
        self.temp_dir.cleanup()

        self.stage = None
        self.context = None
        self.temp_dir = None

    async def __setup_widget(self, widget_plugin_type: type[_StageManagerStateWidgetPlugin]):
        await arrange_windows()

        window = ui.Window(
            f"TestWidgetPluginsWindow_{self._testMethodName}",
            width=200,
            height=100,
            position_x=500,
            position_y=100,
            flags=ui.WINDOW_FLAGS_MODAL | ui.WINDOW_FLAGS_NO_DOCKING,
        )
        with window.frame:
            widget = widget_plugin_type()
        window.focus()
        await ui_test.human_delay()

        return window, widget

    async def __destroy(self, window):
        window.visible = False
        window.destroy()
        await ui_test.human_delay()

    async def __setup_directories(self):
        project_dir = Path(self.temp_dir.name) / "projects" / "MyProject"
        project_path = (project_dir / "my_project.usda").resolve()

        remix_dir = (Path(self.temp_dir.name) / constants.REMIX_FOLDER).resolve()
        captures_dir = remix_dir / constants.REMIX_CAPTURE_FOLDER
        mods_dir = remix_dir / constants.REMIX_MODS_FOLDER
        lib_dir = remix_dir / "lib"

        mod_dir = mods_dir / "ExistingMod"

        os.makedirs(project_dir)
        os.makedirs(captures_dir)
        os.makedirs(lib_dir)
        os.makedirs(mod_dir)

        (lib_dir / "d3d9.dll").touch()

        test_capture_path = Path(get_test_data_path(__name__, "usd/capture.usda")).resolve()
        test_mod_path = Path(get_test_data_path(__name__, "usd/mod.usda")).resolve()

        shutil.copy(str(test_capture_path), str(captures_dir / "capture.usda"))
        shutil.copy(str(test_mod_path), str(mod_dir / constants.REMIX_MOD_FILE))

        return project_path, remix_dir

    async def __create_project(self, create_symlinks: bool):
        test_project_path = Path(get_test_data_path(__name__, "usd/project.usda"))
        shutil.copy(str(test_project_path), str(self.project_path))

        if create_symlinks:
            remix_project = self.remix_dir / constants.REMIX_MODS_FOLDER / self.project_path.parent.stem
            subprocess.check_call(
                f'mklink /J "{remix_project}" "{self.project_path.parent}"',
                shell=True,
            )
            subprocess.check_call(
                f'mklink /J "{self.project_path.parent / constants.REMIX_DEPENDENCIES_FOLDER}" "{self.remix_dir}"',
                shell=True,
            )

    async def test_prim_name_columns_render_one_name_field(self):
        await arrange_windows(topleft_window="Stage")
        window = ui.Window("TestSinglePrimNameField", width=400, height=100)
        model = _StageManagerTreeModel()
        item = _StageManagerTreeItem(
            display_name="TestPrim",
            tooltip="/World/TestPrim",
            data=self.stage.DefinePrim("/World/TestPrim", "Xform"),
        )

        try:
            with window.frame:
                with ui.HStack():
                    item.build_widget()
                    _LogicGraphWidgetPlugin().build_icon_ui(model, item, 0, False)
                    _PrimRenameNameActionWidgetPlugin().build_icon_ui(model, item, 0, False)

            await ui_test.human_delay(5)

            name_fields = ui_test.find_all(f"{window.title}//Frame/**/Label[*].identifier=='nickname_field'")
            self.assertEqual(1, len(name_fields))
        finally:
            model.destroy()
            window.destroy()

    def __create_nickname_prims(self):
        source = self.stage.DefinePrim("/RootNode/meshes/mesh_1234567890ABCDEF", "Xform")
        instances = []
        for index in range(2):
            instance = self.stage.DefinePrim(f"/RootNode/instances/inst_1234567890ABCDEF_{index}", "Xform")
            instance.GetReferences().AddInternalReference(source.GetPath())
            instances.append(instance)
        return source, instances

    def __create_nickname_item(self, prim):
        root = _StageManagerTreeItem(display_name="RootNode", data=self.stage.GetPrimAtPath("/RootNode"))
        group = _StageManagerTreeItem(display_name=prim.GetParent().GetName(), data=prim.GetParent())
        group.parent = root
        item = _StageManagerTreeItem(display_name=prim.GetName(), data=prim)
        item.parent = group
        return item

    async def __show_restore_name_menu(self, model, item, expected_enabled):
        registered_menus = omni.kit.context_menu.get_menu_dict(MenuGroup.SELECTED_PRIMS.value, "")
        nickname_menus = [
            menu
            for menu in registered_menus
            if isinstance(menu.get("name"), dict) and MenuItem.PRIM_NICENAME.value in menu["name"]
        ]
        self.assertEqual(len(nickname_menus), 1)
        omni.kit.context_menu.get_instance().show_context_menu(
            Menu.STAGE_MANAGER.value,
            model.get_context_menu_payload(_StageManagerTreeItemProxy(item)),
            nickname_menus,
        )
        await ui_test.human_delay()
        menu = ui.Menu.get_current()
        self.assertIsNotNone(menu)
        nickname_menu = next(
            child
            for child in ui.Inspector.get_children(menu)
            if isinstance(child, ui.Menu) and child.text == MenuItem.PRIM_NICENAME.value
        )
        restore_item = next(
            child
            for child in ui.Inspector.get_children(nickname_menu)
            if isinstance(child, ui.MenuItem) and child.text == MenuItem.REMOVE_PRIM_NICENAME.value
        )
        self.assertEqual(restore_item.enabled, expected_enabled)

    async def test_restore_prim_nickname_resolves_source_for_instance_and_source_rows(self):
        """Restore either row's shared source nickname with undo and redo, preserving an unrelated selection."""
        source, instances = self.__create_nickname_prims()
        root_layer = self.stage.GetRootLayer()
        nickname_path = source.GetPath().AppendProperty(self.NICKNAME_ATTRIBUTE)
        unrelated = self.stage.DefinePrim("/RootNode/meshes/mesh_FEDCBA0987654321", "Xform")
        unrelated.CreateAttribute(self.NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String).Set(self.UNRELATED_NICKNAME)
        instance_item = self.__create_nickname_item(instances[0])
        source_item = self.__create_nickname_item(source)
        model = PrimGroupsModel(context_name="")
        window = ui.Window("TestRestorePrimNickname", width=400, height=100)
        try:
            with window.frame:
                instance_item.build_widget()

            self.context.get_selection().set_selected_prim_paths([str(unrelated.GetPath())], False)
            await ui_test.emulate_mouse_move(ui_test.Vec2(400, 200))
            await ui_test.human_delay()
            for row_kind, item in (
                ("instance_row", instance_item),
                ("source_row", source_item),
            ):
                with self.subTest(row_kind=row_kind):
                    self.assertTrue(
                        get_prim_name_core_instance(context_name="").set_nickname(
                            instances[0].GetPath(), self.SHARED_NICKNAME
                        )
                    )
                    self.assertIsNotNone(root_layer.GetPropertyAtPath(nickname_path))

                    # Restore the clicked row even while another source is selected.
                    await self.__show_restore_name_menu(model, item, True)
                    await ui_test.select_context_menu(
                        f"{MenuItem.PRIM_NICENAME.value}/{MenuItem.REMOVE_PRIM_NICENAME.value}",
                        offset=ui_test.Vec2(10, 10),
                    )
                    await ui_test.human_delay()

                    self.assertIsNone(root_layer.GetPropertyAtPath(nickname_path))
                    await self.__show_restore_name_menu(model, item, False)
                    omni.kit.context_menu.close_menu()
                    await ui_test.human_delay()
                    for instance in instances:
                        self.assertIsNone(
                            root_layer.GetPropertyAtPath(instance.GetPath().AppendProperty(self.NICKNAME_ATTRIBUTE))
                        )
                        self.assertFalse(instance.GetAttribute(self.NICKNAME_ATTRIBUTE))
                    self.assertEqual(unrelated.GetAttribute(self.NICKNAME_ATTRIBUTE).Get(), self.UNRELATED_NICKNAME)

                    # Undo restores the shared nickname and makes restoration available again.
                    omni.kit.undo.undo()
                    await ui_test.human_delay()

                    self.assertEqual(root_layer.GetPropertyAtPath(nickname_path).default, self.SHARED_NICKNAME)
                    for instance in instances:
                        self.assertEqual(instance.GetAttribute(self.NICKNAME_ATTRIBUTE).Get(), self.SHARED_NICKNAME)
                    await self.__show_restore_name_menu(model, item, True)
                    omni.kit.context_menu.close_menu()
                    await ui_test.human_delay()

                    omni.kit.undo.redo()
                    await ui_test.human_delay()

                    self.assertIsNone(root_layer.GetPropertyAtPath(nickname_path))
                    for instance in instances:
                        self.assertFalse(instance.GetAttribute(self.NICKNAME_ATTRIBUTE))
                    await self.__show_restore_name_menu(model, item, False)
                    omni.kit.context_menu.close_menu()
                    await ui_test.human_delay()
        finally:
            omni.kit.context_menu.close_menu()
            model.destroy()
            await self.__destroy(window)

    async def test_restore_prim_nickname_ignores_empty_instance_opinion(self):
        """Restore the source nickname through an instance row while retaining its empty nickname opinion."""
        source, instances = self.__create_nickname_prims()
        source.CreateAttribute(self.NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String).Set(self.SOURCE_NICKNAME)
        instances[0].CreateAttribute(self.NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String).Set("")
        root_layer = self.stage.GetRootLayer()
        instance_nickname_path = instances[0].GetPath().AppendProperty(self.NICKNAME_ATTRIBUTE)
        item = self.__create_nickname_item(instances[0])
        model = PrimGroupsModel(context_name="")
        await arrange_windows()
        await ui_test.emulate_mouse_move(ui_test.Vec2(400, 200))
        await ui_test.human_delay()
        try:
            # The instance's empty opinion must not hide its source's restore action.
            await self.__show_restore_name_menu(model, item, True)
            await ui_test.select_context_menu(
                f"{MenuItem.PRIM_NICENAME.value}/{MenuItem.REMOVE_PRIM_NICENAME.value}",
                offset=ui_test.Vec2(10, 10),
            )
            await ui_test.human_delay()

            self.assertIsNone(root_layer.GetPropertyAtPath(source.GetPath().AppendProperty(self.NICKNAME_ATTRIBUTE)))
            self.assertEqual(root_layer.GetPropertyAtPath(instance_nickname_path).default, "")
            await self.__show_restore_name_menu(model, item, False)
        finally:
            omni.kit.context_menu.close_menu()
            model.destroy()
            await ui_test.human_delay()

    async def test_restore_prim_nickname_preserves_other_layers_and_properties(self):
        """Restore only the project nickname with reversible edits and disable restoration for inherited nicknames."""
        root_layer = self.stage.GetRootLayer()
        capture_layer = Sdf.Layer.CreateAnonymous("capture.usda")
        replacement_layer = Sdf.Layer.CreateAnonymous("replacement.usda")
        root_layer.subLayerPaths = [replacement_layer.identifier, capture_layer.identifier]
        with Usd.EditContext(self.stage, capture_layer):
            source, instances = self.__create_nickname_prims()
            source.CreateAttribute(self.NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String).Set(self.CAPTURE_NICKNAME)
        with Usd.EditContext(self.stage, replacement_layer):
            source.GetAttribute(self.NICKNAME_ATTRIBUTE).Set(self.REPLACEMENT_NICKNAME)
        source.GetAttribute(self.NICKNAME_ATTRIBUTE).Set(self.PROJECT_NICKNAME)
        source.CreateAttribute(self.UNRELATED_PROPERTY, Sdf.ValueTypeNames.String).Set(self.SOURCE_PROPERTY_VALUE)
        instances[0].CreateAttribute(self.UNRELATED_PROPERTY, Sdf.ValueTypeNames.String).Set(
            self.INSTANCE_PROPERTY_VALUE
        )
        nickname_path = source.GetPath().AppendProperty(self.NICKNAME_ATTRIBUTE)
        capture_before = capture_layer.ExportToString()
        replacement_before = replacement_layer.ExportToString()
        root_before = root_layer.ExportToString()
        self.stage.SetEditTarget(replacement_layer)
        item = self.__create_nickname_item(instances[0])
        model = PrimGroupsModel(context_name="")
        await arrange_windows()
        await ui_test.emulate_mouse_move(ui_test.Vec2(400, 200))
        await ui_test.human_delay()
        try:
            # A different edit target must not redirect the project nickname removal.
            await self.__show_restore_name_menu(model, item, True)
            await ui_test.select_context_menu(
                f"{MenuItem.PRIM_NICENAME.value}/{MenuItem.REMOVE_PRIM_NICENAME.value}",
                offset=ui_test.Vec2(10, 10),
            )
            await ui_test.human_delay()

            self.assertIsNone(root_layer.GetPropertyAtPath(nickname_path))
            self.assertEqual(source.GetAttribute(self.NICKNAME_ATTRIBUTE).Get(), self.REPLACEMENT_NICKNAME)
            self.assertEqual(source.GetAttribute(self.UNRELATED_PROPERTY).Get(), self.SOURCE_PROPERTY_VALUE)
            self.assertEqual(instances[0].GetAttribute(self.UNRELATED_PROPERTY).Get(), self.INSTANCE_PROPERTY_VALUE)
            self.assertEqual(capture_layer.ExportToString(), capture_before)
            self.assertEqual(replacement_layer.ExportToString(), replacement_before)
            self.assertEqual(self.stage.GetEditTarget().GetLayer(), replacement_layer)
            root_after = root_layer.ExportToString()

            # Inherited nicknames remain visible but provide no project opinion to restore.
            await self.__show_restore_name_menu(model, item, False)
            omni.kit.context_menu.close_menu()
            await ui_test.human_delay()
            omni.kit.undo.undo()
            await ui_test.human_delay()

            self.assertEqual(root_layer.ExportToString(), root_before)
            self.assertEqual(capture_layer.ExportToString(), capture_before)
            self.assertEqual(replacement_layer.ExportToString(), replacement_before)
            self.assertEqual(self.stage.GetEditTarget().GetLayer(), replacement_layer)
            await self.__show_restore_name_menu(model, item, True)
            omni.kit.context_menu.close_menu()
            await ui_test.human_delay()

            omni.kit.undo.redo()
            await ui_test.human_delay()

            self.assertEqual(root_layer.ExportToString(), root_after)
            self.assertEqual(capture_layer.ExportToString(), capture_before)
            self.assertEqual(replacement_layer.ExportToString(), replacement_before)
            self.assertEqual(self.stage.GetEditTarget().GetLayer(), replacement_layer)
            await self.__show_restore_name_menu(model, item, False)
        finally:
            omni.kit.context_menu.close_menu()
            model.destroy()
            await ui_test.human_delay()

    async def __cleanup_directories(self):
        shutil.rmtree(self.remix_dir / constants.REMIX_MODS_FOLDER / self.project_path.parent.stem, ignore_errors=True)
        shutil.rmtree(self.project_path.parent / constants.REMIX_DEPENDENCIES_FOLDER, ignore_errors=True)

    async def test_create_particle_system_row_preserves_mesh_selection_and_supports_undo(self):
        """Create an emitter on the clicked material without selecting its row."""
        # Keep a different material's mesh selected while both material action rows are visible.
        material = UsdShade.Material.Define(self.stage, "/RootNode/Looks/AEmitterMaterial").GetPrim()
        other_material = UsdShade.Material.Define(self.stage, "/RootNode/Looks/ZSelectedMaterial")
        mesh = UsdGeom.Mesh.Define(self.stage, "/RootNode/meshes/mesh_0000000000000001/mesh")
        mesh.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        mesh.CreateFaceVertexCountsAttr([3])
        mesh.CreateFaceVertexIndicesAttr([0, 1, 2])
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(other_material)
        mesh_path = str(mesh.GetPath())
        self.context.get_selection().set_selected_prim_paths([mesh_path], False)

        # Build the production interaction so icon presses reach the real delegate and USD selection synchronization.
        schema = StageManagerSchema(
            context={"name": "RemixCurrentStageContextPlugin", "context_name": ""},
            interactions=[
                {
                    "name": "RemixAllMaterialsInteractionPlugin",
                    "columns": [
                        {
                            "name": "HorizontalColumnPlugin",
                            "display_name": "Material",
                            "widgets": [{"name": "PrimTreeWidgetPlugin"}],
                        },
                        {
                            "name": "HorizontalColumnPlugin",
                            "display_name": "Particle System",
                            "widgets": [{"name": "ParticleSystemsActionWidgetPlugin"}],
                        },
                    ],
                }
            ],
        )
        schema.context.setup()
        interaction = schema.interactions[0]
        window = ui.Window("TestParticleRowCreation", width=600, height=350)

        async def wait_until(predicate):
            async def observe_state():
                while not predicate():
                    await omni.kit.app.get_app().next_update_async()

            try:
                await asyncio.wait_for(observe_state(), timeout=10)
            except TimeoutError as error:
                images = ui_test.find_all(f"{window.title}//Frame/**/Image[*]")
                raise AssertionError(
                    f"Particle row state did not settle: tree selection={selected_tree_paths()}, "
                    f"USD selection={self.context.get_selection().get_selected_prim_paths()}, "
                    f"mesh rows={len(interaction.tree.model.get_items_by_path(mesh_path))}, "
                    f"images={[(image.widget.name, image.widget.visible) for image in images]}"
                ) from error

        def selected_tree_paths():
            return [
                str(item.original_tree_item.data.GetPath())
                for item in interaction.tree.model.selection
                if item.original_tree_item.data
            ]

        try:
            interaction.setup(schema.context)
            with window.frame:
                interaction.build_ui()
            interaction.set_active(True)
            window.focus()
            await ui_test.human_delay()
            await wait_until(
                lambda: (
                    selected_tree_paths() == [mesh_path]
                    and len(ui_test.find_all(f"{window.title}//Frame/**/Image[*].name=='Particle'")) >= 2
                )
            )
            self.assertEqual(self.context.get_selection().get_selected_prim_paths(), [mesh_path])

            # Click the first material's create icon, rather than its name or the selected mesh's action.
            actions = ui_test.find_all(f"{window.title}//Frame/**/Image[*].name=='Particle'")
            action = min(actions, key=lambda reference: reference.position.y)
            self.assertEqual(action.widget.tooltip, "Create a Particle System")
            await action.click()
            await ui_test.human_delay()
            await wait_until(
                lambda: (
                    material.HasAPI(constants.PARTICLE_SCHEMA_NAME)
                    and selected_tree_paths() == [mesh_path]
                    and ui_test.find(f"{window.title}//Frame/**/Image[*].name=='DeleteParticle'") is not None
                )
            )
            self.assertEqual(self.context.get_selection().get_selected_prim_paths(), [mesh_path])
            self.assertFalse(other_material.GetPrim().HasAPI(constants.PARTICLE_SCHEMA_NAME))
            self.assertFalse(mesh.GetPrim().HasAPI(constants.PARTICLE_SCHEMA_NAME))

            # Undo the row action and keep the original mesh selected throughout the resulting tree refresh.
            omni.kit.undo.undo()
            await wait_until(
                lambda: (
                    not material.HasAPI(constants.PARTICLE_SCHEMA_NAME)
                    and selected_tree_paths() == [mesh_path]
                    and ui_test.find(f"{window.title}//Frame/**/Image[*].name=='DeleteParticle'") is None
                )
            )
            self.assertEqual(self.context.get_selection().get_selected_prim_paths(), [mesh_path])
            self.assertFalse(other_material.GetPrim().HasAPI(constants.PARTICLE_SCHEMA_NAME))
            self.assertFalse(mesh.GetPrim().HasAPI(constants.PARTICLE_SCHEMA_NAME))
        finally:
            interaction.set_active(False)
            interaction.on_hidden()
            interaction.destroy()
            schema.context.cleanup()
            window.destroy()

    async def __click_disabled_comfyui_action(self, widget, window, model, item, tooltip: str):
        """Click the disabled AI Tools action and return the layout-open spy.

        Args:
            widget: Stage Manager ComfyUI action plugin under test.
            window: Window that hosts the action.
            model: Stage Manager tree model passed to the action.
            item: Tree item whose row shows the action.
            tooltip: Expected disabled-state tooltip.

        Returns:
            The spy for the AI Tools layout opening.
        """
        with patch.object(widget, "_open_ai_tools_layout") as open_layout:
            with window.frame:
                widget.build_icon_ui(model, item, 0, False)
            window.focus()
            await ui_test.human_delay(2)

            action = ui_test.find(f"{window.title}//Frame/Image[*].identifier=='submit_comfyui_job_widget_image'")
            self.assertIsNotNone(action)
            self.assertEqual(action.widget.name, "AIToolsDisabled")
            self.assertEqual(action.widget.tooltip, tooltip)

            # Click the visible disabled-state action and follow its recovery path.
            await action.click()
            await ui_test.human_delay()
        return open_layout

    async def test_comfyui_action_from_another_tab_focuses_workflow_and_asset_modifiers(self):
        """Open inactive tool tabs through their disabled actions without adding jobs to the queue."""
        # Disable both submit actions so each click must select its tool tab instead of creating jobs.
        workspace = ui.Workspace.dump_workspace()
        await get_comfyui_core_instance("").shutdown()
        settings = AssetModifierSettings()
        active_modifier = settings.active_modifier_name
        settings.set_active_modifier_name("")
        graph_ids = {graph.graph_id for graph in get_job_queue().get_graph_snapshots()}
        window, _ = await self.__setup_widget(_SubmitComfyUIJobActionWidgetPlugin)
        window.flags = ui.WINDOW_FLAGS_NO_DOCKING
        model = _StageManagerTreeModel()
        item = _StageManagerTreeItem(display_name="Material", data=self.stage.DefinePrim("/Material"))
        workflow_title = constants.WindowNames.COMFYUI_WORKFLOW.value
        modifier_title = constants.WindowNames.ASSET_MODIFIERS.value
        try:
            for title, plugin, identifier, tooltip in (
                (
                    workflow_title,
                    _SubmitComfyUIJobActionWidgetPlugin,
                    "submit_comfyui_job_widget_image",
                    "ComfyUI is not connected",
                ),
                (
                    modifier_title,
                    SubmitAssetModifierJobActionWidgetPlugin,
                    "submit_asset_modifier_job_widget_image",
                    "Select to open Asset Modifiers",
                ),
            ):
                with self.subTest(title=title):
                    # Dock both tools together and select the other tab so the target starts inactive.
                    for name in (workflow_title, modifier_title):
                        ui.Workspace.show_window(name, True)
                    await ui_test.human_delay()
                    workflow = ui.Workspace.get_window(workflow_title)
                    modifier = ui.Workspace.get_window(modifier_title)
                    workflow.dock_in(ui.Workspace.get_window("DockSpace"), ui.DockPosition.SAME)
                    async with asyncio.timeout(30):
                        while not workflow.docked:
                            await ui_test.human_delay()
                        modifier.dock_in(workflow, ui.DockPosition.SAME)
                        while not (modifier.docked and modifier.dock_id == workflow.dock_id):
                            await ui_test.human_delay()
                        other = modifier if title == workflow_title else workflow
                        other.focus()
                        while not other.is_selected_in_dock():
                            await ui_test.human_delay()
                    self.assertFalse(ui.Workspace.get_window(title).is_selected_in_dock())
                    with window.frame:
                        plugin().build_icon_ui(model, item, 0, False)
                    window.visible = True
                    window.focus()
                    await ui_test.human_delay()
                    action = ui_test.find(f"{window.title}//Frame/Image[*].identifier=='{identifier}'")
                    self.assertIn("Disabled", action.widget.name)
                    self.assertIn(tooltip, action.widget.tooltip)
                    # Click the disabled action and expect its tool to become the selected dock tab.
                    await action.click()
                    async with asyncio.timeout(30):
                        if task := _SubmitComfyUIJobActionWidgetPlugin._layout_task:
                            await task
                        while not (
                            (target := ui.Workspace.get_window(title)).visible
                            and target.docked
                            and target.is_selected_in_dock()
                        ):
                            await ui_test.human_delay()
                    # Focus recovery must not add a graph to the shared queue.
                    self.assertEqual({graph.graph_id for graph in get_job_queue().get_graph_snapshots()}, graph_ids)
        finally:
            _SubmitComfyUIJobActionWidgetPlugin.cancel_pending_submissions()
            settings.set_active_modifier_name(active_modifier or "")
            model.destroy()
            await self.__destroy(window)
            ui.Workspace.restore_workspace(workspace)
            await ui_test.human_delay()

    async def test_comfyui_action_is_disabled_for_active_workflow_without_selection_input(self):
        """The real context core with Constant and whole-stage inputs disables the action and submits nothing."""
        # Connect the registered context core at the HTTP boundary and select a real workflow without selection inputs.
        core = get_comfyui_core_instance("")
        with (
            patch.object(ComfyUIAPI, "ping", new=AsyncMock()),
            patch.object(ComfyUIAPI, "get_workflow_list", new=AsyncMock(return_value=[])),
            patch.object(ComfyUIAPI, "get_workflow_types", new=AsyncMock(return_value=[])),
        ):
            await core.connect()
        core.set_workflow(
            Workflow(
                name="whole_stage",
                api={"1": {"inputs": {"steps": 1, "model": "", "image": ""}}},
                inputs=[
                    WorkflowInput(
                        port_id="1.inputs.steps",
                        label="Steps",
                        native_type=int,
                        default_value=1,
                        value=ConstantResolver(value=1),
                    ),
                    WorkflowInput(
                        port_id="1.inputs.model",
                        label="Model",
                        native_type=Path,
                        default_value=Path(),
                        value=AllStageMeshesResolver(),
                        remix_type=RemixType.MESH_FILE_PATH,
                    ),
                    WorkflowInput(
                        port_id="1.inputs.image",
                        label="Image",
                        native_type=Path,
                        default_value=Path(),
                        value=AllStageTexturesResolver(),
                        remix_type=RemixType.TEXTURE_FILE_PATH,
                    ),
                ],
            )
        )
        window, widget = await self.__setup_widget(widget_plugin_type=_SubmitComfyUIJobActionWidgetPlugin)
        model = _StageManagerTreeModel()
        item = _StageManagerTreeItem(
            display_name="Material", tooltip="Material", data=self.stage.DefinePrim("/Material")
        )
        try:
            self.assertTrue(core.is_ready)
            with patch.object(core, "prepare_submission") as prepare_submission:
                open_layout = await self.__click_disabled_comfyui_action(
                    widget,
                    window,
                    model,
                    item,
                    "The workflow has no Selected Texture or Selected Mesh input. Select to open AI Tools.",
                )

            open_layout.assert_called_once_with()
            prepare_submission.assert_not_called()
        finally:
            await self.__destroy(window)
            await core.shutdown()
            core.set_workflow(None)

    async def test_comfyui_action_icon_preserves_multi_selection_for_active_workflow(self):
        """Submit the Stage Manager selection and report its local results with captured ComfyUI HTTP responses."""
        queue = get_job_queue()
        settings = JobQueueSettings()
        original_settings = (settings.scheduler_enabled, settings.auto_apply)
        window = model = core = None
        known_graphs = None
        claimed_jobs = []
        # This test checks submission and result notifications. Apply of the generated textures is out of its scope.
        settings.set_scheduler_enabled(False)
        settings.set_auto_apply(False)
        try:
            # Prepare the shared queue and external image fixture with scheduler restoration already protected.
            known_graphs = {graph.graph_id for graph in queue.get_graph_snapshots()}
            core = get_comfyui_core_instance("")
            window, widget = await self.__setup_widget(widget_plugin_type=_SubmitComfyUIJobActionWidgetPlugin)
            model = _StageManagerTreeModel()
            image = Path(
                get_test_data("textures/Normal_Map_Test_DirectX.png", ext_name="omni.flux.utils.octahedral_converter")
            ).read_bytes()

            async def serve_response(_api, _method, endpoint, **kwargs):
                """Return captured HTTP responses through the real client."""
                payload = {
                    "/prompt": {"prompt_id": "stage-manager-submission"},
                    "/history/stage-manager-submission": {
                        "stage-manager-submission": {
                            "status": {"completed": True},
                            "outputs": {"2": {"images": [{"filename": "albedo.png", "type": "output"}]}},
                        }
                    },
                }.get(endpoint, {})
                if endpoint == "/upload/image":
                    payload = {"name": kwargs["files"]["image"][0], **kwargs["data"]}
                response = Response()
                response.status_code = 200
                response._content_consumed = True
                response._content = image if endpoint == "/view" else json.dumps(payload).encode("utf-8")
                return response

            with patch.object(ComfyUIAPI, "_request", new=serve_response):
                async with open_test_project("usd/project_example/combined.usda") as project_url:
                    stage = self.context.get_stage()
                    paths = [f"/RootNode/Looks/Submission{index}" for index in range(3)]
                    items = []
                    for index, path in enumerate(paths):
                        material = UsdShade.Material.Define(stage, path)
                        shader = UsdShade.Shader.Define(stage, f"{path}/Shader")
                        shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
                        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
                        shader.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset).Set(
                            Sdf.AssetPath(f"{project_url.parent_url}/sources/textures/ingested/16px_Diffuse.dds")
                        )
                        items.append(_StageManagerTreeItem(display_name=f"Material {index}", data=material.GetPrim()))
                    # The action must use the two selected rows, not every compatible material.
                    proxies = [_StageManagerTreeItemProxy(item) for item in items]
                    model.publish_refresh_result(
                        TreeRefreshResult(
                            canonical_root_items=items,
                            root_items=proxies,
                            items_by_path={path: [proxy] for path, proxy in zip(paths, proxies)},
                            item_by_hash={hash(proxy): proxy for proxy in proxies},
                            path_by_hash={hash(proxy): path for path, proxy in zip(paths, proxies)},
                            visible_items_count=len(items),
                            visible_non_virtual_items_count=len(items),
                            input_items_count=len(items),
                            output_items_count=len(items),
                        )
                    )
                    model.selection = proxies[:2]
                    self.context.get_selection().set_selected_prim_paths(paths[:2], True)
                    await core.connect()
                    core.set_workflow(
                        Workflow(
                            name="upscale_4x",
                            display_name="Upscale",
                            api={
                                "1": {"class_type": "LoadImage", "inputs": {"image": ""}},
                                "2": {
                                    "class_type": "SaveImage",
                                    "inputs": {"images": ["1", 0], "filename_prefix": "stage_manager"},
                                },
                            },
                            inputs=[
                                WorkflowInput(
                                    "1.inputs.image",
                                    "Texture",
                                    Path,
                                    Path(),
                                    SelectedTextureResolver(context_name=""),
                                    remix_type=RemixType.TEXTURE_FILE_PATH,
                                )
                            ],
                            output_specs=[WorkflowOutput("2", RemixType.TEXTURE_FILE_PATH, texture_type="albedo")],
                        )
                    )
                    with window.frame:
                        widget.build_icon_ui(model, items[0], 0, False)
                    window.focus()
                    await ui_test.human_delay()
                    action = ui_test.find(
                        f"{window.title}//Frame/Image[*].identifier=='submit_comfyui_job_widget_image'"
                    )
                    self.assertEqual(action.widget.name, "AITools")
                    destroy_all_notifications()
                    await action.click()
                    async with asyncio.timeout(30):
                        while not get_all_notifications():
                            await ui_test.human_delay()
                    graphs = [graph for graph in queue.get_graph_snapshots() if graph.graph_id not in known_graphs]
                    self.assertEqual(len(graphs), 2)
                    self.assertEqual([queue.get_job(graph.jobs[0].job_id).material_path for graph in graphs], paths[:2])
                    (notification,) = get_all_notifications()
                    self.assertEqual(notification.info.text, "Submitted 2 job(s) to the job queue.")
                    self.assertEqual(
                        [button.text for button in notification.info.button_infos], ["Open AI Tools layout"]
                    )

                    # Await dispatch and both completion notifications within one timeout, even when no job is ready.
                    destroy_all_notifications()
                    generation_jobs = {graph.jobs[0].job_id for graph in graphs}
                    async with asyncio.timeout(30):
                        while len(get_all_notifications()) < len(graphs):
                            claimed = queue.claim_runnable_jobs()
                            claimed_jobs.extend(claimed)
                            for job_id in claimed:
                                if job_id in generation_jobs:
                                    await JobExecutor(queue).execute(job_id)
                            await ui_test.human_delay()
                    self.assertEqual([item.info.text for item in get_all_notifications()], ["Upscale: DONE"] * 2)
        finally:
            try:
                queue.release_scheduled_jobs(claimed_jobs)
                _SubmitComfyUIJobActionWidgetPlugin.cancel_pending_submissions()
                await asyncio.gather(
                    *_SubmitComfyUIJobActionWidgetPlugin._submissions._tasks.values(), return_exceptions=True
                )
                if core is not None:
                    await core.shutdown()
                if known_graphs is not None and (
                    submitted := [
                        graph.graph_id for graph in queue.get_graph_snapshots() if graph.graph_id not in known_graphs
                    ]
                ):
                    queue.delete_graphs(submitted, UsageSnapshot())
            finally:
                if model is not None:
                    model.destroy()
                destroy_all_notifications()
                settings.set_scheduler_enabled(original_settings[0])
                settings.set_auto_apply(original_settings[1])
                if window is not None:
                    await self.__destroy(window)

    async def test_asset_modifier_action_selected_capture_mesh_scales_processes_and_replaces_reference(self):
        """Run the selected capture mesh through the modifier, real asset pipeline, Apply, and Revert."""
        queue = get_job_queue()
        queue_settings = JobQueueSettings()
        original_queue_settings = (queue_settings.scheduler_enabled, queue_settings.auto_apply)
        original_graph_ids = {snapshot.graph_id for snapshot in queue.get_graph_snapshots()}
        settings = AssetModifierSettings()
        _get_asset_modifier_factory().register_plugins([ScaleMeshTestModifier])
        settings.set_active_modifier_name(ScaleMeshTestModifier.name)
        settings.set_value(ScaleMeshTestModifier, ScaleMeshTestModifier.inputs[1], 2.0)
        queue_settings.set_scheduler_enabled(True)
        ui.Workspace.show_window(constants.WindowNames.ASSET_MODIFIERS.value, True)
        queue_settings.set_auto_apply(True)
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        model = _StageManagerTreeModel()
        try:
            async with open_test_project(
                "usd/project_example/combined.usda", ext_name="lightspeed.trex.app.resources", context_name=""
            ):
                self.stage = self.context.get_stage()
                window, widget = await self.__setup_widget(SubmitAssetModifierJobActionWidgetPlugin)
                try:
                    # 1. Select the capture mesh. Build one compatible and one incompatible row.
                    self.context.get_selection().set_selected_prim_paths([mesh_path], True)
                    with window.frame, ui.HStack():
                        for path in (mesh_path, "/RootNode/Looks/mat_BC868CE5A075ABB1"):
                            prim = self.stage.GetPrimAtPath(path)
                            item = _StageManagerTreeItem(display_name=prim.GetName(), tooltip=path, data=prim)
                            if path == mesh_path:
                                proxy = _StageManagerTreeItemProxy(item)
                                model.publish_refresh_result(
                                    TreeRefreshResult(
                                        canonical_root_items=[item],
                                        root_items=[proxy],
                                        items_by_path={path: [proxy]},
                                        item_by_hash={hash(proxy): proxy},
                                        path_by_hash={hash(proxy): path},
                                        visible_items_count=1,
                                        visible_non_virtual_items_count=1,
                                        input_items_count=1,
                                        output_items_count=1,
                                    )
                                )
                                model.selection = [proxy]
                            widget.build_icon_ui(model, item, 0, False)
                    await ui_test.human_delay()
                    action, incompatible = ui_test.find_all(
                        f"{window.title}//Frame/**/Image[*].identifier=='submit_asset_modifier_job_widget_image'"
                    )

                    # 2. The icon is enabled for the mesh and disabled with its reason for the material.
                    self.assertEqual(
                        (action.widget.name, incompatible.widget.name), ("VectorSquareEdit", "VectorSquareEditDisabled")
                    )
                    self.assertIn("does not support this prim", incompatible.widget.tooltip)
                    owner = self.stage.GetPrimAtPath(mesh_path).GetParent()
                    original_child_paths = {child.GetPath() for child in owner.GetAllChildren()}
                    [(source_reference, source_layer)] = usd.get_composed_references_from_prim(owner)
                    source_url = Path(
                        Sdf.ComputeAssetPathRelativeToLayer(source_layer, source_reference.assetPath)
                    ).resolve()
                    source_extent = UsdGeom.PointBased.ComputeExtent(
                        UsdGeom.Mesh(self.stage.GetPrimAtPath(mesh_path)).GetPointsAttr().Get()
                    )

                    # 3. The non-default Scale and the stage material reach the plugin job.
                    await action.click()
                    async with asyncio.timeout(30):
                        while not (
                            graphs := [
                                snapshot
                                for snapshot in queue.get_graph_snapshots()
                                if snapshot.graph_id not in original_graph_ids
                            ]
                        ):
                            await ui_test.human_delay()
                    (graph,) = graphs
                    jobs = [queue.get_job(snapshot.job_id) for snapshot in graph.jobs]
                    (modifier,) = [job for job in jobs if isinstance(job, ScaleMeshTestJob)]
                    (prepare,) = [job for job in jobs if isinstance(job, PrepareOptimizationJob)]
                    (texture,) = [job for job in jobs if isinstance(job, TextureOptimizationJob)]
                    (mesh,) = [job for job in jobs if isinstance(job, MeshOptimizationJob)]
                    self.assertEqual(modifier.prim_paths, (mesh_path,))
                    self.assertEqual(
                        modifier.values,
                        {"scale": 2.0, "show_scale": True, "material": "/RootNode/Looks/mat_BC868CE5A075ABB1"},
                    )
                    # The Job Queue Target column shows the selected prim, not the model file that the job reads.
                    self.assertTrue(modifier.source_url)
                    self.assertEqual(
                        get_display_adapter_registry().get_adapter(modifier).get_targets(modifier), (mesh_path,)
                    )

                    # 4. The modifier job runs before the shared asset processing jobs.
                    for source, target in ((modifier, prepare), (prepare, texture), (prepare, mesh), (texture, mesh)):
                        edges = queue.get_job_details(target.job_id).connections
                        self.assertIn(
                            (source.job_id, target.job_id),
                            {(edge.source_job_id, edge.target_job_id) for edge in edges},
                        )

                    # 5. Only the mesh optimization job applies, and it replaces the mesh reference.
                    self.assertEqual(
                        {snapshot.job_id: snapshot.apply_handler_id for snapshot in graph.jobs},
                        {
                            modifier.job_id: None,
                            prepare.job_id: None,
                            texture.job_id: None,
                            mesh.job_id: AssetReplaceApplyHandler.name,
                        },
                    )

                    # 6. Every job finishes and automatic Apply settles.
                    async with asyncio.timeout(90):
                        for snapshot in graph.jobs:
                            await QueueJob(queue, graph.graph_id, snapshot.job_id).outputs()
                        await get_apply_executor().wait_idle()
                    for job in jobs:
                        snapshot = queue.get_job_snapshot(job.job_id)
                        self.assertIs(snapshot.state, JobState.DONE, snapshot.error or snapshot.state_reason)
                    # A Stage Manager submission must update the current Asset Modifiers panel's Last Run field.
                    async with asyncio.timeout(30):
                        while (
                            not (
                                last_run := ui_test.find(
                                    f"{constants.WindowNames.ASSET_MODIFIERS.value}//Frame/**/"
                                    "Label[*].identifier=='AssetModifierLastRun'"
                                )
                            )
                            or last_run.widget.text != "Scaled model: scaled.usda"
                        ):
                            await ui_test.human_delay()
                    applied = queue.get_job_snapshot(mesh.job_id)
                    self.assertIs(applied.apply_disposition, ApplyDisposition.APPLIED, applied.apply_error)

                    # 7. Apply references the processed output, never the source or the raw modifier output.
                    result = queue.get_job_outputs(mesh.job_id)[MeshOptimizationJob.OPTIMIZED_MESH]
                    output = Path(result.asset_url).resolve()
                    raw = queue.get_job_outputs(modifier.job_id)[ScaleMeshTestJob.MESH_REQUEST].source_path.resolve()
                    self.assertNotIn(output, (source_url, raw))
                    self.assertEqual(self.__remix_reference_urls(owner), [output])
                    output_stage = Usd.Stage.Open(str(output))
                    (output_mesh,) = [UsdGeom.Mesh(prim) for prim in output_stage.Traverse() if prim.IsA(UsdGeom.Mesh)]
                    output_extent = UsdGeom.PointBased.ComputeExtent(output_mesh.GetPointsAttr().Get())
                    for actual, original in zip(output_extent, source_extent, strict=True):
                        self.assertTrue(Gf.IsClose(actual, original * 2.0, 1e-4), (actual, original))

                    # 8. Revert puts the source model back on its owner, as before Apply, and leaves no reference child.
                    await asyncio.wait_for(get_apply_executor().revert(mesh.job_id), 10)
                    self.assertEqual({child.GetPath() for child in owner.GetAllChildren()}, original_child_paths)
                    [(reference, layer)] = usd.get_composed_references_from_prim(owner)
                    self.assertEqual(
                        Path(Sdf.ComputeAssetPathRelativeToLayer(layer, reference.assetPath)).resolve(), source_url
                    )
                finally:
                    AssetModifierSubmitter.cancel_pending_submissions()
                    await asyncio.wait_for(get_apply_executor().wait_idle(), 30)
                    model.clear_items()
                    await self.__destroy(window)
        finally:
            # Restore the shared state first, so a failed graph deletion cannot leak it into later tests.
            model.destroy()
            ui.Workspace.show_window(constants.WindowNames.ASSET_MODIFIERS.value, False)
            _get_asset_modifier_factory().unregister_plugins([ScaleMeshTestModifier])
            get_settings().destroy_item(AssetModifierSettings.get_modifier_key(ScaleMeshTestModifier))
            settings.set_active_modifier_name("")
            try:
                snapshots = queue.get_graph_snapshots()
                if added := [
                    snapshot.graph_id for snapshot in snapshots if snapshot.graph_id not in original_graph_ids
                ]:
                    queue.delete_graphs(added, UsageSnapshot())
            finally:
                queue_settings.set_scheduler_enabled(original_queue_settings[0])
                queue_settings.set_auto_apply(original_queue_settings[1])

    async def test_asset_modifier_output_applies_when_its_saved_project_reopens(self):
        """A modifier job that finishes while its project is closed applies once the same project reopens."""
        queue = get_job_queue()
        queue_settings = JobQueueSettings()
        original_queue_settings = (queue_settings.scheduler_enabled, queue_settings.auto_apply)
        original_graph_ids = {snapshot.graph_id for snapshot in queue.get_graph_snapshots()}
        settings = AssetModifierSettings()
        _get_asset_modifier_factory().register_plugins([ScaleMeshTestModifier])
        settings.set_active_modifier_name(ScaleMeshTestModifier.name)
        queue_settings.set_scheduler_enabled(False)
        queue_settings.set_auto_apply(True)
        mesh_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh"
        try:
            async with open_test_project(
                "usd/project_example/combined.usda", ext_name="lightspeed.trex.app.resources", context_name=""
            ) as project:
                # 1. Queue the modifier for the capture mesh of the saved project while the scheduler is stopped.
                graphs, skipped = await AssetModifiersCore("").prepare_submission([mesh_path])
                self.assertEqual(skipped, {})
                queue.submit_graphs(graphs)
                (graph,) = graphs
                (mesh,) = [job for job in graph.jobs if isinstance(job, MeshOptimizationJob)]

                # 2. Close the project, then let every job finish. Apply has no project, so it stays pending.
                await self.context.close_stage_async()
                queue_settings.set_scheduler_enabled(True)
                async with asyncio.timeout(90):
                    for job in graph.jobs:
                        await QueueJob(queue, graph.graph_id, job.job_id).outputs()
                    await get_apply_executor().wait_idle()
                pending = queue.get_job_snapshot(mesh.job_id)
                self.assertIs(pending.apply_disposition, ApplyDisposition.PENDING, pending.apply_error)

                # 3. Reopening the same project applies the processed output with no user action.
                await self.context.open_stage_async(project.path)
                async with asyncio.timeout(30):
                    while queue.get_job_snapshot(mesh.job_id).apply_disposition is ApplyDisposition.PENDING:
                        await ui_test.human_delay()
                    await get_apply_executor().wait_idle()
                applied = queue.get_job_snapshot(mesh.job_id)
                self.assertIs(applied.apply_disposition, ApplyDisposition.APPLIED, applied.apply_error)
                result = queue.get_job_outputs(mesh.job_id)[MeshOptimizationJob.OPTIMIZED_MESH]
                # Replace removed the source model, so its mesh child no longer exists. Read the owner directly.
                owner = self.context.get_stage().GetPrimAtPath(str(Sdf.Path(mesh_path).GetParentPath()))
                self.assertEqual(self.__remix_reference_urls(owner), [Path(result.asset_url).resolve()])
        finally:
            _get_asset_modifier_factory().unregister_plugins([ScaleMeshTestModifier])
            settings.set_active_modifier_name("")
            try:
                await asyncio.wait_for(get_apply_executor().wait_idle(), 30)
                if added := [
                    snapshot.graph_id
                    for snapshot in queue.get_graph_snapshots()
                    if snapshot.graph_id not in original_graph_ids
                ]:
                    queue.delete_graphs(added, UsageSnapshot())
            finally:
                queue_settings.set_scheduler_enabled(original_queue_settings[0])
                queue_settings.set_auto_apply(original_queue_settings[1])

    @staticmethod
    def __remix_reference_urls(owner: Usd.Prim) -> list[Path]:
        """Return the model files referenced by the owner's Remix reference children."""
        return [
            Path(Sdf.ComputeAssetPathRelativeToLayer(layer, reference.assetPath)).resolve()
            for child in owner.GetChildren()
            if child.GetAttribute(constants.IS_REMIX_REF_ATTR).Get() is True
            for reference, layer in usd.get_composed_references_from_prim(child)
        ]

    async def test_prim_is_from_capture_or_mod(self):
        # Set up the test
        await self.__create_project(create_symlinks=False)
        _window, _widget = await self.__setup_widget(widget_plugin_type=_IsCaptureStateWidgetPlugin)

        # Find and open the capture layer
        expected_capture_file = Path(self.temp_dir.name) / "rtx-remix" / "captures" / "capture.usda"
        capture_layer = Sdf.Layer.FindOrOpen(str(expected_capture_file))
        self.stage = Usd.Stage.Open(capture_layer)

        # Create sample data
        light_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_one/SphereLight")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=light_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, 1, True)
        await ui_test.human_delay(5)

        # Ensure the UI correlates with capture layer data
        capture_state_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='capture_state_widget_image'"
        )
        self.assertIsNotNone(capture_state_widget_image)
        self.assertEqual(capture_state_widget_image.widget.name, "Capture")
        self.assertEqual(capture_state_widget_image.widget.tooltip, "The prim originates from a capture layer.")

        # Find and open the mod layer
        expected_mod_file = Path(self.temp_dir.name) / "rtx-remix" / "mods" / "ExistingMod" / "mod.usda"
        mod_layer = Sdf.Layer.FindOrOpen(str(expected_mod_file))
        self.stage = Usd.Stage.Open(mod_layer)

        # Create sample data
        light_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_two/SphereLight")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=light_prim)

        # Build the widget icon with the mod layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, 1, True)
        await ui_test.human_delay(5)

        # Ensure the UI correlates with mod layer data
        window_widgets = ui_test.find_all(f"{_window.title}//Frame/capture_state_widget_image")
        capture_state_widget_image = window_widgets[0]
        self.assertIsNotNone(capture_state_widget_image)
        self.assertEqual(capture_state_widget_image.widget.name, "Collection")
        self.assertEqual(capture_state_widget_image.widget.tooltip, "The prim originates from a mod layer.")

        await self.__destroy(_window)

    async def test_focus_icon_click_requests_framing_and_presentation_reflects_enabled_state(self):
        # Set up the test
        await self.__create_project(create_symlinks=False)
        _window, _widget = await self.__setup_widget(widget_plugin_type=_FocusInViewportActionWidgetPlugin)

        # Find and open the capture layer
        expected_capture_file = Path(self.temp_dir.name) / "rtx-remix" / "captures" / "capture.usda"
        capture_layer = Sdf.Layer.FindOrOpen(str(expected_capture_file))
        self.stage = Usd.Stage.Open(capture_layer)

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for a light
        light_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_one/SphereLight")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=light_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            model = _StageManagerTreeModel()
            proxy = _StageManagerTreeItemProxy(item)
            model.publish_refresh_result(
                TreeRefreshResult(
                    canonical_root_items=[item],
                    root_items=[proxy],
                    items_by_path={str(light_prim.GetPath()): [proxy]},
                    item_by_hash={hash(proxy): proxy},
                    path_by_hash={hash(proxy): str(light_prim.GetPath())},
                    visible_items_count=1,
                    visible_non_virtual_items_count=1,
                    input_items_count=1,
                    output_items_count=1,
                )
            )
            _widget.build_icon_ui(model, item, level=4, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is enabled since it is a light
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertTrue(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "Frame")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_ENABLED,
        )

        with patch.object(_get_event_manager_instance(), "call_global_custom_event") as mock_call_event:
            await focus_in_viewport_widget_image.click()
            await ui_test.human_delay()

        mock_call_event.assert_called_once_with(
            constants.GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value,
            ["/RootNode/meshes/mesh_one/SphereLight"],
            "",
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for a mesh
        mesh_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_one")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=mesh_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=3, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is enabled since it is a mesh
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertTrue(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "Frame")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_ENABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for an instance
        instance_prim = self.stage.GetPrimAtPath("/RootNode/instances/inst_4381216431E468DC_1/mesh")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=instance_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=4, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is enabled since it is an instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertTrue(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "Frame")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_ENABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for a parent mesh prim
        parent_mesh_prim = self.stage.GetPrimAtPath("/RootNode/meshes")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=parent_mesh_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=2, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is disabled
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for the RootNode
        root_node_prim = self.stage.GetPrimAtPath("/RootNode")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=root_node_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=1, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is disabled
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for a material prim
        material_prim = self.stage.GetPrimAtPath("/RootNode/Looks/mat_7546356AB6B4A5D2/Shader")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=material_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=3, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is disabled since it is not a light, mesh, or instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Create sample data for a "other" prim
        other_prim = self.stage.GetPrimAtPath("/RootNode/Other/some_random_prim")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=other_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=3, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is disabled since it is not a light, mesh, or instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # Ensure the widget icon is disabled since it is not a light, mesh, or instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
        # Find and open the project layer
        project_layer = Sdf.Layer.FindOrOpen(str(self.project_path))
        self.stage = Usd.Stage.Open(project_layer)

        # Create sample data for a waypoint prim
        waypoint_prim = self.stage.GetPrimAtPath("/Viewport_Waypoints/Waypoint_01")
        item = _StageManagerTreeItem(display_name="sample_item", tooltip="foobar", data=waypoint_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_StageManagerTreeModel(), item, level=2, expanded=True)
        await ui_test.human_delay(5)

        # Ensure the widget icon is disabled since it is not a light, mesh, or instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        # Ensure the widget icon is disabled since it is not a light, mesh, or instance
        focus_in_viewport_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='focus_in_viewport_widget_image'"
        )
        self.assertIsNotNone(focus_in_viewport_widget_image)
        self.assertFalse(focus_in_viewport_widget_image.widget.enabled)
        self.assertEqual(focus_in_viewport_widget_image.widget.name, "FrameDisabled")
        self.assertEqual(
            focus_in_viewport_widget_image.widget.tooltip,
            TestStageManagerPluginWidget.FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED,
        )

        await self.__destroy(_window)

    async def test_prim_category_visible(self):
        # Set up the test
        await self.__create_project(create_symlinks=False)
        _window, _widget = await self.__setup_widget(widget_plugin_type=_IsCategoryHiddenStateWidgetPlugin)

        # Find and open the capture layer and adding attr for for check
        expected_capture_file = Path(self.temp_dir.name) / "rtx-remix" / "captures" / "capture.usda"
        capture_layer = Sdf.Layer.FindOrOpen(str(expected_capture_file))
        self.stage = Usd.Stage.Open(capture_layer)

        # Create sample data
        light_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_one/SphereLight")
        omni.kit.commands.execute(
            "CreateUsdAttribute",
            prim=light_prim,
            attr_name="remix_category:particle",
            attr_value=True,
            attr_type=Sdf.ValueTypeNames.Bool,
        )
        item = _CategoryGroupsItem(display_name="Particle", tooltip="foobar", data=light_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_CategoryGroupsModel(), item, 1, True)
        await ui_test.human_delay(5)

        # Ensure the UI correlates with capture layer data
        category_state_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='category_state_widget_image'"
        )
        self.assertIsNotNone(category_state_widget_image)
        self.assertEqual(category_state_widget_image.widget.name, "CategoriesShown")
        self.assertEqual(
            category_state_widget_image.widget.tooltip,
            "The prim's visibility is not affected by the assigned categories",
        )

        await self.__destroy(_window)

    async def test_prim_category_hidden(self):
        # Set up the test
        await self.__create_project(create_symlinks=False)
        _window, _widget = await self.__setup_widget(widget_plugin_type=_IsCategoryHiddenStateWidgetPlugin)

        # Find and open the capture layer
        expected_capture_file = Path(self.temp_dir.name) / "rtx-remix" / "captures" / "capture.usda"
        capture_layer = Sdf.Layer.FindOrOpen(str(expected_capture_file))
        self.stage = Usd.Stage.Open(capture_layer)

        # Create sample data and adding attr for check
        light_prim = self.stage.GetPrimAtPath("/RootNode/meshes/mesh_one/SphereLight")
        omni.kit.commands.execute(
            "CreateUsdAttribute",
            prim=light_prim,
            attr_name="remix_category:hidden",
            attr_value=True,
            attr_type=Sdf.ValueTypeNames.Bool,
        )
        item = _CategoryGroupsItem(display_name="Hidden", tooltip="foobar", data=light_prim)

        # Build the widget icon with the capture layer sample data
        with _window.frame:
            _widget.build_icon_ui(_CategoryGroupsModel(), item, 1, True)
        await ui_test.human_delay(5)

        # Ensure the icon indicates that the prim isn't visible
        category_state_widget_image = ui_test.find(
            f"{_window.title}//Frame/Image[*].identifier=='category_state_widget_image'"
        )
        self.assertIsNotNone(category_state_widget_image)
        self.assertEqual(category_state_widget_image.widget.name, "CategoriesHidden")
        self.assertEqual(
            category_state_widget_image.widget.tooltip,
            "The prim is not visible because the following category is not rendered in the viewport: \n- Hidden",
        )

        await self.__destroy(_window)
