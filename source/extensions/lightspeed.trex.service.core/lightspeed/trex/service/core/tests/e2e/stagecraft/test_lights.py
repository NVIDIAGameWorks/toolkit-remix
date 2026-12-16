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

__all__ = ["TestLightsService"]

from pathlib import Path
from unittest.mock import patch

import carb
import carb.settings
import omni.kit.undo
import omni.usd
from lightspeed.trex.service.core.routes.stagecraft.lights import LightsService
from lightspeed.trex.service.core.routes.stagecraft.stage import StageService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.kit.usd.layers import LayerUtils
from omni.services.core import main
from pxr import Sdf

_TEST_PROJECT = "usd/project_example/combined.usda"
_MOD_LAYER = "replacements.usda"
_MOD_SUBLAYER = "transfer_workflow_target.usda"
_GAME_LIGHT = "/RootNode/lights/light_9907D0B07D040077"
_CAPTURE_LAYER = "deps/captures/capture.usda"
_GAME_LIGHT_INTENSITY = 39692.390625
_OTHER_GAME_LIGHTS = ["/RootNode/lights/light_EDF9B59568FD1142", "/RootNode/lights/light_0FBF0D906770A019"]
_LIGHTING_ASSET = "/RootNode/meshes/mesh_CED45075A077A49A"
_TANK_A = f"{_LIGHTING_ASSET}/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA"
_TANK_B = f"{_LIGHTING_ASSET}/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankB"
_WORKFLOW_LIGHT = "/RootNode/meshes/mesh_FEE1DEADF00D0001/TransferWorkflowLight"
_EMPTY_ASSET = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"
_TANK_A_COPY = (
    "/RootNode/instances/inst_CED45075A077A49A_0/ref_e58b2a90258740278bd55cd166bf7ba3/Klab_A/PrimaryLights/TankA"
)


def _layer(project_url: OmniUrl, relative_path: str) -> Sdf.Layer:
    """A layer of the open test project, by its path relative to the project file."""
    return Sdf.Layer.FindOrOpen(str(Path(OmniUrl(project_url.parent_url).path) / relative_path))


def _reasons(response) -> str:
    """What a refusal says, without the request body FastAPI echoes back in a validation error."""
    detail = response.json()["detail"]
    if isinstance(detail, str):
        return detail
    return "; ".join(f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in detail)


