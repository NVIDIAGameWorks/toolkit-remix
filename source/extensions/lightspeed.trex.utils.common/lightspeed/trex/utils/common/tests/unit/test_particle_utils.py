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

from unittest.mock import Mock, patch

import omni.kit.test
from lightspeed.trex.utils.common import particle_utils
from pxr import UsdGeom, UsdShade

__all__ = ["TestParticleUtils"]


class TestParticleUtils(omni.kit.test.AsyncTestCase):
    """Verify bulk selection transforms and defensive inputs outside the pane workflows."""

    async def setUp(self):
        """Isolate USD binding and prototype services for each transform test."""
        self._prototypes = {}
        self._bindings = {}
        self._prototype_lookup = patch.object(particle_utils, "get_prototype", side_effect=self._prototypes.get)
        self._instance_lookup = patch.object(
            particle_utils, "is_instance", side_effect=lambda prim: prim in self._prototypes
        )
        self._prototype_predicate = patch.object(particle_utils, "is_a_prototype", return_value=False)
        self._binding_lookup = patch.object(
            particle_utils.UsdShade, "MaterialBindingAPI", side_effect=lambda prim: self._bindings[prim]
        )
        for patcher in (
            self._prototype_lookup,
            self._instance_lookup,
            self._prototype_predicate,
            self._binding_lookup,
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _prim(self, path: str, schema=UsdGeom.Mesh, *, emitter: bool = False, valid: bool = True) -> Mock:
        """Build a prim double with independent schema and binding results.

        Args:
            path: Identity used by deduplication and instance-path recognition.
            schema: USD prim type accepted by the double.
            emitter: Whether the particle API is already applied.
            valid: Whether the prim is a usable selection.

        Returns:
            Prim double registered with an unbound single-material binding service.
        """
        prim = Mock()
        prim.GetPath.return_value = path
        prim.IsValid.return_value = valid
        prim.IsInstanceProxy.return_value = False
        prim.IsInPrototype.return_value = False
        prim.IsA.side_effect = lambda expected: expected is schema
        prim.HasAPI.return_value = emitter
        binding = Mock()
        binding.GetMaterialBindSubsets.return_value = []
        binding.ComputeBoundMaterial.return_value = (None, None)
        self._bindings[prim] = binding
        return prim

    def _bind(self, mesh: Mock, material: Mock) -> None:
        """Provide a resolved material without creating a live USD stage."""
        self._bindings[mesh].ComputeBoundMaterial.return_value = (Mock(GetPrim=Mock(return_value=material)), None)

    def test_resolve_selection_invalid_unsupported_and_orphan_inputs_returns_no_targets(self):
        """Reject invalid or unsupported inputs that application selection cannot supply."""
        # Arrange
        invalid = self._prim("/Invalid", valid=False)
        unsupported = self._prim("/Unrelated", schema=UsdGeom.Xform)
        orphan = self._prim("/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0/mesh")
        self._prototypes[orphan] = None

        # Act
        result = particle_utils.resolve_particle_selection([None, invalid, unsupported, orphan])

        # Assert
        self.assertEqual(result, ([], []))

    def test_resolve_selection_repeated_targets_preserves_last_occurrence_in_each_result(self):
        """Deduplicate the two semantic lists independently in selection order."""
        # Arrange
        first = self._prim("/First", emitter=True)
        second = self._prim("/Second", emitter=True)
        unconfigured_first = self._prim("/UnconfiguredFirst")
        unconfigured_second = self._prim("/UnconfiguredSecond")
        selected = [first, unconfigured_first, second, unconfigured_second, first, unconfigured_first]

        # Act
        result = particle_utils.resolve_particle_selection(selected)

        # Assert
        self.assertEqual(result, ([second, first], [unconfigured_second, unconfigured_first]))

    def test_resolve_selection_mixed_emitter_sources_deduplicates_effective_targets(self):
        """Keep mesh precedence while combining shared material and direct selections."""
        # Arrange
        material = self._prim("/Material", schema=UsdShade.Material, emitter=True)
        mesh = self._prim("/Mesh")
        prototype = self._prim("/Prototype", emitter=True)
        instance = self._prim("/Instance", emitter=True)
        self._prototypes[instance] = prototype
        self._bind(mesh, material)
        self._bind(instance, material)

        # Act
        result = particle_utils.resolve_particle_selection([material, mesh, instance, mesh])

        # Assert
        self.assertEqual(result, ([prototype, material], []))
        self._bindings[instance].ComputeBoundMaterial.assert_not_called()

    def test_get_creation_targets_repeated_meshes_and_materials_returns_named_deduplicated_lists(self):
        """Give distinct mesh and material roles to a bulk selection with shared bindings."""
        # Arrange
        first_mesh = self._prim("/FirstMesh")
        second_mesh = self._prim("/SecondMesh")
        first_material = self._prim("/FirstMaterial", schema=UsdShade.Material)
        second_material = self._prim("/SecondMaterial", schema=UsdShade.Material)
        self._bind(first_mesh, first_material)
        self._bind(second_mesh, first_material)
        selected = [first_mesh, second_material, second_mesh, first_mesh]

        # Act
        result = particle_utils.get_particle_creation_targets(selected)

        # Assert
        self.assertIsInstance(result, particle_utils.ParticleCreationTargets)
        self.assertEqual(result.meshes, [second_mesh, first_mesh])
        self.assertEqual(result.materials, [second_material, first_material])

    def test_get_creation_targets_invalid_or_unsupported_inputs_returns_empty_named_lists(self):
        """Reject invalid targets and orphan instances before creation preparation."""
        # Arrange
        invalid = self._prim("/Invalid", valid=False)
        unsupported = self._prim("/Unrelated", schema=UsdGeom.Xform)
        orphan = self._prim("/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0/mesh")
        self._prototypes[orphan] = self._prim("/WrongPrototype", schema=UsdGeom.Xform)

        # Act
        result = particle_utils.get_particle_creation_targets([None, invalid, unsupported, orphan])

        # Assert
        self.assertEqual(result.meshes, [])
        self.assertEqual(result.materials, [])

    def test_get_creation_targets_configured_mesh_and_material_omits_existing_emitters(self):
        """Filter each creation role without conflating mesh and material API state."""
        # Arrange
        material = self._prim("/Material", schema=UsdShade.Material, emitter=True)
        mesh = self._prim("/Mesh", emitter=True)
        self._bind(mesh, material)

        # Act
        result = particle_utils.get_particle_creation_targets([mesh, material])

        # Assert
        self.assertEqual(result.meshes, [])
        self.assertEqual(result.materials, [])

    def test_get_creation_targets_invalid_resolved_material_does_not_create_material_target(self):
        """Reject stale binding results independently of supported mesh eligibility."""
        for title, schema, valid in (
            ("deleted material", UsdShade.Material, False),
            ("wrong prim type", UsdGeom.Xform, True),
        ):
            with self.subTest(title=title):
                # Arrange
                mesh = self._prim("/Mesh")
                material = self._prim("/InvalidMaterial", schema=schema, valid=valid)
                self._bind(mesh, material)

                # Act
                result = particle_utils.get_particle_creation_targets([mesh])

                # Assert
                self.assertEqual(result.meshes, [mesh])
                self.assertEqual(result.materials, [])

    def test_get_creation_targets_subset_on_instance_or_prototype_excludes_material_target(self):
        """Exclude material creation when either composed mesh has material subsets."""
        for subset_on_instance in (False, True):
            with self.subTest(title=f"subset_on_instance={subset_on_instance}"):
                # Arrange
                prototype = self._prim("/Prototype")
                instance = self._prim("/Instance")
                material = self._prim("/Material", schema=UsdShade.Material)
                self._prototypes[instance] = prototype
                self._bind(instance, material)
                subset_target = instance if subset_on_instance else prototype
                self._bindings[subset_target].GetMaterialBindSubsets.return_value = [Mock()]

                # Act
                result = particle_utils.get_particle_creation_targets([instance])

                # Assert
                self.assertEqual(result.meshes, [prototype])
                self.assertEqual(result.materials, [])
                self._bindings[instance].ComputeBoundMaterial.assert_not_called()

    def test_get_creation_targets_invalid_material_counterpart_preserves_mesh_target(self):
        """Exclude unusable material counterparts without discarding supported mesh creation."""
        for counterpart_state in ("missing", "deleted", "wrong type", "instance proxy", "prototype", "instance path"):
            with self.subTest(title=counterpart_state):
                # Arrange
                mesh = self._prim("/Mesh")
                material = self._prim(
                    "/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0/Looks/Material", schema=UsdShade.Material
                )
                counterpart = None
                if counterpart_state != "missing":
                    counterpart = self._prim(
                        "/RootNode/meshes/mesh_AAAAAAAAAAAAAAAA/Looks/Material",
                        schema=UsdGeom.Mesh if counterpart_state == "wrong type" else UsdShade.Material,
                        valid=counterpart_state != "deleted",
                    )
                    counterpart.IsInstanceProxy.return_value = counterpart_state == "instance proxy"
                    counterpart.IsInPrototype.return_value = counterpart_state == "prototype"
                    if counterpart_state == "instance path":
                        self._prototypes[counterpart] = counterpart
                self._prototypes[material] = counterpart
                self._bind(mesh, material)

                # Act
                result = particle_utils.get_particle_creation_targets([mesh])

                # Assert
                self.assertEqual(result.meshes, [mesh])
                self.assertEqual(result.materials, [])

    def test_resolve_selection_deleted_instance_material_counterpart_ignores_local_schema(self):
        """Reject a stale material counterpart even when the instance copy has a particle API."""
        # Arrange
        material = self._prim(
            "/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0/Looks/Material", schema=UsdShade.Material, emitter=True
        )
        counterpart = self._prim("/DeletedMaterial", schema=UsdShade.Material, valid=False)
        self._prototypes[material] = counterpart

        # Act
        result = particle_utils.resolve_particle_selection([material])

        # Assert
        self.assertEqual(result, ([], []))

    def test_resolve_selection_wrapper_traversal_filters_non_mesh_descendants(self):
        """Expand wrapper selections with the instance-proxy traversal predicate."""
        # Arrange
        wrapper = self._prim("/RootNode/instances/inst_AAAAAAAAAAAAAAAA_0", schema=UsdGeom.Xform)
        mesh = self._prim("/ProxyMesh", emitter=True)
        unrelated = self._prim("/ProxyTransform", schema=UsdGeom.Xform)
        predicate = Mock()
        with (
            patch.object(particle_utils.Usd, "TraverseInstanceProxies", return_value=predicate),
            patch.object(particle_utils.Usd, "PrimRange", return_value=[wrapper, unrelated, mesh]) as prim_range,
        ):
            # Act
            result = particle_utils.resolve_particle_selection([wrapper])

        # Assert
        self.assertEqual(result, ([mesh], []))
        prim_range.assert_called_once_with(wrapper, predicate)
