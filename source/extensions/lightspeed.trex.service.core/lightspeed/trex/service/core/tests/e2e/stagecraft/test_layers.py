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

from pathlib import Path

import omni.kit.usd.layers as _layers
import omni.usd
from omni.flux.utils.common.api import send_request
from omni.flux.utils.tests.context_managers import open_test_project
from omni.flux.utils.widget.resources import get_test_data
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import open_stage
from omni.services.core import main
from pxr import Sdf, Usd

from lightspeed.trex.service.core.routes.stagecraft.layers import LayerManagerService


class TestLayerManagerService(AsyncTestCase):
    # Before running each test
    async def setUp(self):
        self.project_path = get_test_data("usd/project_example/combined.usda")

        self.context = omni.usd.get_context()
        await open_stage(self.project_path)

        # Register the service in the app
        self.service = LayerManagerService()
        main.register_router(router=self.service.router, prefix=self.service.prefix)

    # After running each test
    async def tearDown(self):
        main.deregister_router(router=self.service.router, prefix=self.service.prefix)

        self.service = None

        if self.context.can_close_stage():
            await self.context.close_stage_async()

        self.context = None
        self.project_path = None

    async def test_get_layers_no_args_returns_project_layers(self):
        # Arrange
        project_dir = Path(get_test_data("usd/project_example"))

        # Act
        response = await send_request("GET", f"{self.service.prefix}/")

        # Assert
        self.assertEqual(
            str(response).lower(),
            str(
                {
                    "layers": [
                        {
                            "layer_id": str(project_dir / "combined.usda"),
                            "layer_type": "workfile",
                            "muted": False,
                            "children": [
                                {
                                    "layer_id": str(project_dir / "replacements.usda"),
                                    "layer_type": "replacement",
                                    "muted": False,
                                    "children": [
                                        {
                                            "layer_id": str(project_dir / "transfer_workflow_target.usda"),
                                            "layer_type": None,
                                            "muted": False,
                                            "children": [],
                                        },
                                        {
                                            "layer_id": str(project_dir / "transfer_workflow_particle_overrides.usda"),
                                            "layer_type": None,
                                            "muted": False,
                                            "children": [],
                                        },
                                        {
                                            "layer_id": str(
                                                project_dir / "transfer_workflow_second_particle_overrides.usda"
                                            ),
                                            "layer_type": None,
                                            "muted": False,
                                            "children": [],
                                        },
                                    ],
                                },
                                {
                                    "layer_id": str(project_dir / "deps" / "captures" / "capture.usda"),
                                    "layer_type": "capture",
                                    "muted": False,
                                    "children": [],
                                },
                            ],
                        }
                    ]
                }
            ).lower(),
        )

    async def test_get_layers_layer_types_args_returns_project_layers_of_type(self):
        # Arrange
        project_dir = Path(get_test_data("usd/project_example"))

        # Act
        response = await send_request("GET", f"{self.service.prefix}/?layer_types=workfile&layer_types=replacement")

        # Assert
        layers = response.get("layers") or []
        self.assertEqual(
            str(sorted(layers, key=lambda i: i.get("layer_id"))).lower(),  # Sort the layers to remove flakiness
            str(
                [
                    {
                        "layer_id": str(project_dir / "combined.usda"),
                        "layer_type": "workfile",
                        "muted": False,
                        "children": [],
                    },
                    {
                        "layer_id": str(project_dir / "replacements.usda"),
                        "layer_type": "replacement",
                        "muted": False,
                        "children": [],
                    },
                ]
            ).lower(),
        )

    async def test_get_layers_layer_count_args_returns_n_project_layers(self):
        # Arrange
        project_dir = Path(get_test_data("usd/project_example"))

        # Act
        response = await send_request("GET", f"{self.service.prefix}/?layer_types=workfile&layer_count=1")

        # Assert
        self.assertEqual(
            str(response).lower(),
            str(
                {
                    "layers": [
                        {
                            "layer_id": str(project_dir / "combined.usda"),
                            "layer_type": "workfile",
                            "muted": False,
                            "children": [],
                        }
                    ]
                }
            ).lower(),
        )

    async def test_get_layers_without_a_project_is_refused(self):
        """Listing layers with no project open is refused with the reason, with or without a layer type filter."""
        # Arrange
        await self.context.close_stage_async()

        for query in ("", "?layer_types=replacement"):
            with self.subTest(title=query or "no filter"):
                # Act
                response = await send_request("GET", f"{self.service.prefix}/{query}", raw_response=True)

                # Assert
                self.assertEqual(response.status_code, 422, msg=response.text)
                self.assertIn("No project is open", response.text)

    async def test_get_sublayers_returns_layer_sublayers(self):
        # Arrange
        project_dir = Path(get_test_data("usd/project_example"))
        project_layer = (project_dir / "combined.usda").as_posix().replace("/", "%2F")

        # Act
        response = await send_request("GET", f"{self.service.prefix}/{project_layer}/sublayers")

        # Assert
        self.assertEqual(
            str(response).lower(),
            str(
                {
                    "layers": [
                        {
                            "layer_id": str(project_dir / "replacements.usda"),
                            "layer_type": "replacement",
                            "muted": False,
                            "children": [],
                        },
                        {
                            "layer_id": str(project_dir / "deps" / "captures" / "capture.usda"),
                            "layer_type": "capture",
                            "muted": False,
                            "children": [],
                        },
                    ],
                }
            ).lower(),
        )

    async def test_get_sublayers_no_stage_in_named_context_returns_422(self):
        """Reject a sublayer request when only another USD context has an open stage."""
        # Arrange
        context_name = "layer_manager_no_stage"
        context = omni.usd.create_context(context_name)
        self.addCleanup(omni.usd.destroy_context, context_name)
        service = LayerManagerService(context_name=context_name)
        prefix = "/no-stage/layers"
        main.register_router(router=service.router, prefix=prefix)
        self.addCleanup(main.deregister_router, router=service.router, prefix=prefix)
        project_layer = Path(self.project_path).as_posix().replace("/", "%2F")
        self.assertIsNone(context.get_stage())
        self.assertIsNotNone(self.context.get_stage())

        # Act
        response = await send_request("GET", f"{prefix}/{project_layer}/sublayers", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 422, msg=response.text)
        self.assertIn("No stage is open", response.text)

    async def test_mute_layer_named_context_listings_report_mute_and_unmute(self):
        """Read back explicit layer mute state through every listing in the service's USD context."""
        context_name = "layer_manager_mute_readback"
        context = omni.usd.create_context(context_name)
        self.addCleanup(omni.usd.destroy_context, context_name)
        service = LayerManagerService(context_name=context_name)
        prefix = "/mute-readback/layers"
        main.register_router(router=service.router, prefix=prefix)
        self.addCleanup(main.deregister_router, router=service.router, prefix=prefix)

        project_dir = Path(get_test_data("usd/project_example"))
        replacement_path = project_dir / "replacements.usda"
        project_layer = (project_dir / "combined.usda").as_posix().replace("/", "%2F")
        replacement_layer = replacement_path.as_posix().replace("/", "%2F")
        expected_children = {
            "transfer_workflow_target.usda",
            "transfer_workflow_particle_overrides.usda",
            "transfer_workflow_second_particle_overrides.usda",
        }

        try:
            await context.open_stage_async(self.project_path)
            for muted in (True, False):
                with self.subTest(title=f"muted={muted}"):
                    response = await send_request(
                        "PUT", f"{prefix}/{replacement_layer}/mute", json={"value": muted}, raw_response=True
                    )
                    self.assertEqual(response.status_code, 200, msg=response.json())

                    response = await send_request("GET", f"{prefix}/")
                    replacement = response["layers"][0]["children"][0]
                    self.assertEqual(Path(replacement["layer_id"]), replacement_path)
                    self.assertEqual(replacement["muted"], muted)
                    self.assertEqual(
                        {Path(child["layer_id"]).name for child in replacement["children"]}, expected_children
                    )
                    self.assertTrue(all(child["muted"] is False for child in replacement["children"]))

                    response = await send_request("GET", f"{prefix}/?layer_types=replacement")
                    self.assertEqual(len(response["layers"]), 1)
                    self.assertEqual(Path(response["layers"][0]["layer_id"]), replacement_path)
                    self.assertEqual(response["layers"][0]["muted"], muted)

                    response = await send_request("GET", f"{prefix}/{project_layer}/sublayers")
                    self.assertEqual(Path(response["layers"][0]["layer_id"]), replacement_path)
                    self.assertEqual(response["layers"][0]["muted"], muted)

                    response = await send_request("GET", f"{prefix}/{replacement_layer}/sublayers")
                    self.assertEqual({Path(child["layer_id"]).name for child in response["layers"]}, expected_children)
                    self.assertTrue(all(child["muted"] is False for child in response["layers"]))

                    # The same layers in the default stage must retain their independent mute state.
                    response = await send_request("GET", f"{self.service.prefix}/?layer_types=replacement")
                    self.assertIs(response["layers"][0]["muted"], False)
        finally:
            if context.can_close_stage():
                await context.close_stage_async()

    async def test_get_layer_types_returns_expected_layer_types(self):
        # Arrange
        pass

        # Act
        response = await send_request("GET", f"{self.service.prefix}/types")

        # Assert
        self.assertEqual(
            response, {"layer_types": ["autoupscale", "capture_baker", "capture", "replacement", "workfile"]}
        )

    async def test_get_edit_target_returns_expected_edit_target(self):
        # Arrange
        expected_target = Path(get_test_data("usd/project_example/replacements.usda"))

        target_layer = Sdf.Layer.FindOrOpen(expected_target.as_posix())
        self.context.get_stage().SetEditTarget(Usd.EditTarget(target_layer))

        # Act
        response = await send_request("GET", f"{self.service.prefix}/target")

        # Assert
        self.assertEqual(str(response).lower(), str({"layer_id": str(expected_target)}).lower())

    async def test_set_edit_target_refuses_a_project_layer_outside_the_mod(self):
        """Keep a project layer outside the mod from becoming the authoring layer."""
        # A copy of the project: the test adds a sublayer to its root layer.
        async with open_test_project("usd/project_example/combined.usda", context_name=""):
            stage = self.context.get_stage()
            outside = Sdf.Layer.CreateAnonymous("outside-mod.usda")
            stage.GetRootLayer().subLayerPaths.insert(0, outside.identifier)
            before = stage.GetEditTarget().GetLayer()

            # Being in the project is insufficient: the game only reads replacement layers.
            response = await send_request(
                "PUT", f"{self.service.prefix}/target/{outside.identifier}", raw_response=True
            )

            self.assertEqual(422, response.status_code, msg=response.text)
            self.assertIn("Setting the sublayer as edit target is not allowed", response.text)
            self.assertEqual(before, stage.GetEditTarget().GetLayer())

    async def test_layer_manipulations_should_work_as_expected(self):
        stage = self.context.get_stage()

        project_dir = Path(get_test_data("usd/project_example"))
        new_layer_path_01 = project_dir / "new_layer_01.usda"
        new_layer_path_02 = project_dir / "new_layer_02.usda"
        mod_layer_path = project_dir / "replacements.usda"
        transfer_workflow_layers = [
            "./transfer_workflow_target.usda",
            "./transfer_workflow_particle_overrides.usda",
            "./transfer_workflow_second_particle_overrides.usda",
        ]

        # Clean up previous tests
        new_layer_path_01.unlink(missing_ok=True)
        new_layer_path_02.unlink(missing_ok=True)

        try:
            # CREATE SUBLAYER
            response = await send_request(
                "POST",
                f"{self.service.prefix}/",
                json={
                    "layer_path": str(new_layer_path_01),
                    "layer_type": "autoupscale",
                    "parent_layer_id": str(mod_layer_path),
                },
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            response = await send_request(
                "POST",
                f"{self.service.prefix}/",
                json={
                    "layer_path": str(new_layer_path_02),
                    "sublayer_position": 0,
                    "set_edit_target": True,
                    "parent_layer_id": str(mod_layer_path),
                },
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")
            self.assertEqual(
                self.context.get_stage().GetEditTarget().GetLayer().realPath.lower(), str(new_layer_path_02).lower()
            )

            mod_layer = self.context.get_stage().GetLayerStack()[2]  # replacements.usda
            self.assertListEqual(
                list(mod_layer.subLayerPaths),
                ["./new_layer_02.usda", *transfer_workflow_layers, "./new_layer_01.usda"],
            )

            # MOVE SUBLAYER
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/{str(new_layer_path_02)}/move",
                json={
                    "current_parent_layer_id": str(mod_layer_path),
                    "new_parent_layer_id": str(new_layer_path_01),
                },
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            mod_layer = self.context.get_stage().GetLayerStack()[2]  # replacements.usda
            new_layer_01 = Sdf.Layer.FindOrOpen(str(new_layer_path_01))
            self.assertListEqual(list(mod_layer.subLayerPaths), [*transfer_workflow_layers, "./new_layer_01.usda"])
            self.assertListEqual(list(new_layer_01.subLayerPaths), ["./new_layer_02.usda"])

            # LOCK SUBLAYER
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/{str(new_layer_path_01)}/lock",
                json={"value": True},
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            state = _layers.get_layers(self.context).get_layers_state()
            self.assertTrue(state.is_layer_locked(new_layer_path_01.as_posix()))
            self.assertFalse(state.is_layer_locked(new_layer_path_02.as_posix()))  # in USD, lock state is not inherited

            # MUTE SUBLAYER
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/{str(new_layer_path_01)}/mute",
                json={"value": True},
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            self.assertTrue(stage.IsLayerMuted(new_layer_path_01.as_posix()))
            self.assertFalse(stage.IsLayerMuted(new_layer_path_02.as_posix()))  # in USD, mute state is not inherited

            # SET SUBLAYER AS EDIT TARGET
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/target/{str(mod_layer_path)}",
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")
            self.assertEqual(
                self.context.get_stage().GetEditTarget().GetLayer().realPath.lower(), str(mod_layer_path).lower()
            )

            # SAVE SUBLAYER
            response = await send_request(
                "POST",
                f"{self.service.prefix}/{str(new_layer_path_01)}/save",
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")
            self.assertNotIn(
                new_layer_path_01.as_posix().lower(),
                [i.lower() for i in _layers.get_layers_state().get_dirty_layer_identifiers()],
            )

            # REMOVE SUBLAYER
            response = await send_request(
                "DELETE",
                f"{self.service.prefix}/{str(new_layer_path_01)}",
                json={"parent_layer_id": str(mod_layer_path)},
                raw_response=True,
            )

            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            mod_layer = self.context.get_stage().GetLayerStack()[2]  # replacements.usda
            self.assertListEqual(list(mod_layer.subLayerPaths), transfer_workflow_layers)
        finally:
            # Clean up
            new_layer_path_01.unlink(missing_ok=True)
            new_layer_path_02.unlink(missing_ok=True)
