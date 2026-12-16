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

__all__ = ["TestAutoSaveAfterEdits"]

import asyncio
import os
import stat
from pathlib import Path
from urllib.parse import quote

import carb.settings
import omni.kit.app
import omni.kit.commands
import omni.kit.undo
import omni.usd
from lightspeed.trex.service.core.routes.stagecraft.assets import AssetReplacementsService
from lightspeed.trex.service.core.routes.stagecraft.layers import LayerManagerService
from lightspeed.trex.service.core.routes.stagecraft.lights import LightsService
from lightspeed.trex.service.core.routes.stagecraft.materials import MaterialsService
from lightspeed.trex.service.core.routes.stagecraft.tags import TagsService
from lightspeed.trex.service.core.routes.stagecraft.textures import TextureReplacementsService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING, save_project, save_stagecraft_project
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.kit.usd.layers import get_layers
from omni.services.core import main
from pxr import Sdf

_TEST_PROJECT = "usd/project_example/combined.usda"
_MOD_LAYER_FILENAME = "replacements.usda"
_CAPTURE_MATERIAL = "/RootNode/Looks/mat_BC868CE5A075ABB1"
_DIFFUSE_INPUT = f"{_CAPTURE_MATERIAL}/Shader.inputs:diffuse_texture"
_ROUGHNESS_INPUT = f"{_CAPTURE_MATERIAL}/Shader.inputs:reflection_roughness_constant"
_MOD_CUBE = "/RootNode/meshes/mesh_BAC90CAA733B0859/ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Root/Cube"


def _project_directory(project_url: OmniUrl) -> Path:
    """The folder of the opened copy of the test project."""
    return Path(OmniUrl(project_url.parent_url).path)


def _mesh(asset_hash: str) -> str:
    """A captured mesh of the test project, as a URL path segment."""
    return quote(f"/RootNode/meshes/mesh_{asset_hash}/mesh", safe="")


async def _settle() -> None:
    """Let Kit handle the layer events an edit or a save raised."""
    for _ in range(2):
        await omni.kit.app.get_app().next_update_async()


def _keep_muteness_in_the_root_layer() -> None:
    """Turn on global layer muteness, which save_global_muteness turns on when a project opens in the apps.

    In this test app its handler runs before Kit's own handling of the open, which leaves the scope off.
    """
    get_layers().get_layers_state().set_muteness_scope(True)


