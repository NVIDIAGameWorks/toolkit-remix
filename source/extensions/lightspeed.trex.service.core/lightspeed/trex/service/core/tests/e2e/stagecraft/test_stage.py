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

__all__ = ["TestStageService"]

from pathlib import Path

import carb.settings
import omni.kit.commands
import omni.kit.undo
import omni.usd
from lightspeed.trex.service.core.routes.stagecraft.stage import StageService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.services.core import main
from pxr import Sdf

_TEST_PROJECT = "usd/project_example/combined.usda"


def _prim_exists(prim_path: str) -> bool:
    """Whether the open stage has the prim."""
    return omni.usd.get_context().get_stage().GetPrimAtPath(prim_path).IsValid()


def _create_prims(*prim_paths: str) -> None:
    """Create each prim with its own command, so each is one undo step."""
    for prim_path in prim_paths:
        omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path=prim_path)


class TestStageService(AsyncTestCase):
    """Undo, redo and units through the routes."""

    async def setUp(self):
        """Serve the stage routes from an empty undo history, noting auto-save to put it back."""
        self.auto_save_before = carb.settings.get_settings().get_as_bool(AUTO_SAVE_SETTING)
        self.service = StageService()
        main.register_router(router=self.service.router, prefix=self.service.prefix)
        omni.kit.undo.clear_stack()

    async def tearDown(self):
        """Stop serving the routes and put auto-save back as it was."""
        carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, self.auto_save_before)
        main.deregister_router(router=self.service.router, prefix=self.service.prefix)
        self.service = None
        omni.kit.undo.clear_stack()

    async def test_undo_two_of_three_steps_takes_back_the_newest_two_and_says_what_is_left(self):
        """Undo takes back the newest steps and says whether more can be undone or redone."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            _create_prims("/First", "/Second", "/Third")

            # Act
            response = await send_request("POST", f"{self.service.prefix}/undo?steps=2")

            # Assert
            self.assertEqual(response, {"steps_applied": 2, "can_undo": True, "can_redo": True, "saved": False})
            self.assertEqual([_prim_exists(path) for path in ("/First", "/Second", "/Third")], [True, False, False])

    async def test_undo_more_steps_than_recorded_takes_back_what_there_is(self):
        """Asking for more steps than the history holds takes back what there is and says how many."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            _create_prims("/Only")

            # Act
            response = await send_request("POST", f"{self.service.prefix}/undo?steps=5")

            # Assert
            self.assertEqual(response["steps_applied"], 1)
            self.assertFalse(response["can_undo"])
            self.assertFalse(_prim_exists("/Only"))

    async def test_redo_more_steps_than_undone_reapplies_only_available_steps(self):
        """Redo puts back what undo took back, stopping where the redo history ends."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            _create_prims("/First", "/Second")
            await send_request("POST", f"{self.service.prefix}/undo?steps=2")

            # Act
            response = await send_request("POST", f"{self.service.prefix}/redo?steps=5")

            # Assert
            self.assertEqual(response["steps_applied"], 2)
            self.assertFalse(response["can_redo"])
            self.assertEqual([_prim_exists(path) for path in ("/First", "/Second")], [True, True])

    async def test_undo_with_steps_below_one_is_refused(self):
        """A step count below one is refused before anything is undone."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            _create_prims("/Kept")

            # Act
            response = await send_request("POST", f"{self.service.prefix}/undo?steps=0", raw_response=True)

            # Assert
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertTrue(_prim_exists("/Kept"))

    async def test_undo_and_redo_with_auto_save_setting_write_only_when_enabled(self):
        """Undo and redo save their result only with auto-save on."""
        cases = (("undo", True, False), ("undo", False, True), ("redo", True, True))
        for action, auto_save, expected_on_disk in cases:
            with self.subTest(title=f"{action}, auto_save={auto_save}"):
                async with open_test_project(_TEST_PROJECT) as project_url:
                    # Arrange
                    carb.settings.get_settings().set_bool(AUTO_SAVE_SETTING, auto_save)
                    mod = Sdf.Layer.FindOrOpen(str(Path(OmniUrl(project_url.parent_url).path) / "replacements.usda"))
                    omni.usd.get_context().get_stage().SetEditTarget(mod)
                    _create_prims("/Saved")
                    if action == "redo":
                        await send_request("POST", f"{self.service.prefix}/undo")
                    else:
                        await Setup("").save_async()

                    # Act
                    response = await send_request("POST", f"{self.service.prefix}/{action}")

                    # Assert
                    self.assertEqual(response["saved"], auto_save)
                    self.assertEqual(
                        Sdf.Layer.OpenAsAnonymous(mod.realPath).GetPrimAtPath("/Saved") is not None, expected_on_disk
                    )

    async def test_get_stage_units_returns_the_meters_per_unit_of_the_capture_scene_scale(self):
        """The project and its capture store a scene scale of 1 as meters per unit, so one unit is 0.01 meters."""
        # Arrange
        async with open_test_project(_TEST_PROJECT):
            # Act
            response = await send_request("GET", f"{self.service.prefix}/units")

            # Assert
            self.assertEqual(response, {"meters_per_unit": 0.01, "up_axis": "Z"})
