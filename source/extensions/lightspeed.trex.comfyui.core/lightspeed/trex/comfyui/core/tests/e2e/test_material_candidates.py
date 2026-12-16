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

import pathlib
import tempfile
from copy import deepcopy
from unittest.mock import AsyncMock, patch

import omni.usd
from lightspeed.trex.comfyui.core.api import ComfyUIAPI
from lightspeed.trex.comfyui.core.core import ComfyUICore
from lightspeed.trex.comfyui.core.enums import IntroducingLayer, RemixType
from lightspeed.trex.comfyui.core.job import ComfyUIJob
from lightspeed.trex.comfyui.core.models import ComfyUIWorkflowRequest, Workflow, WorkflowInput, WorkflowOutput
from lightspeed.trex.comfyui.core.resolvers import (
    AllStageTexturesResolver,
    ConstantResolver,
    SelectedPrimPathResolver,
    SelectedTextureResolver,
)
from omni.flux.utils.tests.context_managers import get_test_data_path
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd, UsdGeom, UsdShade


class TestUsdMaterialCandidatesE2E(AsyncTestCase):
    """Tests material discovery through the live USD context and native schemas."""

    async def setUp(self) -> None:
        """Build one native stage in the product USD context."""
        self._context = omni.usd.get_context()
        if self._context.get_stage() is not None:
            await self._context.close_stage_async()
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="comfyui-material-candidates-")
        root_layer = Sdf.Layer.CreateNew(str(pathlib.Path(self._temporary_directory.name) / "project.usda"))
        await self._context.open_stage_async(root_layer.identifier)
        stage = self._context.get_stage()
        UsdGeom.Xform.Define(stage, "/Asset")
        material = UsdShade.Material.Define(stage, "/Asset/Looks/Shared")
        UsdShade.Shader.Define(stage, "/Asset/Looks/Shared/Shader")

        first_mesh = UsdGeom.Mesh.Define(stage, "/Asset/First")
        UsdShade.MaterialBindingAPI(first_mesh).Bind(material)
        subset = UsdGeom.Subset.Define(stage, "/Asset/First/Subset")
        UsdShade.MaterialBindingAPI(subset).Bind(material)
        second_mesh = UsdGeom.Mesh.Define(stage, "/Asset/Second")
        UsdShade.MaterialBindingAPI(second_mesh).Bind(material)

        prototype = UsdGeom.Xform.Define(stage, "/Prototype")
        instance_material = UsdShade.Material.Define(stage, "/Prototype/Looks/InstanceMaterial")
        prototype_mesh = UsdGeom.Mesh.Define(stage, "/Prototype/Mesh")
        UsdShade.MaterialBindingAPI(prototype_mesh).Bind(instance_material)
        instance = stage.DefinePrim("/Instances/Instance")
        instance.GetReferences().AddInternalReference(prototype.GetPath())
        instance.SetInstanceable(True)
        stage.GetRootLayer().Save()

        self._core = ComfyUICore("")
        # Only external HTTP responses change. Health checks and catalog parsing use the real API.
        with patch.object(ComfyUIAPI, "_send_request", new=AsyncMock(return_value={})):
            await self._core.connect()
        self._core.set_workflow(
            Workflow(
                name="Material candidates",
                api={"1": {"inputs": {"material": ""}}},
                inputs=[
                    WorkflowInput(
                        port_id="1.inputs.material",
                        label="Material",
                        native_type=str,
                        default_value="",
                        value=SelectedPrimPathResolver(),
                    ),
                ],
                output_specs=[
                    WorkflowOutput(
                        node_id="texture_output",
                        remix_type=RemixType.TEXTURE_FILE_PATH,
                        texture_type="albedo",
                    )
                ],
            )
        )

    async def tearDown(self) -> None:
        """Close the live test stage and release its core subscriptions."""
        self._core.destroy()
        if self._context.get_stage() is not None:
            await self._context.close_stage_async()
        self._temporary_directory.cleanup()

    async def _prepare_generation_job(self, prim_path: str) -> ComfyUIJob:
        """Prepare one product graph through the public submission API.

        Args:
            prim_path: Selected prim path supplied by the user-facing submission flow.

        Returns:
            ComfyUI generation job produced for the resolved material.
        """
        submission = await self._core.prepare_submission([prim_path, prim_path])
        self.assertEqual(len(submission.graphs), 1)
        return submission.graphs[0].jobs[0]

    async def test_parent_xform_resolves_bound_material(self) -> None:
        """A selected parent resolves each mesh owner once."""
        prim_path = "/Asset"

        # Submit the duplicated parent selection through the public product-preparation flow.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Asset/Looks/Shared")
        self.assertEqual(generation_job.prim_paths, ["/Asset/First", "/Asset/Second"])

    async def test_mesh_resolves_bound_material(self) -> None:
        """A selected mesh resolves its bound material and itself as owner."""
        prim_path = "/Asset/First"

        # Submit the repeated mesh selection through the public product-preparation flow.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Asset/Looks/Shared")
        self.assertEqual(generation_job.prim_paths, ["/Asset/First"])

    async def test_geom_subset_resolves_parent_mesh_owner(self) -> None:
        """A selected material subset records its parent mesh as owner."""
        prim_path = "/Asset/First/Subset"

        # Submit the repeated subset selection through the public product-preparation flow.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Asset/Looks/Shared")
        self.assertEqual(generation_job.prim_paths, ["/Asset/First"])

    async def test_material_resolves_itself_without_mesh_owner(self) -> None:
        """A selected material remains a candidate without inventing an owner."""
        prim_path = "/Asset/Looks/Shared"

        # Submit the directly selected material through the public product-preparation flow.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Asset/Looks/Shared")
        self.assertEqual(generation_job.prim_paths, [])

    async def test_anonymous_stage_uses_queue_owned_processed_output(self) -> None:
        """An unsaved live stage can prepare all expensive work before project Apply is available."""
        # Replace the saved fixture with a real anonymous stage and one bound material.
        await self._context.close_stage_async()
        await self._context.new_stage_async()
        stage = self._context.get_stage()
        material = UsdShade.Material.Define(stage, "/Asset/Looks/Shared")
        mesh = UsdGeom.Mesh.Define(stage, "/Asset/Mesh")
        UsdShade.MaterialBindingAPI(mesh).Bind(material)

        # Prepare the graph through the public product flow without saving the stage.
        submission = await self._core.prepare_submission([str(mesh.GetPath())])
        graph = submission.graphs[0]
        generation_job = graph.jobs[0]
        workflow_request = next(
            binding.value
            for binding in graph.literal_inputs
            if binding.job_id == generation_job.job_id and binding.port is ComfyUIJob.WORKFLOW_REQUEST
        )

        # The typed adapter graph keeps its processed outputs in the durable queue directory.
        self.assertIsInstance(workflow_request, ComfyUIWorkflowRequest)
        self.assertIsNone(workflow_request.output_url)

    async def test_shader_resolves_parent_material_without_mesh_owner(self) -> None:
        """A selected shader resolves its parent material without inventing an owner."""
        prim_path = "/Asset/Looks/Shared/Shader"

        # Submit the shader selection through the public product-preparation flow.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Asset/Looks/Shared")
        self.assertEqual(generation_job.prim_paths, [])

    async def test_instance_resolves_proxy_material_and_mesh_owner(self) -> None:
        """A selected instance resolves its proxy material and proxy mesh owner."""
        prim_path = "/Instances/Instance"

        # Submit the instance through the public flow so composed instance proxies are exercised.
        generation_job = await self._prepare_generation_job(prim_path)

        self.assertEqual(generation_job.material_path, "/Instances/Instance/Looks/InstanceMaterial")
        self.assertEqual(generation_job.prim_paths, ["/Instances/Instance/Mesh"])

    def _configure_albedo_workflow(self) -> Workflow:
        """Author one usable albedo and configure the workflow to read it."""
        stage = self._context.get_stage()
        shader = UsdShade.Shader.Get(stage, "/Asset/Looks/Shared/Shader")
        texture = get_test_data_path(
            "textures/Normal_Map_Test_DirectX.png", "omni.flux.utils.octahedral_converter"
        ).path
        shader.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture))
        shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
        UsdShade.Material.Get(stage, "/Asset/Looks/Shared").CreateSurfaceOutput().ConnectToSource(
            shader.ConnectableAPI(), "surface"
        )
        workflow = deepcopy(self._core.workflow)
        workflow.inputs[0].native_type = pathlib.Path
        workflow.inputs[0].default_value = pathlib.Path()
        workflow.inputs[0].value = SelectedTextureResolver(context_name="")
        workflow.inputs[0].remix_type = RemixType.TEXTURE_FILE_PATH
        return workflow

    async def test_prepare_submission_preserves_every_path_for_shared_skipped_material(self) -> None:
        """A mesh and its directly selected material both report the same skip reason."""
        # Add two materials without albedo. Bind one to a mesh and select it twice.
        workflow = self._configure_albedo_workflow()
        stage = self._context.get_stage()
        missing = UsdShade.Material.Define(stage, "/Asset/Looks/Missing")
        mesh = UsdGeom.Mesh.Define(stage, "/Asset/MissingMesh")
        UsdShade.MaterialBindingAPI(mesh).Bind(missing)
        other = UsdShade.Material.Define(stage, "/Asset/Looks/OtherMissing")
        missing_mesh_path = str(mesh.GetPath())
        missing_material_path = str(missing.GetPath())
        shared_path = "/Asset/Looks/Shared"
        other_path = str(other.GetPath())
        paths = [missing_mesh_path, shared_path, missing_material_path, other_path, missing_mesh_path]

        # Prepare the actual selection. Report each excluded path once in request order.
        submission = await self._core.prepare_submission(paths, workflow=workflow)
        self.assertEqual([graph.jobs[0].material_path for graph in submission.graphs], [shared_path])
        self.assertEqual(submission.skip_reasons, ("This material has no albedo texture.",) * 2)
        self.assertEqual(
            [(skip.prim_path, skip.reason) for skip in submission.skipped_prims],
            [
                (path, "This material has no albedo texture.")
                for path in (missing_mesh_path, missing_material_path, other_path)
            ],
        )

    async def test_prepare_submission_stage_wide_reports_material_instead_of_ignored_camera(self) -> None:
        """Stage-wide preparation ignores prim paths and reports skips for its actual material candidates."""
        # Add a camera and a material that cannot supply an albedo texture.
        workflow = self._configure_albedo_workflow()
        stage = self._context.get_stage()
        camera = UsdGeom.Camera.Define(stage, "/Asset/Camera")
        missing = UsdShade.Material.Define(stage, "/Asset/Looks/Missing")
        workflow.inputs[0].value = AllStageTexturesResolver(context_name="", introducing_layer=IntroducingLayer.ANY)

        for paths in ([], [str(camera.GetPath())]):
            with self.subTest(paths=paths):
                # Process the stage with or without an explicit selection. Report the missing material, not the camera.
                submission = await self._core.prepare_submission(paths, workflow=workflow)
                self.assertEqual([graph.jobs[0].material_path for graph in submission.graphs], ["/Asset/Looks/Shared"])
                skips = {skip.prim_path: skip.reason for skip in submission.skipped_prims}
                self.assertEqual(skips[str(missing.GetPath())], "This material has no albedo texture.")
                self.assertNotIn(str(camera.GetPath()), skips)

    async def test_prepare_submission_texture_output_binds_two_constant_meshes(self) -> None:
        """Texture preparation can read two fixed mesh files without selecting a mesh candidate."""
        # Create two mesh files and use both as fixed inputs to the texture workflow.
        sources = [pathlib.Path(self._temporary_directory.name) / f"mesh{index}.usda" for index in range(2)]
        for source in sources:
            mesh_stage = Usd.Stage.CreateNew(source.as_posix())
            UsdGeom.Mesh.Define(mesh_stage, "/Mesh")
            mesh_stage.GetRootLayer().Save()
        workflow = Workflow(
            api={"1": {"inputs": {"mesh0": "", "mesh1": ""}}},
            inputs=[
                WorkflowInput(
                    port_id=f"1.inputs.mesh{index}",
                    label=f"Mesh {index}",
                    native_type=pathlib.Path,
                    default_value=pathlib.Path(),
                    value=ConstantResolver(source),
                    remix_type=RemixType.MESH_FILE_PATH,
                )
                for index, source in enumerate(sources)
            ],
            output_specs=self._core.workflow.output_specs,
        )

        # Prepare without a selection. The generation request binds both files in one graph.
        (graph,) = (await self._core.prepare_submission([], workflow=workflow)).graphs
        request = next(binding.value for binding in graph.literal_inputs if binding.port is ComfyUIJob.WORKFLOW_REQUEST)
        self.assertEqual(
            [binding.source for binding in request.input_bindings], [source.as_posix() for source in sources]
        )
