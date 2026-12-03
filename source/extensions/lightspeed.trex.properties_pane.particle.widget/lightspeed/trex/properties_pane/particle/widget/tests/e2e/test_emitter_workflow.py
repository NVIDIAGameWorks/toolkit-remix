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

import asyncio

import omni.kit.test
import omni.kit.undo
import omni.ui as ui
import omni.usd
from carb.input import KEYBOARD_MODIFIER_FLAG_CONTROL, KeyboardInput
from lightspeed.common.constants import PARTICLE_SCHEMA_NAME
from lightspeed.trex.properties_pane.particle.widget import ParticleSystemPropertyWidget
from lightspeed.trex.properties_pane.particle.widget.particle_lookup_table import get_particle_lookup_table
from omni.kit import ui_test
from pxr import UsdGeom, UsdShade

__all__ = ["TestEmitterWorkflow"]

_CREATE_MESH_EMITTER_BUTTON = "create_mesh_emitter_button"
_CREATE_MATERIAL_EMITTER_BUTTON = "create_material_emitter_button"
_PARTICLE_GRAVITY_ATTRIBUTE = "primvars:particle:gravityForce"


class TestEmitterWorkflow(omni.kit.test.AsyncTestCase):
    """Exercise emitter creation through real buttons and native USD commands."""

    async def setUp(self):
        """Open an isolated stage for each emitter authoring workflow."""
        self._window = None
        self._widget = None
        self._refresh_subscription = None
        self._field_edit_subscription = None
        self._refresh_done = asyncio.Event()
        self._context = omni.usd.get_context("")
        await self._context.new_stage_async()
        self._stage = self._context.get_stage()
        self._mesh = UsdGeom.Mesh.Define(self._stage, "/EmitterMesh").GetPrim()
        self._material = UsdShade.Material.Define(self._stage, "/EmitterMaterial")

    async def tearDown(self):
        """Destroy owned UI before closing its stage."""
        self._refresh_subscription = None
        self._field_edit_subscription = None
        if self._widget is not None:
            self._widget.destroy()
            self._widget = None
        if self._window is not None:
            self._window.destroy()
            self._window = None
        await self._context.close_stage_async()
        self._context = None
        self._stage = None

    async def _show_particle_controls(
        self, *, paths: list[str] | None = None, valid_target_paths: list[str] | None = None
    ) -> None:
        """Display the particle panel through its public refresh entry point.

        Args:
            paths: Current raw or resolved emitter selections.
            valid_target_paths: Explicit creation targets supplied by the owner.
        """
        self._window = ui.Window("Particle Emitter Workflow", width=700, height=600)
        with self._window.frame:
            self._widget = ParticleSystemPropertyWidget(context_name="")
            self._widget.show(True)
        self._refresh_subscription = self._widget.subscribe_refresh_done(self._refresh_done.set)
        self._refresh_done.clear()
        self._widget.refresh(paths=paths or [], valid_target_paths=valid_target_paths)
        await asyncio.wait_for(self._refresh_done.wait(), timeout=5)
        await ui_test.human_delay()

    def _create_referenced_instance(self):
        """Create a Remix mesh reference with a material inside its referenced namespace.

        Returns:
            Canonical mesh and material, then their composed instance counterparts.
        """
        prototype = UsdGeom.Xform.Define(self._stage, "/RootNode/meshes/mesh_AAAAAAAAAAAAAAAA").GetPrim()
        mesh = UsdGeom.Mesh.Define(self._stage, prototype.GetPath().AppendChild("mesh")).GetPrim()
        material = UsdShade.Material.Define(self._stage, prototype.GetPath().AppendPath("Looks/Material"))
        UsdShade.MaterialBindingAPI.Apply(mesh).Bind(material)
        instance = UsdGeom.Xform.Define(self._stage, "/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0").GetPrim()
        instance.GetReferences().AddInternalReference(prototype.GetPath())
        return (
            mesh,
            material.GetPrim(),
            self._stage.GetPrimAtPath(instance.GetPath().AppendChild("mesh")),
            self._stage.GetPrimAtPath(instance.GetPath().AppendPath("Looks/Material")),
        )

    async def _wait_for_gravity_field(self, attribute_path: str):
        """Find the rendered gravity value field after expanding its property group.

        Args:
            attribute_path: Canonical gravity property represented by the field.

        Returns:
            UI reference to the visible gravity drag field.
        """
        for _ in range(120):
            for widget_type in ("FloatBoundedDrag", "FloatDrag"):
                for field in ui_test.find_all(f"{self._window.title}//Frame/**/{widget_type}[*]"):
                    if (
                        attribute_path in field.widget.identifier.split(",")
                        and field.widget.visible
                        and field.widget.computed_height > 0
                    ):
                        return field
            await ui_test.human_delay(1)
        self.fail(f"Expected a rendered gravity field for {attribute_path}")
        raise AssertionError("unreachable")

    async def _click_creation_button(self, identifier: str) -> None:
        """Wait for the particle model produced by a creation-button click.

        Args:
            identifier: Stable identifier of the creation action.
        """
        self._refresh_done.clear()
        await self._find_button(identifier).click()
        await asyncio.wait_for(self._refresh_done.wait(), timeout=5)
        await ui_test.human_delay()

    def _find_button(self, identifier: str):
        """Find an emitter action in the owned test window.

        Args:
            identifier: Stable identifier of the requested action.

        Returns:
            UI test reference to the action button.
        """
        button = ui_test.find(f"{self._window.title}//Frame/**/Button[*].identifier=='{identifier}'")
        self.assertIsNotNone(button)
        return button

    async def test_create_material_emitter_bound_shared_meshes_authors_material_and_supports_undo(self):
        """Create one shared material emitter without adding mesh particle systems."""
        # Select two meshes sharing one material so material creation has one authoring target.
        second_mesh = UsdGeom.Mesh.Define(self._stage, "/SecondEmitterMesh").GetPrim()
        for mesh in (self._mesh, second_mesh):
            UsdShade.MaterialBindingAPI.Apply(mesh).Bind(self._material)
        await self._show_particle_controls(valid_target_paths=[str(self._mesh.GetPath()), str(second_mesh.GetPath())])
        material_button = self._find_button(_CREATE_MATERIAL_EMITTER_BUTTON)
        self.assertTrue(material_button.widget.enabled)

        # Create the shared emitter and verify both meshes remain free of mesh particle systems.
        await self._click_creation_button(_CREATE_MATERIAL_EMITTER_BUTTON)

        material_prim = self._material.GetPrim()
        self.assertTrue(material_prim.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(second_mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertEqual(self._widget.property_model.prim_paths, [material_prim.GetPath()])
        # Undo and redo must remove and restore the shared material definition together.
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)
        self.assertFalse(material_prim.HasAPI(PARTICLE_SCHEMA_NAME))
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)
        self.assertTrue(material_prim.HasAPI(PARTICLE_SCHEMA_NAME))

    async def test_create_mesh_emitters_multi_selection_undoes_as_one_action(self):
        """Create mesh emitters independently of their shared material."""
        # Select two meshes with a common material to distinguish mesh and material authoring.
        second_mesh = UsdGeom.Mesh.Define(self._stage, "/SecondEmitterMesh").GetPrim()
        for mesh in (self._mesh, second_mesh):
            UsdShade.MaterialBindingAPI.Apply(mesh).Bind(self._material)
        await self._show_particle_controls(valid_target_paths=[str(self._mesh.GetPath()), str(second_mesh.GetPath())])

        # Mesh creation must author both meshes while leaving the shared material unchanged.
        await self._click_creation_button(_CREATE_MESH_EMITTER_BUTTON)

        self.assertTrue(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertTrue(second_mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(self._material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
        # One undo and redo must act on both newly created mesh emitters.
        omni.kit.undo.undo()
        await ui_test.human_delay(human_delay_speed=3)
        self.assertFalse(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(second_mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        omni.kit.undo.redo()
        await ui_test.human_delay(human_delay_speed=3)
        self.assertTrue(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertTrue(second_mesh.HasAPI(PARTICLE_SCHEMA_NAME))

    async def test_direct_material_selection_disables_mesh_creation_and_creates_material_emitter(self):
        """Keep direct material authoring independent of mesh creation."""
        # Selecting a material must offer material creation and disable the mesh action.
        await self._show_particle_controls(valid_target_paths=[str(self._material.GetPath())])
        self.assertFalse(self._find_button(_CREATE_MESH_EMITTER_BUTTON).widget.enabled)

        # Create on the selected material and verify the unrelated mesh is unchanged.
        await self._click_creation_button(_CREATE_MATERIAL_EMITTER_BUTTON)

        self.assertTrue(self._material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))

    async def test_unbound_mesh_disables_material_creation_and_creates_mesh_emitter(self):
        """Keep an unbound mesh usable without inventing a material target."""
        # An unbound mesh must disable material creation while keeping mesh creation available.
        await self._show_particle_controls(valid_target_paths=[str(self._mesh.GetPath())])
        self.assertFalse(self._find_button(_CREATE_MATERIAL_EMITTER_BUTTON).widget.enabled)

        # Create the mesh emitter without authoring a particle system on an unrelated material.
        await self._click_creation_button(_CREATE_MESH_EMITTER_BUTTON)

        self.assertTrue(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(self._material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))

    async def test_material_creation_from_wrapper_ignores_inactive_mesh(self):
        """Create an emitter only on the material of active geometry in a Remix wrapper."""
        # Place active and disabled meshes in one wrapper, each with its own material.
        wrapper = UsdGeom.Xform.Define(self._stage, "/RootNode/meshes/mesh_0000000000000001").GetPrim()
        active_mesh = UsdGeom.Mesh.Define(self._stage, wrapper.GetPath().AppendChild("mesh")).GetPrim()
        inactive_mesh = UsdGeom.Mesh.Define(self._stage, wrapper.GetPath().AppendChild("disabled")).GetPrim()
        inactive_material = UsdShade.Material.Define(self._stage, "/InactiveMaterial")
        UsdShade.MaterialBindingAPI.Apply(active_mesh).Bind(self._material)
        UsdShade.MaterialBindingAPI.Apply(inactive_mesh).Bind(inactive_material)
        inactive_mesh.SetActive(False)
        await self._show_particle_controls(valid_target_paths=[str(wrapper.GetPath())])

        # Wrapper-based material creation must ignore the disabled mesh and its material.
        await self._click_creation_button(_CREATE_MATERIAL_EMITTER_BUTTON)

        self.assertTrue(self._material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(inactive_material.GetPrim().HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(active_mesh.HasAPI(PARTICLE_SCHEMA_NAME))

    async def test_refresh_instance_local_mesh_schema_creates_prototype_emitter(self):
        """Offer canonical mesh creation when public refresh receives an unsupported local instance schema."""
        # Keep an instance-local particle definition to prove public refresh never turns it into an edit target.
        prototype, _material, instance, _instance_material = self._create_referenced_instance()
        self.assertTrue(instance.ApplyAPI(PARTICLE_SCHEMA_NAME))
        instance.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Set(3.0)
        instance_schemas = self._stage.GetRootLayer().GetPrimAtPath(instance.GetPath()).GetInfo("apiSchemas")

        # An owner passing only raw emitter paths must still receive the supported prototype creation action.
        await self._show_particle_controls(paths=[str(instance.GetPath())])
        self.assertEqual(self._widget.property_model.prim_paths, [])
        self.assertTrue(self._find_button(_CREATE_MESH_EMITTER_BUTTON).widget.enabled)
        await self._click_creation_button(_CREATE_MESH_EMITTER_BUTTON)

        # Creation must populate the canonical model without changing the ignored local definition.
        self.assertTrue(prototype.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertEqual(self._widget.property_model.prim_paths, [prototype.GetPath()])
        self.assertEqual(instance.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get(), 3.0)
        self.assertEqual(
            self._stage.GetRootLayer().GetPrimAtPath(instance.GetPath()).GetInfo("apiSchemas"), instance_schemas
        )

    async def test_refresh_instance_local_material_schema_creates_and_edits_canonical_emitter(self):
        """Keep public-refresh material creation and edits on the canonical referenced material."""
        # The canonical material starts unconfigured while its composed instance has an unsupported local definition.
        _mesh, material, _instance_mesh, instance_material = self._create_referenced_instance()
        self.assertTrue(instance_material.ApplyAPI(PARTICLE_SCHEMA_NAME))
        instance_material.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Set(3.0)
        instance_schemas = self._stage.GetRootLayer().GetPrimAtPath(instance_material.GetPath()).GetInfo("apiSchemas")

        # Public refresh must offer canonical material creation rather than displaying local instance properties.
        await self._show_particle_controls(paths=[str(instance_material.GetPath())])
        self.assertEqual(self._widget.property_model.prim_paths, [])
        self.assertFalse(self._find_button(_CREATE_MESH_EMITTER_BUTTON).widget.enabled)
        self.assertTrue(self._find_button(_CREATE_MATERIAL_EMITTER_BUTTON).widget.enabled)
        await self._click_creation_button(_CREATE_MATERIAL_EMITTER_BUTTON)
        self.assertTrue(material.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertEqual(self._widget.property_model.prim_paths, [material.GetPath()])

        # Edit the canonical gravity control and wait for its USD value before checking the local opinions.
        group_name = get_particle_lookup_table()[_PARTICLE_GRAVITY_ATTRIBUTE]["group"]
        await ui_test.find(f"{self._window.title}//Frame/**/Label[*].text=='{group_name}'").click()
        await ui_test.human_delay()
        field = await self._wait_for_gravity_field(str(material.GetPath().AppendProperty(_PARTICLE_GRAVITY_ATTRIBUTE)))
        field.widget.scroll_here_y(0.5)
        positions = []
        for _ in range(60):
            await ui_test.human_delay(1)
            positions.append(field.center)
            if len(positions) >= 3 and positions[-1] == positions[-2] == positions[-3]:
                break
        else:
            self.fail("Expected the canonical gravity field to stop moving before editing")
        self.assertGreater(field.widget.computed_width, 0)
        frame = self._window.frame
        self.assertTrue(
            frame.screen_position_x <= field.center.x <= frame.screen_position_x + frame.computed_width
            and frame.screen_position_y <= field.center.y <= frame.screen_position_y + frame.computed_height
            and 0 <= field.center.x <= ui.Workspace.get_main_window_width()
            and 0 <= field.center.y <= ui.Workspace.get_main_window_height(),
            "Expected the gravity field to be inside the rendered window before editing",
        )
        edit_started = asyncio.Event()
        self._field_edit_subscription = field.widget.model.subscribe_begin_edit_fn(lambda _model: edit_started.set())
        # Focus the drag field, then Ctrl-click to open its native text editor before replacing the value.
        await field.click()
        edit_started.clear()
        async with ui_test.KeyDownScope(KeyboardInput.LEFT_CONTROL):
            await field.click()
        await asyncio.wait_for(edit_started.wait(), timeout=5)
        await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
        await ui_test.emulate_keyboard_press(KeyboardInput.BACKSPACE)
        await ui_test.emulate_char_press("12.5")
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        for _ in range(120):
            if material.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get() == 12.5:
                break
            await ui_test.human_delay(1)
        self.assertEqual(material.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get(), 12.5)
        self.assertEqual(instance_material.GetAttribute(_PARTICLE_GRAVITY_ATTRIBUTE).Get(), 3.0)
        self.assertEqual(
            self._stage.GetRootLayer().GetPrimAtPath(instance_material.GetPath()).GetInfo("apiSchemas"),
            instance_schemas,
        )

    async def test_refresh_new_selection_replaces_instance_creation_fallback(self):
        """Discard an earlier raw instance selection before creating on a newly selected mesh."""
        # Prime the standalone widget with an instance whose canonical prototype still needs an emitter.
        prototype, _material, instance, _instance_material = self._create_referenced_instance()
        self.assertTrue(instance.ApplyAPI(PARTICLE_SCHEMA_NAME))
        await self._show_particle_controls(paths=[str(instance.GetPath())])
        self.assertTrue(self._find_button(_CREATE_MESH_EMITTER_BUTTON).widget.enabled)

        # Replace the complete raw selection through the same public entry point before clicking creation.
        self._refresh_done.clear()
        self._widget.refresh(paths=[str(self._mesh.GetPath())])
        await asyncio.wait_for(self._refresh_done.wait(), timeout=5)
        await ui_test.human_delay()
        await self._click_creation_button(_CREATE_MESH_EMITTER_BUTTON)

        # Only the current mesh may receive a particle definition; the earlier prototype stays unchanged.
        self.assertTrue(self._mesh.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertFalse(prototype.HasAPI(PARTICLE_SCHEMA_NAME))
        self.assertEqual(self._widget.property_model.prim_paths, [self._mesh.GetPath()])