class TestAutoSaveAfterEdits(AsyncTestCase):
    """The routes that change the stage save the project when auto-save is on, and only then."""

    async def setUp(self):
        """Serve the layer, asset, texture, tag, light and material routes, noting auto-save to put it back."""
        self.layer_service = LayerManagerService()
        self.asset_service = AssetReplacementsService()
        self.texture_service = TextureReplacementsService()
        self.tag_service = TagsService(context_name="")
        self.light_service = LightsService(context_name="")
        self.material_service = MaterialsService(context_name="")
        self.services = [
            self.layer_service,
            self.asset_service,
            self.texture_service,
            self.tag_service,
            self.light_service,
            self.material_service,
        ]
        for service in self.services:
            main.register_router(router=service.router, prefix=service.prefix)
        self.stage_core = Setup("")
        self.auto_save_before = carb.settings.get_settings().get_as_bool(AUTO_SAVE_SETTING)

    async def tearDown(self):
        """Stop serving the routes and put auto-save back as it was."""
        carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, self.auto_save_before)
        for service in self.services:
            main.deregister_router(router=service.router, prefix=service.prefix)
        self.services = None
        self.layer_service = None
        self.asset_service = None
        self.texture_service = None
        self.tag_service = None
        self.light_service = None
        self.material_service = None
        self.stage_core = None

    def _edit_requests(self, project_directory: Path) -> dict[str, tuple[str, str, dict]]:
        """One valid call to each route whose change has to be saved, each applying to what the one before left.

        `set_edit_target_layer` is left out: it leaves nothing to save. A mute leaves the muteness record Kit writes
        into the root layer an update later.

        Returns:
            The HTTP method, endpoint and JSON body of each call, by operation.
        """
        layers = self.layer_service.prefix
        assets = self.asset_service.prefix
        textures = self.texture_service.prefix
        tags = self.tag_service.prefix
        lights = self.light_service.prefix
        materials = self.material_service.prefix
        mod = project_directory / _MOD_LAYER_FILENAME
        added = project_directory / "added.usda"
        cube = project_directory / "ingested_assets" / "output" / "good" / "cube.usda"
        texture = project_directory / "ingested_assets" / "output" / "good" / "Bricks092-PNG_Color.a.rtex.dds"
        tag_name = "crates"
        renamed_tag_name = "empty_crates"
        tagged_prim_path = "/RootNode/meshes/mesh_CED45075A077A49A"
        light_path = f"{tagged_prim_path}/SphereLight"
        return {
            "create_layer": ("POST", f"{layers}/", {"layer_path": str(added), "parent_layer_id": str(mod)}),
            "move_layer": (
                "PUT",
                f"{layers}/{added}/move",
                {"current_parent_layer_id": str(mod), "new_parent_layer_id": str(mod), "layer_index": 0},
            ),
            "append_prim_reference_file_path": (
                "POST",
                f"{assets}/{_mesh('CED45075A077A49A')}/file-paths",
                {"asset_file_path": str(cube), "force": False},
            ),
            "replace_prim_reference_file_path": (
                "PUT",
                f"{assets}/{_mesh('0AB745B8BEE1F16B')}/file-paths",
                {"asset_file_path": str(cube), "force": False},
            ),
            "override_textures": (
                "PUT",
                f"{textures}/",
                {"force": False, "textures": [[_DIFFUSE_INPUT, str(texture)]]},
            ),
            "create_tag": ("POST", f"{tags}/", {"tag_name": tag_name}),
            "assign_prims_to_tag": (
                "POST",
                f"{tags}/{tag_name}/prims",
                {"prim_paths": [tagged_prim_path]},
            ),
            "unassign_prims_from_tag": (
                "DELETE",
                f"{tags}/{tag_name}/prims",
                {"prim_paths": [tagged_prim_path]},
            ),
            "rename_tag": ("PUT", f"{tags}/{tag_name}", {"new_name": renamed_tag_name}),
            "delete_tag": ("DELETE", f"{tags}/{renamed_tag_name}", {}),
            "create_lights": (
                "POST",
                f"{lights}/",
                {"lights": [{"parent_path": tagged_prim_path, "light_type": "SphereLight"}]},
            ),
            "set_light_properties": ("PUT", f"{lights}/", {"lights": [{"light_path": light_path, "intensity": 5.0}]}),
            "set_prim_xform": (
                "PUT",
                f"{assets}/{quote('/RootNode/instances/inst_CED45075A077A49A_0/SphereLight', safe='')}/xform",
                {"translate": [0.0, 0.0, 10.0]},
            ),
            # Sets the capture material's roughness in the mod, which is then saved only with auto-save on.
            "set_material_inputs": (
                "PUT",
                f"{materials}/inputs",
                {"inputs": [[_ROUGHNESS_INPUT, 0.25]]},
            ),
            "create_prim_material": (
                "POST",
                f"{assets}/{quote(_MOD_CUBE, safe='')}/material",
                {"translucent": False},
            ),
            "remove_prim_material": (
                "DELETE",
                f"{assets}/{quote(_MOD_CUBE, safe='')}/material",
                {},
            ),
            "set_material_type": (
                "PUT",
                f"{assets}/{_mesh('CED45075A077A49A')}/material-type",
                {"translucent": True},
            ),
            "delete_lights": ("DELETE", f"{lights}/", {"light_paths": [light_path]}),
            "mute_layer": ("PUT", f"{layers}/{added}/mute", {"value": True}),
            "lock_layer": ("PUT", f"{layers}/{added}/lock", {"value": True}),
            "remove_layer": ("DELETE", f"{layers}/{added}", {"parent_layer_id": str(mod)}),
            # Last: muting the mod layer moves the edit target to the root layer.
            "mute_layer on the mod layer": ("PUT", f"{layers}/{mod}/mute", {"value": True}),
        }

    async def _changes_left_unsaved_by_each_edit(self, project_directory: Path) -> dict[str, bool]:
        """Run each edit route from a saved project and say, per route, whether it left what a project switch refuses
        over: layers with unsaved edits or Kit's pending-edit flag."""
        unsaved = {}
        for operation, (method, endpoint, body) in self._edit_requests(project_directory).items():
            if self.stage_core.has_unsaved_changes():
                await self.stage_core.save_async()
            await _settle()
            if operation == "set_material_inputs":
                path = _ROUGHNESS_INPUT
                mod = Sdf.Layer.FindOrOpen(str(project_directory / _MOD_LAYER_FILENAME))
                previous = mod.GetAttributeAtPath(path)
                before_value = previous.default if previous else None
            response = await send_request(method, endpoint, json=body, raw_response=True)
            self.assertEqual(response.status_code, 200, msg=f"{operation}: {response.text}")
            if operation == "set_material_inputs":
                # Read the file at the answer, before any Kit update: an auto-save must be on disk when the route
                # answers. A new anonymous layer reads the file, not USD's cached layer.
                saved = Sdf.Layer.OpenAsAnonymous(str(project_directory / _MOD_LAYER_FILENAME))
                stored = saved.GetAttributeAtPath(path)
                live = mod.GetAttributeAtPath(path).default
                self.assertEqual(0.25, live)
                self.assertNotEqual(before_value, live)
                expected = 0.25 if carb.settings.get_settings().get_as_bool(AUTO_SAVE_SETTING) else before_value
                self.assertEqual(expected, stored.default if stored else None)
            await _settle()
            unsaved[operation] = self.stage_core.has_unsaved_changes()
        return unsaved

    async def test_edit_routes_with_auto_save_on_or_off_save_only_when_enabled(self):
        """Every route that changes the stage saves the project only with auto-save on."""
        for auto_save in (True, False):
            with self.subTest(title=f"auto_save={auto_save}"):
                async with open_test_project(_TEST_PROJECT) as project_url:
                    # Arrange: edit the mod layer, as the Toolkit does once a project is open; light changes and
                    # additions refuse an edit target outside the mod layer and its sublayers.
                    carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, auto_save)
                    _keep_muteness_in_the_root_layer()
                    mod = Sdf.Layer.FindOrOpen(str(_project_directory(project_url) / _MOD_LAYER_FILENAME))
                    omni.usd.get_context("").get_stage().SetEditTarget(mod)

                    # Act
                    unsaved = await self._changes_left_unsaved_by_each_edit(_project_directory(project_url))

                    # Assert
                    self.assertEqual(unsaved, dict.fromkeys(unsaved, not auto_save))

    async def test_refused_edit_with_auto_save_on_saves_nothing(self):
        """A route that refuses a change leaves the project's unsaved changes unsaved."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, True)
            omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/Unsaved")

            # Act
            response = await send_request(
                "PUT",
                f"{self.texture_service.prefix}/",
                json={
                    "force": True,
                    "textures": [[_DIFFUSE_INPUT, "C:/missing/new.dds"]],
                    "expected_current_textures": [[_DIFFUSE_INPUT, "C:/stale/value.dds"]],
                },
                raw_response=True,
            )

            # Assert
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertTrue(self.stage_core.has_dirty_layers())

    async def test_failed_save_with_auto_save_on_says_the_change_was_applied(self):
        """When the save after an edit fails, the reply says the change is in the project but not saved."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange: edit the mod layer, which reference writes require, then make its file read-only.
            carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, True)
            stage = omni.usd.get_context().get_stage()
            stage.SetEditTarget(Sdf.Layer.FindOrOpen(str(_project_directory(project_url) / _MOD_LAYER_FILENAME)))
            target = stage.GetEditTarget().GetLayer().realPath
            os.chmod(target, stat.S_IREAD)
            method, endpoint, body = self._edit_requests(_project_directory(project_url))[
                "append_prim_reference_file_path"
            ]
            try:
                # Act
                response = await send_request(method, endpoint, json=body, raw_response=True)
            finally:
                os.chmod(target, stat.S_IREAD | stat.S_IWRITE)

            # Assert
            self.assertEqual(response.status_code, 500, msg=response.text)
            self.assertIn("applied", response.text)
            self.assertIn("saving", response.text)
            self.assertTrue(self.stage_core.has_dirty_layers())
            # The appended reference stays in the project, unsaved.
            self.assertIn(Path(body["asset_file_path"]).name, Sdf.Layer.Find(target).ExportToString())

    async def test_project_save_after_an_undo_waits_for_the_changes_the_undo_sets_off(self):
        """Code mode saves the project after it undoes a failed block. That save waits for what the undo sets off on a
        later update, the root layer's record of the undone mute, so nothing is left unsaved."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange
            _keep_muteness_in_the_root_layer()
            layers = self.layer_service.prefix
            mod = _project_directory(project_url) / _MOD_LAYER_FILENAME
            added = _project_directory(project_url) / "added.usda"
            await send_request("POST", f"{layers}/", json={"layer_path": str(added), "parent_layer_id": str(mod)})
            await send_request("PUT", f"{layers}/{added}/mute", json={"value": True})
            # Saved, as a block's calls are with auto-save on: the undo is the only change left to save.
            await _settle()
            await self.stage_core.save_async()
            omni.kit.undo.undo()

            # Act
            await save_stagecraft_project()
            await _settle()

            # Assert
            self.assertFalse(self.stage_core.has_unsaved_changes())

    async def test_cancelled_project_save_still_saves_before_the_cancellation_reaches_the_caller(self):
        """A save cancelled while it waits for a mute's record still saves, so the change it was called for is not left
        unsaved."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange
            _keep_muteness_in_the_root_layer()
            omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/Unsaved")
            # A mute makes the save wait: Kit writes its record into the root layer on a later update.
            capture = _project_directory(project_url) / "deps" / "captures" / "capture.usda"
            omni.kit.commands.execute("SetLayerMuteness", layer_identifier=str(capture), muted=True)
            save = asyncio.ensure_future(save_project(""))
            # Let the save start; no update passes, so Kit has not written the record yet.
            await asyncio.sleep(0)

            # Act
            save.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await save

            # Assert
            self.assertFalse(self.stage_core.has_dirty_layers())