class TestLightsService(AsyncTestCase):
    """List, change, add and delete lights through their public routes, as the game reads them."""

    async def setUp(self):
        """Serve the light and stage routes before opening a project, with auto-save disabled."""
        self.context = omni.usd.get_context("")
        self.service = LightsService(context_name="")
        main.register_router(router=self.service.router, prefix=self.service.prefix)
        self.stage_service = StageService(context_name="")
        main.register_router(router=self.stage_service.router, prefix=self.stage_service.prefix)
        self.auto_save_before = carb.settings.get_settings().get_as_bool(AUTO_SAVE_SETTING)
        carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, False)
        omni.kit.undo.clear_stack()

    async def tearDown(self):
        """Stop serving the routes and restore auto-save and the undo history."""
        carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, self.auto_save_before)
        main.deregister_router(router=self.service.router, prefix=self.service.prefix)
        main.deregister_router(router=self.stage_service.router, prefix=self.stage_service.prefix)
        omni.kit.undo.clear_stack()
        self.service = None
        self.stage_service = None
        self.context = None

    async def test_list_lights_returns_the_lights_the_game_draws_with_the_values_it_uses(self):
        """The listing holds game and asset lights with the values the game uses and where each comes from."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            # List every light.
            lights = await self._list()

            # The three captured lights and the three lights inside models, but no copy under an instance.
            self.assertEqual([_GAME_LIGHT, *_OTHER_GAME_LIGHTS, _TANK_A, _TANK_B, _WORKFLOW_LIGHT], list(lights))
            # A captured light, a light from an asset's file, and one the project added.
            self.assertEqual(
                ["game", "asset", "project"],
                [lights[path]["source"] for path in (_GAME_LIGHT, _TANK_A, _WORKFLOW_LIGHT)],
            )
            # The captured light authors only legacy names: the game uses their values, and its defaults elsewhere.
            game_light = lights[_GAME_LIGHT]
            self.assertEqual("SphereLight", game_light["light_type"])
            self.assertEqual(_GAME_LIGHT_INTENSITY, game_light["intensity"])
            self.assertEqual(4.0, game_light["radius"])
            self.assertEqual((0.0, 180.0), (game_light["exposure"], game_light["shaping_cone_angle"]))
            for expected, actual in zip((1.0, 0.914, 0.646), game_light["color"]):
                self.assertAlmostEqual(expected, actual, places=3)
            # A cylinder reports its length and no cone, which the game does not use for cylinders.
            self.assertEqual(
                (90.0, 23.0, 80.0), (lights[_TANK_A]["length"], lights[_TANK_A]["radius"], lights[_TANK_A]["intensity"])
            )
            self.assertNotIn("shaping_cone_angle", lights[_TANK_A])
            self.assertNotIn("width", game_light)

    async def test_list_lights_under_a_prim_holds_only_the_lights_at_or_under_it(self):
        """`prim_path` narrows the listing to the lights at or under one prim; an instance's lists its model's."""
        cases = [
            ("a model", _LIGHTING_ASSET, [_TANK_A, _TANK_B]),
            ("a game light", _GAME_LIGHT, [_GAME_LIGHT]),
            ("all the game's lights", "/RootNode/lights", [_GAME_LIGHT, *_OTHER_GAME_LIGHTS]),
            ("all models", "/RootNode/meshes", [_TANK_A, _TANK_B, _WORKFLOW_LIGHT]),
            ("a prim inside a model", _TANK_A.rsplit("/", 1)[0], [_TANK_A, _TANK_B]),
            ("a light in an instance", _TANK_A_COPY, [_TANK_A]),
        ]
        async with open_test_project(_TEST_PROJECT, context_name=""):
            for title, prim_path, expected in cases:
                with self.subTest(title=title):
                    # List the lights under the prim.
                    lights = await self._list(f"?prim_path={prim_path}")

                    # Only the lights at or under it, at their paths in the model.
                    self.assertEqual(expected, list(lights))

    async def test_list_lights_under_an_instance_without_a_model_prim_or_a_missing_prim_is_refused(self):
        """An instance prim with no prim in a model, a missing prim or a bad path is refused."""
        no_model_prim = "/RootNode/instances/inst_CED45075A077A49A_0/NoModelPrim"
        cases = [
            ("the instances folder", "/RootNode/instances", "its model has no such prim"),
            ("an instance prim with no model prim", no_model_prim, "its model has no such prim"),
            ("a missing prim", "/RootNode/meshes/mesh_NOPE", "No prim exists"),
            ("a relative path", "RootNode/meshes", "not an absolute prim path"),
        ]
        async with open_test_project(_TEST_PROJECT, context_name=""):
            self.context.get_stage().DefinePrim(no_model_prim, "Xform")
            for title, prim_path, reason in cases:
                with self.subTest(title=title):
                    # Ask for the lights under the prim.
                    response = await send_request(
                        "GET", f"{self.service.prefix}/?prim_path={prim_path}", raw_response=True
                    )

                    # Refused, saying why.
                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn(reason, _reasons(response))

    async def test_set_light_properties_changes_lights_differently_in_one_undo_step(self):
        """Each entry changes its own light, one undo takes back the whole batch, and one redo writes it back."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            mod = self._use_mod_layer(project_url)
            before = await self._list()

            # Give three lights different values in one call, one through its copy in an instance, and switch one to a
            # warm color temperature.
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/",
                json={
                    "lights": [
                        {"light_path": _TANK_A_COPY, "intensity": 5.0},
                        {"light_path": _GAME_LIGHT, "color": [0.0, 0.0, 1.0], "exposure": -1.0},
                        {"light_path": _TANK_B, "enable_color_temperature": True, "color_temperature": 2700.0},
                    ]
                },
            )

            # The reply lists the lights with their new values, in the order sent, at their paths in the model.
            changed = {light["light_path"]: light for light in response["lights"]}
            self.assertEqual([_TANK_A, _GAME_LIGHT, _TANK_B], list(changed))
            self.assertEqual(5.0, changed[_TANK_A]["intensity"])
            self.assertEqual(([0.0, 0.0, 1.0], -1.0), (changed[_GAME_LIGHT]["color"], changed[_GAME_LIGHT]["exposure"]))
            self.assertEqual(
                (True, 2700.0), (changed[_TANK_B]["enable_color_temperature"], changed[_TANK_B]["color_temperature"])
            )

            # One undo through the stage route takes back all three lights' changes.
            undone = await send_request("POST", f"{self.stage_service.prefix}/undo?steps=1")
            self.assertEqual(1, undone["steps_applied"])
            self.assertEqual(before, await self._list())

            # One redo puts all three back, into the mod layer.
            await send_request("POST", f"{self.stage_service.prefix}/redo?steps=1")
            after = await self._list()
            self.assertEqual(changed, {light_path: after[light_path] for light_path in changed})
            self.assertEqual(-1.0, mod.GetAttributeAtPath(f"{_GAME_LIGHT}.inputs:exposure").default)
            self.assertEqual(5.0, mod.GetAttributeAtPath(f"{_TANK_A}.inputs:intensity").default)

    async def test_sending_a_listed_entry_back_writes_only_what_changed(self):
        """A listed entry sent back with one value changed writes that value alone."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            mod = self._use_mod_layer(project_url)

            # Send the captured light's listed entry back with a new intensity.
            entry = (await self._list())[_GAME_LIGHT]
            entry["intensity"] = 10.0
            await send_request("PUT", f"{self.service.prefix}/", json={"lights": [entry]})

            # Only the intensity is authored; the other values keep following the game light.
            authored = [spec.name for spec in mod.GetPrimAtPath(_GAME_LIGHT).properties]
            self.assertEqual(["inputs:intensity"], authored)

    async def test_null_properties_are_left_unchanged(self):
        """A null property keeps its value, so a listed color sent back as null is not an error."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)
            color = (await self._list())[_TANK_A]["color"]

            # Change the intensity and send a null color.
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/",
                json={"lights": [{"light_path": _TANK_A, "intensity": 5.0, "color": None}]},
                raw_response=True,
            )

            # Accepted, and the color is unchanged.
            self.assertEqual(200, response.status_code, msg=response.text)
            self.assertEqual(color, (await self._list())[_TANK_A]["color"])

    async def test_refused_batches_change_nothing(self):
        """A batch with one entry the game would not use is refused whole, before anything is written."""
        valid = {"light_path": _TANK_B, "intensity": 7.0}
        cases = [
            ("a missing light", {"light_path": "/RootNode/meshes/mesh_NOPE/Light", "intensity": 1.0}, "not a light"),
            ("a prim that is not a light", {"light_path": _EMPTY_ASSET, "intensity": 1.0}, "not a light"),
            ("the instances folder", {"light_path": "/RootNode/instances", "intensity": 1.0}, "no such prim"),
            ("a cone on a cylinder", {"light_path": _TANK_A, "shaping_cone_angle": 30.0}, "has no shaping"),
            ("a color above 1", {"light_path": _TANK_A, "color": [1.5, 1.0, 1.0]}, "less than or equal"),
            ("a negative intensity", {"light_path": _TANK_A, "intensity": -1.0}, "greater than or equal"),
            ("a radius past the game's limit", {"light_path": _TANK_A, "radius": 70000.0}, "less than or equal"),
            ("an unknown property", {"light_path": _TANK_A, "brightness": 2.0}, "brightness"),
            ("another light type", {"light_path": _TANK_A, "light_type": "SphereLight"}, "cannot change"),
            ("nothing to change", {"light_path": _TANK_A}, "no property to change"),
            (
                "a color temperature left off",
                {"light_path": _TANK_A, "color_temperature": 3000.0},
                "enable_color_temperature",
            ),
            ("a light listed twice", valid, "listed once"),
            (
                "a light and its copy in an instance",
                {"light_path": f"{_TANK_A_COPY.rsplit('/', 1)[0]}/TankB", "intensity": 1.0},
                "listed once",
            ),
        ]
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            mod = self._use_mod_layer(project_url)
            mod_before = mod.ExportToString()
            for title, entry, reason in cases:
                with self.subTest(title=title):
                    # Send a valid entry with the refused one.
                    response = await send_request(
                        "PUT", f"{self.service.prefix}/", json={"lights": [valid, entry]}, raw_response=True
                    )

                    # Refused, saying why, and the valid entry was not written either.
                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn(reason, _reasons(response))
                    self.assertEqual(mod_before, mod.ExportToString())

    async def test_many_bad_light_paths_are_named_ten_then_counted(self):
        """A refusal names the first ten bad paths and counts the rest, so a large batch's error stays short."""
        paths = [f"/RootNode/meshes/mesh_NOPE/Light{index:02}" for index in range(11)]
        cases = [
            ("eleven paths that are not lights", paths),
            ("eleven paths each listed twice", paths + paths),
        ]
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)
            for title, light_paths in cases:
                with self.subTest(title=title):
                    # Send the batch.
                    entries = [{"light_path": light_path, "intensity": 1.0} for light_path in light_paths]
                    response = await send_request(
                        "PUT", f"{self.service.prefix}/", json={"lights": entries}, raw_response=True
                    )

                    # Ten are named, the eleventh is counted.
                    self.assertEqual(422, response.status_code, msg=response.text)
                    reasons = _reasons(response)
                    self.assertIn("Light09", reasons)
                    self.assertNotIn("Light10", reasons)
                    self.assertIn("and 1 more", reasons)

    async def test_a_property_a_stronger_layer_sets_is_refused(self):
        """A change the mod layer would hide, written to a sublayer below it, is refused, naming the mod layer."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            # Write into a sublayer of the mod layer, which sets the light's intensity itself.
            sublayer = _layer(project_url, _MOD_SUBLAYER)
            self.context.get_stage().SetEditTarget(sublayer)
            sublayer_before = sublayer.ExportToString()
            response = await send_request(
                "PUT",
                f"{self.service.prefix}/",
                json={"lights": [{"light_path": _WORKFLOW_LIGHT, "intensity": 3.0}]},
                raw_response=True,
            )

            # Refused, naming the stronger layer, and nothing was written.
            self.assertEqual(422, response.status_code, msg=response.text)
            self.assertIn(_MOD_LAYER, _reasons(response))
            self.assertEqual(sublayer_before, sublayer.ExportToString())

    async def test_light_writes_outside_an_unlocked_mod_layer_are_refused(self):
        """Light writes outside an unlocked mod layer are refused; a locked mod's refusal says to unlock it."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            stage = self.context.get_stage()
            mod = _layer(project_url, _MOD_LAYER)
            requests = [
                ("change", "PUT", {"lights": [{"light_path": _TANK_A, "intensity": 5.0}]}),
                ("add", "POST", {"lights": [{"parent_path": _EMPTY_ASSET, "light_type": "SphereLight"}]}),
            ]
            cases = [
                (stage.GetRootLayer(), False, "the root layer", "Make the mod layer"),
                (mod, True, "locked", "The mod layer is locked: unlock it"),
            ]
            for edit_target, lock, case, remedy in cases:
                stage.SetEditTarget(edit_target)
                LayerUtils.set_layer_lock_status(stage.GetRootLayer(), mod.identifier, lock)
                for title, method, body in requests:
                    with self.subTest(title=f"{title}, {case}"):
                        # Send the write.
                        response = await send_request(method, f"{self.service.prefix}/", json=body, raw_response=True)

                        # Refused, naming the mod layer and what to do.
                        self.assertEqual(422, response.status_code, msg=response.text)
                        self.assertIn(f"not the mod layer, {mod.identifier}", _reasons(response))
                        self.assertIn(remedy, _reasons(response))

    async def test_create_lights_names_each_after_its_type_or_the_given_name(self):
        """New lights take their type's name unless named, carry their properties, and come back in the order sent."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)

            # Add a sphere light with no name, a rect light named Lamp with a color and a cone, and a sphere light
            # through an instance, in one call.
            unnamed, named, through_instance = await self._create(
                {"parent_path": _EMPTY_ASSET, "light_type": "SphereLight"},
                {
                    "parent_path": _EMPTY_ASSET,
                    "light_type": "RectLight",
                    "name": "Lamp",
                    "color": [1.0, 0.5, 0.0],
                    "shaping_cone_angle": 45.0,
                },
                {"parent_path": "/RootNode/instances/inst_CED45075A077A49A_0", "light_type": "SphereLight"},
            )

            # The first is named after its type; the second has the given name, color and cone; the third is in the
            # instance's model, so it shows at every instance, and comes with its path in the instance. All three are
            # the project's.
            self.assertEqual(
                (f"{_EMPTY_ASSET}/SphereLight", f"{_EMPTY_ASSET}/Lamp", f"{_LIGHTING_ASSET}/SphereLight"),
                (unnamed["light_path"], named["light_path"], through_instance["light_path"]),
            )
            self.assertEqual(
                (None, None, "/RootNode/instances/inst_CED45075A077A49A_0/SphereLight"),
                tuple(light.get("instance_light_path") for light in (unnamed, named, through_instance)),
            )
            self.assertEqual(([1.0, 0.5, 0.0], 45.0), (named["color"], named["shaping_cone_angle"]))
            self.assertEqual(["project"] * 3, [unnamed["source"], named["source"], through_instance["source"]])

    async def test_create_lights_under_a_game_light_lists_the_light_with_it(self):
        """A distant light goes under one of the game's lights, where the game draws it."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)

            # Add a distant light under a captured light.
            (light,) = await self._create({"parent_path": _GAME_LIGHT, "light_type": "DistantLight"})

            # It is listed with the game light.
            self.assertEqual(f"{_GAME_LIGHT}/DistantLight", light["light_path"])
            self.assertIn(light["light_path"], await self._list(f"?prim_path={_GAME_LIGHT}"))

    async def test_create_lights_refuses_lights_the_game_would_not_draw(self):
        """A bad parent, name, property or unknown field refuses the whole batch, valid lights included."""
        valid = {"parent_path": _EMPTY_ASSET, "light_type": "SphereLight", "name": "Valid"}
        cases = [
            ("the lights folder", {"parent_path": "/RootNode/lights"}, "only inside a model"),
            ("the root", {"parent_path": "/RootNode"}, "only inside a model"),
            ("the instances folder", {"parent_path": "/RootNode/instances"}, "its model has no such prim"),
            ("a missing prim", {"parent_path": "/RootNode/meshes/mesh_NOPE"}, "No prim exists"),
            ("a relative path", {"parent_path": "RootNode/meshes"}, "not an absolute prim path"),
            ("an inactive prim", {"parent_path": f"{_EMPTY_ASSET}/Off"}, "inactive"),
            ("a distant light in a model", {"light_type": "DistantLight"}, "distant light"),
            ("a name USD refuses", {"name": "1st light"}, "_1st_light"),
            ("an empty name", {"name": ""}, "empty name"),
            ("a property the type does not have", {"width": 2.0}, "has no width"),
            ("an unknown field", {"position": [0.0, 0.0, 200.0]}, "position"),
        ]
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            mod = self._use_mod_layer(project_url)
            stage = self.context.get_stage()
            off = stage.DefinePrim(f"{_EMPTY_ASSET}/Off", "Xform")
            off.SetActive(False)
            mod_before = mod.ExportToString()
            for title, changes, reason in cases:
                with self.subTest(title=title):
                    # Ask for a valid light and a sphere light under a model with the case's change, in one call.
                    entry = {"parent_path": _EMPTY_ASSET, "light_type": "SphereLight", **changes}
                    response = await send_request(
                        "POST", f"{self.service.prefix}/", json={"lights": [valid, entry]}, raw_response=True
                    )

                    # Refused, saying why, and nothing was added.
                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn(reason, _reasons(response))
                    self.assertEqual(mod_before, mod.ExportToString())

    async def test_delete_lights_deletes_lights_the_project_added(self):
        """Project lights are deleted from every defining layer in one undo step; the reply names those layers."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)
            (light,) = await self._create({"parent_path": _EMPTY_ASSET, "light_type": "DiskLight"})

            # Delete it, with the light the mod layer defines and its sublayer overrides.
            response = await send_request(
                "DELETE", f"{self.service.prefix}/", json={"light_paths": [light["light_path"], _WORKFLOW_LIGHT]}
            )

            # Both are gone, the reply names the mod layer and its sublayer, and one undo brings both back.
            self.assertEqual([_MOD_LAYER, _MOD_SUBLAYER], [Path(path).name for path in response])
            lights = await self._list()
            self.assertNotIn(light["light_path"], lights)
            self.assertNotIn(_WORKFLOW_LIGHT, lights)
            await send_request("POST", f"{self.stage_service.prefix}/undo?steps=1")
            lights = await self._list()
            self.assertIn(light["light_path"], lights)
            self.assertIn(_WORKFLOW_LIGHT, lights)

    async def test_delete_lights_refuses_the_games_and_asset_files_lights(self):
        """Game and asset-file lights are refused with how to turn one off, also through a copy in an instance."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            self._use_mod_layer(project_url)
            capture = _layer(project_url, _CAPTURE_LAYER)
            capture_before = capture.ExportToString()

            # Ask to delete the game light and an asset-file light through its copy in an instance.
            response = await send_request(
                "DELETE",
                f"{self.service.prefix}/",
                json={"light_paths": [_GAME_LIGHT, _TANK_A_COPY]},
                raw_response=True,
            )

            # Refused, naming each, with the remedies; the lights and the capture are untouched.
            self.assertEqual(422, response.status_code, msg=response.text)
            for expected in (
                f"{_GAME_LIGHT} comes from the game",
                f"{_TANK_A} comes from an asset file",
                "intensity to 0",
            ):
                self.assertIn(expected, _reasons(response))
            lights = await self._list()
            self.assertIn(_GAME_LIGHT, lights)
            self.assertIn(_TANK_A, lights)
            self.assertEqual(capture_before, capture.ExportToString())

    async def test_light_edits_kit_cannot_make_report_failure_and_change_nothing(self):
        """When Kit cannot write the mod layer, each write answers 500 and changes nothing."""
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            mod = self._use_mod_layer(project_url)
            # A light defined in the mod layer alone, for the delete.
            (added,) = await self._create({"parent_path": _EMPTY_ASSET, "light_type": "DiskLight"})
            requests = [
                ("change", "PUT", {"lights": [{"light_path": _TANK_A, "intensity": 5.0}]}, _TANK_A, "Kit log"),
                (
                    "add",
                    "POST",
                    {"lights": [{"parent_path": _EMPTY_ASSET, "light_type": "SphereLight"}]},
                    _EMPTY_ASSET,
                    "Kit log",
                ),
                ("delete", "DELETE", {"light_paths": [added["light_path"]]}, added["light_path"], "can be edited"),
            ]
            mod_before = mod.ExportToString()
            lights_before = await self._list()
            for title, method, body, named, remedy in requests:
                with self.subTest(title=title):
                    # Make the mod layer unwritable so the Kit command fails. Kit logs a failed command and its
                    # failed rollback as errors, which would fail the test run.
                    mod.SetPermissionToEdit(False)
                    try:
                        with patch.object(carb, "log_error"):
                            response = await send_request(
                                method, f"{self.service.prefix}/", json=body, raw_response=True
                            )
                    finally:
                        mod.SetPermissionToEdit(True)

                    # A failure naming the light and what to check.
                    self.assertEqual(500, response.status_code, msg=response.text)
                    self.assertIn(named, response.text)
                    self.assertIn(remedy, response.text)
                    # The mod layer and the lights are as they were.
                    self.assertEqual(mod_before, mod.ExportToString())
                    self.assertEqual(lights_before, await self._list())

    async def test_every_light_route_with_no_project_open_is_refused(self):
        """All four routes say a project has to be open."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await self.context.close_stage_async()
            requests = [
                ("list", "GET", None),
                ("change", "PUT", {"lights": [{"light_path": _TANK_A, "intensity": 5.0}]}),
                ("add", "POST", {"lights": [{"parent_path": _EMPTY_ASSET, "light_type": "SphereLight"}]}),
                ("delete", "DELETE", {"light_paths": [_WORKFLOW_LIGHT]}),
            ]
            for title, method, body in requests:
                with self.subTest(title=title):
                    # Call the route without a project.
                    response = await send_request(method, f"{self.service.prefix}/", json=body, raw_response=True)

                    # Refused with the remedy.
                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn("No project is open", _reasons(response))

    def _use_mod_layer(self, project_url: OmniUrl) -> Sdf.Layer:
        """Make the project's mod layer the edit target, as opening a project in the Toolkit does."""
        mod = _layer(project_url, _MOD_LAYER)
        self.context.get_stage().SetEditTarget(mod)
        return mod

    async def _list(self, query: str = "") -> dict[str, dict]:
        """The listed lights, by path."""
        response = await send_request("GET", f"{self.service.prefix}/{query}")
        return {light["light_path"]: light for light in response["lights"]}

    async def _create(self, *lights: dict) -> list[dict]:
        """Add lights in one call and return them as the reply lists them."""
        response = await send_request("POST", f"{self.service.prefix}/", json={"lights": list(lights)})
        return response["lights"]
