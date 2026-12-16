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

__all__ = ["TestToolMaterialCoreE2E"]

import omni.kit.undo
from lightspeed.common.constants import MATERIAL_OVERRIDE_PATH, MATERIAL_RELATIONSHIP, SHADER_NAME_OPAQUE
from lightspeed.tool.material.core import ToolMaterialCore
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.usd import get_context
from pxr import Sdf, Usd, UsdShade

# The StageCraft context, where the material panel works.
_CONTEXT_NAME = ""
_TEST_PROJECT = "usd/project_example/combined.usda"
_MOD_LAYER = "replacements.usda"
# A part of a replaced asset, a material of its file, an Xform with no binding of its own, and a cube below it.
_PART = "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da"
_CUBE_MATERIAL = f"{_PART}/XForms/Looks/CubeMaterial"
_ROOT = f"{_PART}/XForms/Root"
_CUBE = f"{_ROOT}/Cube"
# A mesh of the mod outside the part.
_OUTSIDE = "/RootNode/meshes/transfer_workflow_material_mesh/mesh"


class TestToolMaterialCoreE2E(AsyncTestCase):
    """The material tools the material panel uses, on a copy of a project."""

    async def tearDown(self):
        """Clear the undo history that the material commands of a test filled."""
        omni.kit.undo.clear_stack()

    async def test_remove_material_override_deletes_only_the_prims_own_override(self):
        """Removing a cube's own override keeps the stronger override of its part, which the cube renders with."""
        async with open_test_project(_TEST_PROJECT, context_name=_CONTEXT_NAME):
            stage, mod = self._use_mod_layer()
            part_override = self._create_override(stage, _PART)
            cube_override = self._create_override(stage, _CUBE)
            cube = stage.GetPrimAtPath(_CUBE)
            # The part's override is bound stronger than descendants, so the cube renders with it.
            self.assertEqual(part_override, self._bound_material(cube))

            # Remove Material Override on the cube.
            self.assertTrue(ToolMaterialCore.remove_material_override(_CONTEXT_NAME, cube))

            # Nothing else binds the cube's override, so it is deleted with the cube's binding in the mod; the part's
            # override stays, and the cube renders with it.
            self.assertFalse(stage.GetPrimAtPath(cube_override).IsValid())
            self.assertIsNone(mod.GetPropertyAtPath(cube.GetPath().AppendProperty(MATERIAL_RELATIONSHIP)))
            self.assertTrue(stage.GetPrimAtPath(part_override).IsValid())
            self.assertEqual(part_override, self._bound_material(cube))

    async def test_remove_material_override_without_a_child_material_deletes_no_prim(self):
        """A prim with no binding of its own is left as is; a binding to anything but a child material is cleared."""
        async with open_test_project(_TEST_PROJECT, context_name=_CONTEXT_NAME):
            stage, mod = self._use_mod_layer()
            part_override = self._create_override(stage, _PART)
            root = stage.GetPrimAtPath(_ROOT)
            binding = root.GetPath().AppendProperty(MATERIAL_RELATIONSHIP)

            # Root only inherits the part's override, so there is nothing to remove.
            self.assertFalse(ToolMaterialCore.remove_material_override(_CONTEXT_NAME, root))
            part_binding = stage.GetPrimAtPath(_PART).GetRelationship(MATERIAL_RELATIONSHIP)
            self.assertEqual([part_override], part_binding.GetTargets())
            self.assertTrue(stage.GetPrimAtPath(part_override).IsValid())

            # A child the mod defines can be deleted, unlike a prim of the referenced file. A stale binding can name a
            # child that does not exist.
            child_mesh = str(stage.DefinePrim(f"{_ROOT}/ModMesh", "Mesh").GetPath())
            for title, target, exists in (
                ("material outside the prim", _CUBE_MATERIAL, True),
                ("child mesh", child_mesh, True),
                ("missing child", f"{_ROOT}/Looks", False),
            ):
                with self.subTest(title):
                    root.CreateRelationship(MATERIAL_RELATIONSHIP).SetTargets([Sdf.Path(target)])

                    self.assertTrue(ToolMaterialCore.remove_material_override(_CONTEXT_NAME, root))

                    # The binding is cleared, and the prim it targeted, if any, stays.
                    self.assertIsNone(mod.GetPropertyAtPath(binding))
                    self.assertEqual(exists, stage.GetPrimAtPath(target).IsValid())

    async def test_remove_material_override_keeps_an_override_another_prim_binds(self):
        """A cube's own override that a mesh outside its part also binds stays when the cube's binding is removed."""
        for part_has_override in (True, False):
            with self.subTest(part_has_override=part_has_override):
                async with open_test_project(_TEST_PROJECT, context_name=_CONTEXT_NAME):
                    stage, mod = self._use_mod_layer()
                    part_override = self._create_override(stage, _PART) if part_has_override else None
                    cube_override = self._create_override(stage, _CUBE)
                    cube = stage.GetPrimAtPath(_CUBE)
                    # A mesh outside the part binds the cube's override too.
                    outside = stage.GetPrimAtPath(_OUTSIDE)
                    outside.GetRelationship(MATERIAL_RELATIONSHIP).SetTargets([cube_override])

                    # Remove Material Override on the cube.
                    self.assertTrue(ToolMaterialCore.remove_material_override(_CONTEXT_NAME, cube))

                    # The outside mesh keeps its binding and still renders with the cube's override.
                    self.assertEqual([cube_override], outside.GetRelationship(MATERIAL_RELATIONSHIP).GetTargets())
                    self.assertEqual(cube_override, self._bound_material(outside))
                    # The cube's binding in the mod is gone: it renders with the part's override, else its file's
                    # material.
                    self.assertIsNone(mod.GetPropertyAtPath(cube.GetPath().AppendProperty(MATERIAL_RELATIONSHIP)))
                    self.assertEqual(part_override or Sdf.Path(_CUBE_MATERIAL), self._bound_material(cube))

    @staticmethod
    def _use_mod_layer() -> tuple[Usd.Stage, Sdf.Layer]:
        """Make the project's replacement layer the edit target and return the stage and that layer."""
        stage = get_context(_CONTEXT_NAME).get_stage()
        mod = Sdf.Layer.FindOrOpen(stage.GetRootLayer().ComputeAbsolutePath(_MOD_LAYER))
        # The panel writes to the replacement layer, above the referenced file that holds the asset's own bindings.
        stage.SetEditTarget(Usd.EditTarget(mod))
        return stage, mod

    @staticmethod
    def _create_override(stage: Usd.Stage, path: str) -> Sdf.Path:
        """Give a prim an opaque override, as the panel's Create Material Override does, and return its path."""
        prim = stage.GetPrimAtPath(path)
        ToolMaterialCore.create_new_material_override(
            _CONTEXT_NAME,
            MATERIAL_OVERRIDE_PATH.format(prim_node=path),
            SHADER_NAME_OPAQUE,
            SHADER_NAME_OPAQUE.split(".", maxsplit=1)[0],
            prim,
        )
        return UsdShade.MaterialBindingAPI(prim).GetDirectBinding().GetMaterialPath()

    @staticmethod
    def _bound_material(prim: Usd.Prim) -> Sdf.Path:
        """Get the path of the material a prim renders with."""
        return UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()[0].GetPath()
