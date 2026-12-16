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
import re
from pathlib import Path
from urllib.parse import quote

import omni.kit.undo
import omni.usd
from lightspeed.common.constants import FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED, GlobalEventNames, LayoutFiles
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.trex.service.core.routes.stagecraft.assets import AssetReplacementsService
from omni.flux.utils.common.api import send_request
from omni.flux.utils.widget.resources import get_test_data
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import open_stage
from omni.services.core import main

_FRAMEABLE_INSTANCE = "/RootNode/instances/inst_CED45075A077A49A_0"

# A part of the asset the mod replaced, on the asset side and at its second instance, which the capture puts at X 150.
_INSTANCE = "/RootNode/instances/inst_BAC90CAA733B0859_1"
_ASSET_PART = "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da"
_INSTANCE_PART = f"{_INSTANCE}/ref_c89e0497f4ff4dc4a7b70b79c85692da"
_MOD_LAYER = "replacements.usda"


class TestAssetReplacementsService(AsyncTestCase):
    # Before running each test
    async def setUp(self):
        self.project_path = get_test_data("usd/project_example/combined.usda")

        self.context = omni.usd.get_context()
        await open_stage(self.project_path)

        # Register the service in the app
        self.service = AssetReplacementsService()
        main.register_router(router=self.service.router, prefix=self.service.prefix)

    # After running each test
    async def tearDown(self):
        main.deregister_router(router=self.service.router, prefix=self.service.prefix)

        self.service = None

        if self.context.can_close_stage():
            await self.context.close_stage_async()

        self.context = None
        self.project_path = None

    async def test_get_available_model_assets_returns_expected_response(self):
        # Arrange
        expected_value = (Path(get_test_data("usd/project_example")) / "assets" / "models" / "cube.usda").as_posix()

        # Act
        response = await send_request(
            "GET", f"{self.service.prefix}/default-directory/models/available", raw_response=True
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(str(response.json()).lower(), str({"file_paths": [expected_value]}).lower())

    async def test_get_available_texture_assets_returns_expected_response(self):
        # Arrange
        expected_value = (Path(get_test_data("usd/project_example")) / "assets" / "textures" / "16px.png").as_posix()

        # Act
        response = await send_request(
            "GET", f"{self.service.prefix}/default-directory/textures/available", raw_response=True
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(str(response.json()).lower(), str({"file_paths": [expected_value]}).lower())

    async def test_get_available_ingested_assets_returns_expected_response(self):
        # Arrange
        texture_path = Path(get_test_data("usd/project_example")) / "assets" / "ingested" / "16px_Diffuse.dds"
        model_path = Path(get_test_data("usd/project_example")) / "assets" / "ingested" / "cube.usda"
        for test_data in [
            ("?asset_type=textures", [texture_path.as_posix()]),
            ("?asset_type=models", [model_path.as_posix()]),
            ("", [texture_path.as_posix(), model_path.as_posix()]),
        ]:
            query_params, expected_value = test_data
            with self.subTest(name=f"query_params_{query_params or 'None'}"):
                # Act
                response = await send_request(
                    "GET", f"{self.service.prefix}/default-directory/available{query_params}", raw_response=True
                )

                # Assert
                self.assertEqual(response.status_code, 200, msg=response.json())
                self.assertEqual(str(response.json()).lower(), str({"file_paths": expected_value}).lower())

    async def test_get_default_model_asset_directory_returns_expected_response(self):
        # Arrange
        expected_value = (Path(get_test_data("usd/project_example")) / "assets" / "models").as_posix()

        # Act
        response = await send_request("GET", f"{self.service.prefix}/default-directory/models", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(str(response.json()).lower(), str({"directory_path": expected_value}).lower())

    async def test_get_default_texture_asset_directory_returns_expected_response(self):
        # Arrange
        expected_value = (Path(get_test_data("usd/project_example/")) / "assets" / "textures").as_posix()

        # Act
        response = await send_request("GET", f"{self.service.prefix}/default-directory/textures", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(str(response.json()).lower(), str({"directory_path": expected_value}).lower())

    async def test_get_default_ingested_asset_directory_returns_expected_response(self):
        # Arrange
        expected_value = (Path(get_test_data("usd/project_example")) / "assets" / "ingested").as_posix()

        # Act
        response = await send_request("GET", f"{self.service.prefix}/default-directory", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(str(response.json()).lower(), str({"directory_path": expected_value}).lower())

    async def test_get_assets_returns_expected_response(self):
        for index, test_data in enumerate(
            [
                (
                    "",
                    {
                        "prim_paths": [
                            "/RootNode/lights/light_9907D0B07D040077",
                            "/RootNode/lights/light_EDF9B59568FD1142",
                            "/RootNode/lights/light_0FBF0D906770A019",
                            "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight",
                            "/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh",
                            "/RootNode/meshes/mesh_CED45075A077A49A/mesh",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB",
                            "/RootNode/meshes/mesh_FEE1DEADF00D0001/mesh",
                            "/RootNode/meshes/mesh_FEE1DEADF00D0001/reference_override/Cube_01",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/AssetImporter/Looks/Cube_01__",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Looks/CubeMaterial",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
                            "/RootNode/Looks/mat_BC868CE5A075ABB1",
                            "/RootNode/Looks/transfer_workflow_material",
                        ]
                    },
                ),
                (
                    "prim_hashes=CED45075A077A49A&prim_hashes=BAC90CAA733B0859",
                    {
                        "prim_paths": [
                            "/RootNode/meshes/mesh_CED45075A077A49A/mesh",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/AssetImporter/Looks/Cube_01__",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Looks/CubeMaterial",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube",
                            "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube_01",
                        ]
                    },
                ),
                (
                    "prim_types=lights",
                    {
                        "prim_paths": [
                            "/RootNode/lights/light_9907D0B07D040077",
                            "/RootNode/lights/light_EDF9B59568FD1142",
                            "/RootNode/lights/light_0FBF0D906770A019",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA",
                            "/RootNode/meshes/mesh_CED45075A077A49A/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB",
                            "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight",
                        ]
                    },
                ),
            ]
        ):
            params, expected_response = test_data
            with self.subTest(name=f"test_{index}"):
                # Arrange
                pass

                # Act
                response = await send_request("GET", f"{self.service.prefix}/?{params}", raw_response=True)

                # Assert
                self.assertEqual(response.status_code, 200, msg=response.json())
                self.assertCountEqual(response.json()["prim_paths"], expected_response["prim_paths"])

    async def test_get_model_instances_returns_expected_response(self):
        # Arrange
        pass

        # Act
        response = await send_request(
            "GET",
            f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_CED45075A077A49A%2Fmesh/instances",
            raw_response=True,
        )
        from_instance = await send_request(
            "GET",
            f"{self.service.prefix}/{quote('/RootNode/instances/inst_CED45075A077A49A_0/mesh', safe='')}/instances",
        )

        # Assert: a prim in an instance lists the same instances as its model.
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(
            str(response.json()).lower(),
            str({"prim_paths": ["/RootNode/instances/inst_CED45075A077A49A_0/mesh"]}).lower(),
        )
        self.assertEqual(response.json(), from_instance)

    async def test_get_model_instances_of_an_instance_without_a_model_returns_422(self):
        # Arrange: an instance with no hash, so no model.
        self.context.get_stage().DefinePrim("/RootNode/instances/inst_custom", "Xform")

        # Act
        response = await send_request(
            "GET",
            f"{self.service.prefix}/{quote('/RootNode/instances/inst_custom', safe='')}/instances",
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 422, msg=response.text)
        self.assertIn("does not point to a model", response.text)

    async def test_get_material_textures_returns_expected_response(self):
        # Arrange
        expected_diffuse_value = str(
            Path(get_test_data("usd/project_example"))
            / "deps"
            / "captures"
            / "materials"
            / "textures"
            / "BC868CE5A075ABB1.dds"
        )
        expected_metallic_value = str(
            Path(get_test_data("usd/project_example"))
            / "sources"
            / "textures"
            / "T_MetalPanelWall_HeavyRust_metallic.png"
        )
        expected_normal_value = str(
            Path(get_test_data("usd/project_example"))
            / "sources"
            / "textures"
            / "T_MetalPanelWall_HeavyRust_normal.png"
        )
        expected_roughness_value = str(
            Path(get_test_data("usd/project_example"))
            / "sources"
            / "textures"
            / "T_MetalPanelWall_HeavyRust_roughness.png"
        )

        # Act
        response = await send_request(
            "GET", f"{self.service.prefix}/%2FRootNode%2FLooks%2Fmat_BC868CE5A075ABB1/textures", raw_response=True
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(
            str(self._as_local_paths(response.json())).lower(),
            str(
                {
                    "textures": [
                        ["/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:diffuse_texture", expected_diffuse_value],
                        [
                            "/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:metallic_texture",
                            expected_metallic_value,
                        ],
                        ["/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:normalmap_texture", expected_normal_value],
                        [
                            "/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:reflectionroughness_texture",
                            expected_roughness_value,
                        ],
                    ]
                }
            ).lower(),
        )

    async def test_get_material_textures_args_returns_expected_response(self):
        # Arrange
        expected_diffuse_value = str(
            Path(get_test_data("usd/project_example"))
            / "deps"
            / "captures"
            / "materials"
            / "textures"
            / "BC868CE5A075ABB1.dds"
        )
        expected_normal_value = str(
            Path(get_test_data("usd/project_example"))
            / "sources"
            / "textures"
            / "T_MetalPanelWall_HeavyRust_normal.png"
        )

        # Act
        response = await send_request(
            "GET",
            f"{self.service.prefix}/%2FRootNode%2FLooks%2Fmat_BC868CE5A075ABB1/textures?texture_types=DIFFUSE&texture_types=NORMAL_OGL",
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(
            str(self._as_local_paths(response.json())).lower(),
            str(
                {
                    "textures": [
                        ["/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:diffuse_texture", expected_diffuse_value],
                        ["/RootNode/Looks/mat_BC868CE5A075ABB1/Shader.inputs:normalmap_texture", expected_normal_value],
                    ]
                }
            ).lower(),
        )

    async def test_get_material_textures_without_stage_returns_422(self):
        # Arrange: close the stage so no project is loaded
        self.assertTrue(self.context.can_close_stage(), "Stage must be closable for this test")
        await self.context.close_stage_async()

        # Act
        response = await send_request(
            "GET", f"{self.service.prefix}/%2FRootNode%2FLooks%2Fmat_BC868CE5A075ABB1/textures", raw_response=True
        )

        # Assert: expect a validation error, not an unhandled server crash
        self.assertEqual(response.status_code, 422, msg=response.json())

    async def test_get_asset_file_paths_returns_expected_response(self):
        # Arrange
        expected_relative_path = str(Path("meshes") / "mesh_CED45075A077A49A.usda")
        expected_layer_path = str(Path(get_test_data("usd/project_example")) / "deps" / "captures" / "capture.usda")

        # Act
        response = await send_request(
            "GET",
            f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_CED45075A077A49A%2Fmesh/file-paths",
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(
            str(response.json()).lower(),
            str(
                {
                    "reference_paths": [
                        ["/RootNode/meshes/mesh_CED45075A077A49A", [expected_relative_path, expected_layer_path]]
                    ]
                }
            ).lower(),
        )

    async def test_append_asset_file_path_should_add_new_reference(self):
        # Arrange: the game reads only the mod layer.
        mod_layer = self._edit_the_mod_layer().replace("\\", "\\\\")
        append_prim_path = str(Path(get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")))

        # Act
        response = await send_request(
            "POST",
            f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_CED45075A077A49A%2Fmesh/file-paths",
            json={
                "asset_file_path": append_prim_path,
                "force": False,
            },
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertRegex(
            str(response.json()).replace("\\\\", "\\").lower(),
            f"{{'reference_paths': \\[\\['/RootNode/meshes/mesh_CED45075A077A49A/ref_[0-9a-z]{{32}}', "
            f"\\['ingested_assets\\\\output\\\\good\\\\cube.usda', '{mod_layer}'\\]\\]\\]}}".lower(),
        )

        # Make sure the stage has the appended the reference
        ref_path = response.json()["reference_paths"][0][0]
        self.assertTrue(self.context.get_stage().GetPrimAtPath(f"{ref_path}/Cube_01").IsValid())

    async def test_replace_asset_file_path_no_ref_should_replace_first_ref(self):
        # Arrange: the game reads only the mod layer.
        mod_layer = self._edit_the_mod_layer().replace("\\", "\\\\")
        replace_prim_path = str(Path(get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")))

        # Act
        response = await send_request(
            "PUT",
            f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_0AB745B8BEE1F16B%2Fmesh/file-paths",
            json={
                "asset_file_path": replace_prim_path,
                "force": False,
            },
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertRegex(
            str(response.json()).replace("\\\\", "\\").lower(),
            f"{{'reference_paths': \\[\\['/RootNode/meshes/mesh_0AB745B8BEE1F16B/ref_[0-9a-z]{{32}}', "
            f"\\['ingested_assets\\\\output\\\\good\\\\cube.usda', '{mod_layer}'\\]\\]\\]}}".lower(),
        )

        # Make sure the stage has the appended the reference
        ref_path = response.json()["reference_paths"][0][0]
        self.assertTrue(self.context.get_stage().GetPrimAtPath(f"{ref_path}/Cube_01").IsValid())

    async def test_replace_asset_file_path_with_ref_should_replace_expected_ref(self):
        # Arrange: the game reads only the mod layer.
        mod_layer = self._edit_the_mod_layer().replace("\\", "\\\\")
        original_prim_path = "sources\\\\cube.usda"
        original_layer = mod_layer

        replace_prim_path = str(Path(get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")))

        # Act
        response = await send_request(
            "PUT",
            f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_BAC90CAA733B0859%2Fref_c89e0497f4ff4dc4a7b70b79c85692da%2FXForms%2FRoot%2FCube_01/file-paths",
            json={
                "existing_asset_file_path": original_prim_path,
                "existing_asset_layer_id": original_layer,
                "asset_file_path": replace_prim_path,
                "force": False,
            },
            raw_response=True,
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertRegex(
            str(response.json()).replace("\\\\", "\\").lower(),
            f"{{'reference_paths': \\[\\['/RootNode/meshes/mesh_BAC90CAA733B0859/ref_[0-9a-z]{{32}}', "
            f"\\['ingested_assets\\\\output\\\\good\\\\cube.usda', '{mod_layer}'\\]\\]\\]}}".lower(),
        )

        # Make sure the stage has the appended the reference
        ref_path = response.json()["reference_paths"][0][0]
        self.assertTrue(self.context.get_stage().GetPrimAtPath(f"{ref_path}/Cube_01").IsValid())

    async def test_get_prim_reference_file_paths_lists_an_instance_s_parts_from_its_model(self):
        """List an instance's parts from its model, as prims of the instance it composes, even when it is instanceable."""
        # Arrange: an instance of a replaced model, with a referenced prim authored on the instance alone, and a
        # referenced model child in a variant the instance does not select.
        stage = self.context.get_stage()
        instance = "/RootNode/instances/inst_BAC90CAA733B0859_0"
        cube = str(Path(get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")))
        stage.DefinePrim(f"{instance}/attachment", "Xform").GetReferences().AddReference(cube)
        variants = stage.GetPrimAtPath("/RootNode/meshes/mesh_BAC90CAA733B0859").GetVariantSets().AddVariantSet("look")
        for name in ("basic", "rack"):
            variants.AddVariant(name)
        variants.SetVariantSelection("rack")
        with variants.GetVariantEditContext():
            stage.DefinePrim("/RootNode/meshes/mesh_BAC90CAA733B0859/RoofRack", "Xform").GetReferences().AddReference(
                cube
            )
        stage.GetPrimAtPath(instance).GetVariantSet("look").SetVariantSelection("basic")
        url = f"{self.service.prefix}/{quote(instance, safe='')}/file-paths?include_children=true"

        # Act
        listed = (await send_request("GET", url))["reference_paths"]
        stage.GetPrimAtPath(instance).SetInstanceable(True)
        listed_instanceable = (await send_request("GET", url))["reference_paths"]

        # Assert: only the model's replacement, as a prim of the instance; neither the instance's own prim nor the child
        # of a variant it does not select is a part.
        for reference_paths in (listed, listed_instanceable):
            self.assertEqual(
                [f"{instance}/ref_c89e0497f4ff4dc4a7b70b79c85692da"],
                [holder for holder, _ in reference_paths if holder != instance],
            )

    async def test_reference_writes_refuse_an_edit_target_the_game_skips(self):
        # Arrange: the edit target is the project layer, which the game does not read, as after the mod layer is muted.
        stage = self.context.get_stage()
        layers_before = {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
        cube = str(Path(get_test_data("usd/project_example/ingested_assets/output/good/cube.usda")))

        for method in ("POST", "PUT"):
            with self.subTest(method=method):
                # Act
                response = await send_request(
                    method,
                    f"{self.service.prefix}/%2FRootNode%2Fmeshes%2Fmesh_0AB745B8BEE1F16B%2Fmesh/file-paths",
                    json={"asset_file_path": cube, "force": False},
                    raw_response=True,
                )

                # Assert
                self.assertEqual(response.status_code, 422, msg=response.text)
                self.assertIn("is not the mod layer", response.text)
                self.assertEqual(
                    layers_before, {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                )

    async def test_set_selection_selects_the_prims_in_the_body_and_refuses_a_missing_one(self):
        """Replace the selection with the prims in the body, and refuse the whole request when one is missing."""
        light = "/RootNode/lights/light_9907D0B07D040077"
        test_cases = [
            # (title, the prim paths sent, the status, the selection afterwards)
            ("two prims", [_FRAMEABLE_INSTANCE, light], 200, [_FRAMEABLE_INSTANCE, light]),
            ("a missing prim", [light, "/RootNode/instances/inst_0000000000000000_0"], 422, [_FRAMEABLE_INSTANCE]),
        ]

        for title, prim_paths, status, selection in test_cases:
            with self.subTest(title=title):
                # Arrange
                self.context.get_selection().set_selected_prim_paths([_FRAMEABLE_INSTANCE], False)

                # Act
                response = await send_request(
                    "PUT", f"{self.service.prefix}/selection", json={"prim_paths": prim_paths}, raw_response=True
                )

                # Assert
                self.assertEqual(status, response.status_code, msg=response.text)
                self.assertEqual(selection, self.context.get_selection().get_selected_prim_paths())

    async def test_set_selection_in_path_is_a_deprecated_version_that_still_selects_the_prims(self):
        # Act
        response = await send_request(
            "PUT", f"{self.service.prefix}/selection/%2FRootNode%2Flights%2Flight_9907D0B07D040077", raw_response=True
        )

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.json())
        self.assertEqual(response.headers["deprecation"], "true")
        self.assertEqual(
            self.context.get_selection().get_selected_prim_paths(), ["/RootNode/lights/light_9907D0B07D040077"]
        )

    async def test_get_prim_paths_of_the_selection_returns_the_exact_or_the_extended_selection(self):
        # Arrange
        selected = [f"{_INSTANCE_PART}/XForms/Root/Cube_01", f"{_ASSET_PART}/XForms/Root/Cube"]
        self.context.get_selection().set_selected_prim_paths(selected, False)

        # Act
        exact = await send_request("GET", f"{self.service.prefix}/?selection=true&extended_selection=false")
        exact_models = await send_request(
            "GET", f"{self.service.prefix}/?selection=true&extended_selection=false&prim_types=models"
        )
        extended = await send_request("GET", f"{self.service.prefix}/?selection=true")

        # Assert: the exact selection keeps the prim in the instance and the order, and prim_types filters it.
        self.assertEqual(selected, exact["prim_paths"])
        self.assertEqual([f"{_ASSET_PART}/XForms/Root/Cube"], exact_models["prim_paths"])
        # The extended selection gives the asset-side meshes and their materials instead.
        self.assertCountEqual(
            [
                f"{_ASSET_PART}/XForms/Root/Cube",
                f"{_ASSET_PART}/XForms/Root/Cube_01",
                f"{_ASSET_PART}/XForms/Looks/CubeMaterial",
                f"{_ASSET_PART}/XForms/AssetImporter/Looks/Cube_01__",
            ],
            extended["prim_paths"],
        )

    async def test_get_prim_xform_of_an_instance_returns_its_transform_and_world_box(self):
        # Arrange
        pass

        # Act
        response = await send_request("GET", f"{self.service.prefix}/{quote(_INSTANCE, safe='')}/xform")

        # Assert: the instance stands at X 150. Its two cubes, scaled 100 times, stand 10000 to each side.
        self._assert_vectors(
            {"translate": [150, 0, 0], "rotate": [0, 0, 0], "scale": [1, 1, 1], "world_position": [150, 0, 0]},
            response,
        )
        self._assert_vectors(
            {"minimum": [-14850, -5000, -5000], "maximum": [15150, 5000, 5000]}, response["world_bounds"]
        )
        self.assertEqual(
            (_INSTANCE, "/RootNode/meshes/mesh_BAC90CAA733B0859"), (response["instance_path"], response["model_path"])
        )

    async def test_set_prim_xform_writes_the_asset_side_prim_and_one_undo_restores_it(self):
        # Arrange: the game reads only the mod layer.
        self._edit_the_mod_layer()
        placed_cube = quote(f"{_INSTANCE_PART}/XForms/Root/Cube", safe="")
        asset_cube = quote(f"{_ASSET_PART}/XForms/Root/Cube", safe="")

        # Act: move the cube's origin to the world origin, and turn and scale it locally.
        response = await send_request(
            "PUT",
            f"{self.service.prefix}/{placed_cube}/xform",
            json={"translate": [0, 0, 0], "rotate": [0, 0, 90], "scale": [2, 2, 2], "world_space": True},
        )
        written = await send_request("GET", f"{self.service.prefix}/{asset_cube}/xform")
        omni.kit.undo.undo()
        restored = await send_request("GET", f"{self.service.prefix}/{asset_cube}/xform")

        # Assert: the parent of the cube scales 100 times and the instance adds X 150, so the world origin is local
        # X -1.5. The asset-side cube holds the write, and one undo gives back its fixture values.
        self._assert_vectors(
            {"translate": [-1.5, 0, 0], "rotate": [0, 0, 90], "scale": [2, 2, 2], "world_position": [0, 0, 0]},
            response,
        )
        self._assert_vectors({"translate": [-1.5, 0, 0], "rotate": [0, 0, 90], "scale": [2, 2, 2]}, written)
        self._assert_vectors({"translate": [-100, 0, 0], "rotate": [0, 0, 0], "scale": [1, 1, 1]}, restored)
        # A prim in an instance names that instance, and an asset-side prim names no instance.
        self.assertEqual(
            (_INSTANCE, "/RootNode/meshes/mesh_BAC90CAA733B0859"), (response["instance_path"], response["model_path"])
        )
        self.assertEqual(
            (None, "/RootNode/meshes/mesh_BAC90CAA733B0859"), (written["instance_path"], written["model_path"])
        )

    async def test_set_prim_xform_refuses_what_the_viewport_cannot_move_and_an_edit_target_the_game_skips(self):
        # Arrange: the edit target is the project layer, which the game does not read.
        stage = self.context.get_stage()
        layers_before = {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}

        for prim_path, refusal in (
            (_INSTANCE, "cannot be moved in the viewport"),
            ("/RootNode/meshes/mesh_BAC90CAA733B0859", "cannot be moved in the viewport"),
            ("/RootNode/instances/inst_0AB745B8BEE1F16B_0/mesh", "cannot be moved in the viewport"),
            (f"{_INSTANCE_PART}/XForms/Root/Cube", "is not the mod layer"),
        ):
            with self.subTest(prim_path=prim_path):
                # Act
                response = await send_request(
                    "PUT",
                    f"{self.service.prefix}/{quote(prim_path, safe='')}/xform",
                    json={"translate": [0, 0, 10]},
                    raw_response=True,
                )

                # Assert
                self.assertEqual(response.status_code, 422, msg=response.text)
                self.assertIn(refusal, response.text)
                self.assertEqual(
                    layers_before, {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                )

    def _edit_the_mod_layer(self) -> str:
        """Make the mod layer the edit target, as the Toolkit does once a project is open, and return its path."""
        stage = self.context.get_stage()
        mod = next(layer for layer in stage.GetLayerStack() if layer.identifier.endswith(_MOD_LAYER))
        stage.SetEditTarget(mod)
        return str(Path(mod.realPath))

    def _assert_vectors(self, expected: dict[str, list[float]], actual: dict) -> None:
        """Assert each named vector matches to a millionth."""
        for name, vector in expected.items():
            self.assertEqual(len(vector), len(actual[name]), msg=name)
            for expected_value, actual_value in zip(vector, actual[name]):
                self.assertAlmostEqual(expected_value, actual_value, places=6, msg=name)

    async def test_focus_in_viewport_with_prims_the_viewport_cannot_frame_returns_422(self):
        """Refuse a missing prim, and a prim that the window's Focus in Viewport action refuses, wherever it is listed."""
        # Arrange: a material and a group draw nothing, and the last instance does not exist.
        material = "/RootNode/Looks/mat_BC868CE5A075ABB1"
        group = "/RootNode/instances"
        missing = "/RootNode/instances/inst_0000000000000000_0"
        test_cases = [
            # (the refused prim, the refusal, the requested prims: before or after an instance that can be framed)
            (material, FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED, [material, _FRAMEABLE_INSTANCE]),
            (group, FOCUS_IN_VIEWPORT_TOOLTIP_DISABLED, [_FRAMEABLE_INSTANCE, group]),
            (missing, "The prim path does not exist in the current stage", [_FRAMEABLE_INSTANCE, missing]),
        ]

        for prim_path, refusal, prim_paths in test_cases:
            with self.subTest(title=prim_path):
                # Act: ask to frame the prims.
                response = await send_request(
                    "PUT", f"{self.service.prefix}/focus", json={"prim_paths": prim_paths}, raw_response=True
                )

                # Assert: the whole request is refused, naming the prim, not the instance under it.
                self.assertEqual(response.status_code, 422, msg=response.text)
                self.assertRegex(
                    response.json()["detail"][0]["msg"], rf"{re.escape(refusal)}: {re.escape(prim_path)}( |$)"
                )

    async def test_focus_in_viewport_with_each_viewport_answer_returns_its_status(self):
        """Answer 422 without a viewport, as in the headless Toolkit, 500 when its camera could not move, else OK."""
        focus_request = {"prim_paths": [_FRAMEABLE_INSTANCE]}
        test_cases = [
            # (title, the viewport's answer, or None for no Remix window, the status, the answer or refusal)
            (
                "headless",
                None,
                422,
                "Nothing was framed: no viewport shows the project. The headless Toolkit has none.",
            ),
            (
                "camera that cannot move",
                False,
                500,
                "Nothing was framed: the viewport could not move its camera. See the Kit log for the cause.",
            ),
            ("framed", True, 200, "OK"),
        ]

        for title, framed, status, body in test_cases:
            with self.subTest(title=title):
                # Arrange: answer as the Remix window's viewport would; this test app has no window.
                subscription = None
                if framed is not None:
                    subscription = _get_event_manager_instance().subscribe_global_custom_event(
                        GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value,
                        lambda _paths, _context_name, framed=framed: framed,
                    )

                try:
                    # Act
                    response = await send_request(
                        "PUT", f"{self.service.prefix}/focus", json=focus_request, raw_response=True
                    )
                finally:
                    # Releasing the subscription ends it, even when a failure's traceback keeps this frame alive.
                    del subscription

                # Assert
                self.assertEqual(status, response.status_code, msg=response.text)
                self.assertEqual(body, response.json() if status == 200 else response.json()["detail"])

    async def test_focus_in_viewport_waits_for_the_modding_tab_before_framing(self):
        """Ask the window to show its Modding tab, and frame once the layout it loads is done."""
        events = []

        async def load_layout():
            await asyncio.sleep(0)
            events.append("layout loaded")

        def show(layout, context_name):
            events.append(("show", layout, context_name))
            return asyncio.ensure_future(load_layout())

        def frame(prim_paths, context_name):
            events.append(("frame", prim_paths, context_name))
            return True

        # Arrange: answer as the Remix window would; this test app has no window.
        event_manager = _get_event_manager_instance()
        show_subscription = event_manager.subscribe_global_custom_event(GlobalEventNames.OPEN_WORKSPACE.value, show)
        frame_subscription = event_manager.subscribe_global_custom_event(
            GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value, frame
        )

        try:
            # Act
            response = await send_request(
                "PUT", f"{self.service.prefix}/focus", json={"prim_paths": [_FRAMEABLE_INSTANCE]}, raw_response=True
            )
        finally:
            # Releasing the subscriptions ends them, even when a failure's traceback keeps this frame alive.
            del show_subscription, frame_subscription

        # Assert
        self.assertEqual(200, response.status_code, msg=response.text)
        self.assertEqual(
            [("show", LayoutFiles.WORKSPACE_PAGE, ""), "layout loaded", ("frame", [_FRAMEABLE_INSTANCE], "")],
            events,
        )

    @staticmethod
    def _as_local_paths(response: dict) -> dict:
        """Spell each texture of a textures response as a local path, the way the expected values are built."""
        return {"textures": [[prim_path, str(Path(texture))] for prim_path, texture in response["textures"]]}
