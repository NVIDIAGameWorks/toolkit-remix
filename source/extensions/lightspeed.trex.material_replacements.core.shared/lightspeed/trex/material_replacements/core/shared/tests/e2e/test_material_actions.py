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

__all__ = ["TestMaterialActions"]

from lightspeed.common import constants
from lightspeed.trex.material_replacements.core.shared import MaterialReplacementsCore
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.kit.undo import clear_stack, get_undo_stack, undo
from omni.usd import get_context
from pxr import Sdf, Usd, UsdShade

_TEST_PROJECT = "usd/project_example/combined.usda"
_MOD_LAYER = "replacements.usda"
# The capture's material, which the capture binds every asset with.
_CAPTURE_MATERIAL = "/RootNode/Looks/mat_BC868CE5A075ABB1"
# A placement of an asset only the capture holds.
_CAPTURED_PLACEMENT = "/RootNode/instances/inst_0AB745B8BEE1F16B_0"
# A cube of an asset the mod replaced, bound to a material of the cube's file, and the same cube in a placement.
_CUBE = "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"
_PLACED_CUBE = _CUBE.replace("/meshes/mesh_BAC90CAA733B0859", "/instances/inst_BAC90CAA733B0859_0")


class TestMaterialActions(AsyncTestCase):
    """The material panel's actions, run by the material replacements core on a copy of a project."""

    async def setUp(self):
        """Run the actions in the default context, where each test opens its project copy."""
        self.context = get_context("")
        self.core = MaterialReplacementsCore("")

    async def tearDown(self):
        """Clear the undo history the actions leave and release the core."""
        clear_stack()
        self.core.destroy()
        self.core = None

    async def test_create_then_remove_material_override_on_a_placed_cube_changes_its_asset_cube(self):
        """Both override actions on a placement change the asset's cube, each in one undo step."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            self._use_mod_layer()
            cube = stage.GetPrimAtPath(_CUBE)
            original = self._bound_material(cube)
            steps = self._count_undo_steps()

            # The menu's Create Material Override (Translucent) on the placed cube.
            self.core.create_material_overrides(constants.SHADER_NAME_TRANSLUCENT, [stage.GetPrimAtPath(_PLACED_CUBE)])

            # The asset's cube gets its own translucent material, in one undo step.
            override = self._bound_material(cube)
            self.assertEqual(Sdf.Path(_CUBE), override.GetParentPath())
            shader = UsdShade.Shader(stage.GetPrimAtPath(override.AppendChild("Shader")))
            self.assertEqual("AperturePBR_Translucent", shader.GetSourceAssetSubIdentifier("mdl"))
            self.assertEqual(steps + 1, self._count_undo_steps())

            # The menu's Remove Material Override deletes it and gives the cube its file's material back.
            self.core.remove_material_overrides([stage.GetPrimAtPath(_PLACED_CUBE)])

            self.assertFalse(stage.GetPrimAtPath(override).IsValid())
            self.assertEqual(original, self._bound_material(cube))
            self.assertEqual(steps + 2, self._count_undo_steps())

    async def test_convert_materials_on_a_captured_placement_converts_the_shared_material(self):
        """A captured placement, its material or its shader each convert the shared material in one undo step."""
        for path in (_CAPTURED_PLACEMENT, _CAPTURE_MATERIAL, f"{_CAPTURE_MATERIAL}/Shader"):
            with self.subTest(path=path):
                async with open_test_project(_TEST_PROJECT, context_name=""):
                    stage = self.context.get_stage()
                    mod = self._use_mod_layer()
                    before = mod.ExportToString()
                    steps = self._count_undo_steps()

                    # The menu converts the captured object's material, or the selected material or shader itself.
                    self.core.convert_materials(constants.SHADER_NAME_TRANSLUCENT, [stage.GetPrimAtPath(path)])

                    shader = UsdShade.Shader(stage.GetPrimAtPath(f"{_CAPTURE_MATERIAL}/Shader"))
                    self.assertEqual("AperturePBR_Translucent", shader.GetSourceAssetSubIdentifier("mdl"))
                    # One Undo restores the complete shared material opinion.
                    self.assertEqual(steps + 1, self._count_undo_steps())
                    undo()
                    self.assertEqual(before, mod.ExportToString())

    def _use_mod_layer(self) -> Sdf.Layer:
        """Make the mod layer the edit target and return it."""
        stage = self.context.get_stage()
        mod = Sdf.Layer.FindOrOpen(stage.GetRootLayer().ComputeAbsolutePath(_MOD_LAYER))
        stage.SetEditTarget(Usd.EditTarget(mod))
        return mod

    @staticmethod
    def _bound_material(prim: Usd.Prim) -> Sdf.Path:
        """Get the path of the material a prim renders with."""
        material, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
        return material.GetPath()

    @staticmethod
    def _count_undo_steps() -> int:
        """Count the steps Undo can take back: Kit's undo stack holds a group and each command in it as entries."""
        return sum(1 for entry in get_undo_stack() if entry.level == 0)
