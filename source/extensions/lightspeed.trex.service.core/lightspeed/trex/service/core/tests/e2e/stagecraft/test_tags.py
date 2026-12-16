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

__all__ = ["TestTagsService"]

from pathlib import Path
from urllib.parse import quote

import carb.settings
import omni.kit.commands
import omni.kit.undo
import omni.usd
from lightspeed.trex.service.core.routes.stagecraft.stage import StageService
from lightspeed.trex.service.core.routes.stagecraft.tags import TagsService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.services.core import main
from pxr import Sdf, Usd

_TEST_PROJECT = "usd/project_example/combined.usda"
_PRIM_PATHS = ["/RootNode/meshes/mesh_0AB745B8BEE1F16B", "/RootNode/meshes/mesh_CED45075A077A49A"]
_MISSING_PRIM = "/RootNode/meshes/mesh_NOPE"
_USD_RESERVED_TAG_NAMES = ("includes", "excludes", "expansionRule", "includeRoot", "membershipExpression")


def _assert_tag_in_project_root(
    test_case: AsyncTestCase, stage: Usd.Stage, mod_layer: Sdf.Layer, tag_name: str, prim_paths: list[str]
) -> None:
    """Check root-only membership without changing the mod-layer edit target."""
    root = stage.GetRootLayer()
    test_case.assertTrue(bool(root.GetPrimAtPath("/CustomTags")))
    includes = root.GetPropertyAtPath(f"/CustomTags.collection:{tag_name}:includes")
    test_case.assertEqual(
        list(includes.targetPathList.GetAddedOrExplicitItems()), [Sdf.Path(path) for path in prim_paths]
    )
    test_case.assertIsNone(mod_layer.GetPrimAtPath("/CustomTags"))
    test_case.assertEqual(stage.GetEditTarget().GetLayer(), mod_layer)


class TestTagsService(AsyncTestCase):
    """Read and edit project tags through their public routes."""

    async def setUp(self):
        """Serve tag and stage routes before opening a project, with auto-save disabled."""
        self.context = omni.usd.get_context("")
        self.service = TagsService(context_name="")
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

    async def test_create_tag_then_list_tags_shows_it(self):
        """Creating an empty tag returns its name and makes it discoverable."""
        # Open a project and create an empty tag through its route.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            response = await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})

            # The response names the new tag and listing the project's tags finds it.
            self.assertEqual(response, {"tag_name": "crates"})
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": ["crates"]})

    async def test_create_tag_with_a_name_in_use_is_refused(self):
        """A duplicate name is refused instead of creating a numbered tag."""
        # Create a tag whose name a second request tries to reuse.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})

            # Ask for the same name again instead of accepting a numbered replacement.
            response = await send_request(
                "POST", f"{self.service.prefix}/", json={"tag_name": "crates"}, raw_response=True
            )

            # The duplicate is refused and the original tag is the only one present.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn("already exists", response.text)
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": ["crates"]})

    async def test_create_tag_with_an_invalid_name_is_refused_with_a_valid_one(self):
        """Invalid names are refused with a usable suggestion, and empty names have a clear reason."""
        # Open an empty project for malformed and empty-name requests.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            for name, reason in (("hero-view", "hero_view"), ("1st_pass", "_1st_pass"), ("", "cannot be empty")):
                with self.subTest(title=name or "empty name"):
                    # Try a name that cannot be used as a USD collection identifier.
                    response = await send_request(
                        "POST", f"{self.service.prefix}/", json={"tag_name": name}, raw_response=True
                    )

                    # Refuse it with a usable suggestion or empty-name reason, without creating any tag.
                    self.assertEqual(response.status_code, 422, msg=response.text)
                    self.assertIn(reason, response.text)
                    self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": []})

    async def test_rename_tag_keeps_its_prims_and_returns_the_new_name(self):
        """Renaming preserves membership and replaces the old name."""
        # Create a tag and add two member prims before renaming it.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "hot"})
            await send_request("POST", f"{self.service.prefix}/hot/prims", json={"prim_paths": _PRIM_PATHS})

            # Rename the tag through its public route.
            response = await send_request("PUT", f"{self.service.prefix}/hot", json={"new_name": "heated"})

            # Only the new name is listed, and its complete membership is unchanged.
            self.assertEqual(response, {"tag_name": "heated"})
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/heated/prims"), {"prim_paths": _PRIM_PATHS}
            )
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": ["heated"]})

    async def test_rename_tag_to_a_name_in_use_is_refused(self):
        """Renaming cannot silently choose another name when the requested tag exists."""
        # Create two tags and put prims in the one whose name is to change.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            for name in ("hot", "heated"):
                await send_request("POST", f"{self.service.prefix}/", json={"tag_name": name})
            await send_request("POST", f"{self.service.prefix}/hot/prims", json={"prim_paths": _PRIM_PATHS})

            # Try to rename it to the other tag's occupied name.
            response = await send_request(
                "PUT", f"{self.service.prefix}/hot", json={"new_name": "heated"}, raw_response=True
            )

            # Refuse the rename, leaving both names and the original membership intact.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn("already exists", response.text)
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": ["heated", "hot"]})
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/hot/prims"), {"prim_paths": _PRIM_PATHS})

    async def test_delete_tag_leaves_its_prims_in_the_project(self):
        """Deleting a tag removes only the tag, not its member prims."""
        # Create a tag containing two existing prims.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS})

            # Delete the tag through its route.
            response = await send_request("DELETE", f"{self.service.prefix}/crates")

            # The tag is gone, but both member prims still exist in the project.
            self.assertEqual(response, "OK")
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": []})
            for path in _PRIM_PATHS:
                with self.subTest(title=path):
                    self.assertTrue(self.context.get_stage().GetPrimAtPath(path).IsValid())

    async def test_tag_edits_with_a_locked_root_report_failure_and_change_nothing(self):
        """Failed root-layer deletion and membership edits return errors without changing either layer."""
        # Seed a root-layer tag whose member is authored in the project's mod layer.
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            tag_name = "crates"
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": tag_name})
            stage = self.context.get_stage()
            mod = Sdf.Layer.FindOrOpen(str(Path(OmniUrl(project_url.parent_url).path) / "replacements.usda"))
            with Usd.EditContext(stage, mod):
                prim = stage.DefinePrim("/CustomTags", "Scope")
                collection = Usd.CollectionAPI.Apply(prim, tag_name)
                collection.CreateExpansionRuleAttr("explicitOnly")
                collection.CreateIncludesRel().SetTargets([Sdf.Path(_PRIM_PATHS[0])])
            mod_before = mod.ExportToString()

            root = stage.GetRootLayer()
            root_before = root.ExportToString()

            for title, method, suffix, body in [
                ("delete", "DELETE", "", None),
                ("add", "POST", "/prims", {"prim_paths": _PRIM_PATHS[1:]}),
                ("take out", "DELETE", "/prims", {"prim_paths": _PRIM_PATHS[:1]}),
            ]:
                with self.subTest(title=title):
                    # Lock the root so Kit's collection command cannot make the requested edit.
                    root.SetPermissionToEdit(False)
                    omni.kit.commands.set_logging_enabled(False)
                    try:
                        response = await send_request(
                            method, f"{self.service.prefix}/{tag_name}{suffix}", json=body, raw_response=True
                        )
                    finally:
                        root.SetPermissionToEdit(True)
                        omni.kit.commands.set_logging_enabled(True)

                    # A failed edit identifies the tag and preserves the complete layers and membership.
                    self.assertEqual(response.status_code, 500, msg=response.text)
                    self.assertIn(tag_name, response.text)
                    self.assertIn("See the Kit log for the cause.", response.text)
                    self.assertEqual(root.ExportToString(), root_before)
                    self.assertEqual(mod.ExportToString(), mod_before)
                    self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": [tag_name]})
                    self.assertEqual(
                        await send_request("GET", f"{self.service.prefix}/{tag_name}/prims"),
                        {"prim_paths": _PRIM_PATHS[:1]},
                    )

    async def test_add_prims_returns_every_prim_in_the_tag_and_one_undo_takes_them_back(self):
        """A batch assignment returns all members and records one undo step."""
        # Start with an empty tag so one batch assignment is the newest edit.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})

            # Add both prims in one assignment request.
            response = await send_request(
                "POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS}
            )

            # The response lists both members.
            self.assertEqual(response, {"prim_paths": _PRIM_PATHS})

            # Undo the assignment through the stage route; one step leaves the tag empty.
            undone = await send_request("POST", f"{self.stage_service.prefix}/undo")
            self.assertEqual(undone["steps_applied"], 1)
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": []})

    async def test_add_prims_with_one_missing_is_refused_and_changes_nothing(self):
        """A batch with a missing prim does not partially assign its valid members."""
        # Seed one member so a refused batch must preserve existing membership.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS[:1]})

            # Try to add another valid prim together with a missing prim.
            response = await send_request(
                "POST",
                f"{self.service.prefix}/crates/prims",
                json={"prim_paths": [_PRIM_PATHS[1], _MISSING_PRIM]},
                raw_response=True,
            )

            # Refuse the entire batch, name the missing prim, and leave only the seeded member.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn(_MISSING_PRIM, response.text)
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": _PRIM_PATHS[:1]}
            )

    async def test_take_prims_out_returns_the_prims_left(self):
        """Taking out one member returns the complete remaining membership."""
        # Create a tag with two members so removing one has a visible remainder.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS})

            # Take the first member out through the route.
            response = await send_request(
                "DELETE", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS[:1]}
            )

            # The response lists only the second member.
            self.assertEqual(response, {"prim_paths": _PRIM_PATHS[1:]})

    async def test_take_out_a_stale_prim_path_removes_it_from_the_tag(self):
        """A stale collection target is listed and can be removed without a live prim."""
        # Create a tag and seed a collection target whose prim is absent from the project.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            stage = self.context.get_stage()
            with Usd.EditContext(stage, stage.GetRootLayer()):
                collection = Usd.CollectionAPI.GetCollection(stage, Sdf.Path("/CustomTags.collection:crates"))
                collection.CreateIncludesRel().SetTargets([Sdf.Path(_MISSING_PRIM)])
            # Listing the tag still exposes the stale target.
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": [_MISSING_PRIM]}
            )

            # Remove the stale path through the same route used for live member prims.
            response = await send_request(
                "DELETE",
                f"{self.service.prefix}/crates/prims",
                json={"prim_paths": [_MISSING_PRIM]},
                raw_response=True,
            )

            # The removal succeeds and both the response and a fresh listing are empty.
            self.assertEqual(response.status_code, 200, msg=response.text)
            self.assertEqual(response.json(), {"prim_paths": []})
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": []})

    async def test_list_tags_for_prim_names_the_tags_holding_it(self):
        """A prim's tag listing contains only its tags, returned by name."""
        # Create two tags for a prim and another tag that stays empty.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            for name in ("wood", "crates", "empty"):
                await send_request("POST", f"{self.service.prefix}/", json={"tag_name": name})
            # Add the prims to the two matching tags only.
            for name in ("wood", "crates"):
                await send_request("POST", f"{self.service.prefix}/{name}/prims", json={"prim_paths": _PRIM_PATHS})

            # Read one prim's tags through its URL-encoded absolute path.
            response = await send_request("GET", f"{self.service.prefix}/by-prim/{quote(_PRIM_PATHS[0], safe='')}")

            # Return only the matching tag names in sorted order.
            self.assertEqual(response, {"tag_names": ["crates", "wood"]})

    async def test_list_tags_for_a_missing_prim_is_refused(self):
        """A missing prim receives a refusal instead of an empty tag list."""
        # Open a project without the requested prim.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            # Query the absent prim through its URL-encoded absolute path.
            response = await send_request(
                "GET", f"{self.service.prefix}/by-prim/{quote(_MISSING_PRIM, safe='')}", raw_response=True
            )

            # The route refuses the lookup and identifies the missing path.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn("No prim exists at these paths", response.text)
            self.assertIn(_MISSING_PRIM, response.text)

    async def test_list_tags_for_a_relative_path_is_refused(self):
        """Tag lookups require an absolute prim path even when the relative target exists."""
        # Open a project containing /RootNode/meshes.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            # Query it without the leading slash, preserving that relative path in the URL.
            response = await send_request(
                "GET", f"{self.service.prefix}/by-prim/{quote('RootNode/meshes', safe='')}", raw_response=True
            )

            # Refuse the relative path rather than interpreting it as an absolute path.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn("not an absolute prim path", response.text)

    async def test_add_prims_with_a_relative_path_is_refused_and_changes_nothing(self):
        """A relative path refuses the entire assignment, including its valid new member."""
        # Seed one member and snapshot the root before requesting a mixed valid/relative batch.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS[:1]})
            root = self.context.get_stage().GetRootLayer()
            layer_before = root.ExportToString()

            # Add a second live prim together with a relative prim path.
            response = await send_request(
                "POST",
                f"{self.service.prefix}/crates/prims",
                json={"prim_paths": [_PRIM_PATHS[1], "RootNode/meshes"]},
                raw_response=True,
            )

            # Refuse both additions and preserve the complete root and original membership.
            self.assertEqual(response.status_code, 422, msg=response.text)
            self.assertIn("not an absolute prim path", response.text)
            self.assertEqual(root.ExportToString(), layer_before)
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": _PRIM_PATHS[:1]}
            )

    async def test_take_prims_out_with_an_invalid_path_is_refused_and_changes_nothing(self):
        """Relative and property paths refuse the entire removal, including its valid member."""
        # Seed two members and snapshot the root before requesting a mixed valid/invalid removal.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS})
            root = self.context.get_stage().GetRootLayer()
            layer_before = root.ExportToString()

            for title, invalid_path in [
                ("relative path", "RootNode/meshes"),
                ("absolute property path", f"{_PRIM_PATHS[1]}.visibility"),
            ]:
                with self.subTest(title=title):
                    # Take out one live member together with a path that cannot identify an absolute prim.
                    response = await send_request(
                        "DELETE",
                        f"{self.service.prefix}/crates/prims",
                        json={"prim_paths": [_PRIM_PATHS[0], invalid_path]},
                        raw_response=True,
                    )

                    # Refuse the removal and leave both the complete root and membership unchanged.
                    self.assertEqual(response.status_code, 422, msg=response.text)
                    self.assertIn("not an absolute prim path", response.text)
                    self.assertEqual(root.ExportToString(), layer_before)
                    self.assertEqual(
                        await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": _PRIM_PATHS}
                    )

    async def test_add_twelve_missing_prims_lists_only_ten_and_changes_nothing(self):
        """A large missing batch reports ten paths plus the remainder without editing the tag."""
        # Seed one member and snapshot the root before trying twelve absent prim paths.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS[:1]})
            root = self.context.get_stage().GetRootLayer()
            layer_before = root.ExportToString()
            missing_paths = [f"/Missing/prim_{index:02}" for index in range(1, 13)]

            # Submit all twelve missing paths in one assignment request.
            response = await send_request(
                "POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": missing_paths}, raw_response=True
            )

            # Refuse the batch with a bounded diagnostic and preserve all existing root-layer data.
            self.assertEqual(response.status_code, 422, msg=response.text)
            message = response.json()["detail"][0]["msg"]
            for path in missing_paths[:10]:
                with self.subTest(title=path):
                    self.assertIn(path, message)
            self.assertNotIn(missing_paths[10], message)
            self.assertNotIn(missing_paths[11], message)
            self.assertIn("; and 2 more", message)
            self.assertEqual(root.ExportToString(), layer_before)
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": _PRIM_PATHS[:1]}
            )

    async def test_routes_naming_an_unknown_tag_are_refused(self):
        """All routes addressing a nonexistent tag reject it before reading or editing it."""
        # Open a project with no tags so the requested name is absent from every route.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            requests = (
                ("rename", "PUT", "/unknown", {"new_name": "heated"}),
                ("delete", "DELETE", "/unknown", {}),
                ("list prims", "GET", "/unknown/prims", {}),
                ("add", "POST", "/unknown/prims", {"prim_paths": _PRIM_PATHS}),
                ("take out", "DELETE", "/unknown/prims", {"prim_paths": _PRIM_PATHS}),
            )
            # Try every route that addresses an existing tag by name.
            for title, method, path, body in requests:
                with self.subTest(title=title):
                    response = await send_request(method, f"{self.service.prefix}{path}", json=body, raw_response=True)

                    # Each request is refused with the missing-name reason.
                    self.assertEqual(response.status_code, 422, msg=response.text)
                    self.assertIn("No tag is named", response.text)
            # None of the refused mutations created a tag.
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": []})

    async def test_every_tag_route_with_no_project_open_is_refused(self):
        """All eight routes report why tags cannot be used without an open project."""
        # Close a temporary project so every tag route is called without an open stage.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await self.context.close_stage_async()
            requests = (
                ("list", "GET", "/", {}),
                ("create", "POST", "/", {"tag_name": "crates"}),
                ("rename", "PUT", "/crates", {"new_name": "heated"}),
                ("delete", "DELETE", "/crates", {}),
                ("list prims", "GET", "/crates/prims", {}),
                ("add", "POST", "/crates/prims", {"prim_paths": _PRIM_PATHS}),
                ("take out", "DELETE", "/crates/prims", {"prim_paths": _PRIM_PATHS}),
                ("by prim", "GET", f"/by-prim/{quote(_PRIM_PATHS[0], safe='')}", {}),
            )
            # Call all eight read and write routes without a project.
            for title, method, path, body in requests:
                with self.subTest(title=title):
                    response = await send_request(method, f"{self.service.prefix}{path}", json=body, raw_response=True)

                    # Refuse each request with the explanation that a project must be opened.
                    self.assertEqual(response.status_code, 422, msg=response.text)
                    self.assertIn("No project is open", response.text)

    async def test_tag_writes_land_in_the_project_file_whatever_the_edit_target(self):
        """Creating and assigning through the routes author only the project's root layer."""
        # Open the project with the mod layer, not the project root, as the edit target.
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            stage = self.context.get_stage()
            mod = Sdf.Layer.FindOrOpen(str(Path(OmniUrl(project_url.parent_url).path) / "replacements.usda"))
            stage.SetEditTarget(mod)

            # Create a tag and assign prims while that other layer is selected.
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS})

            # Membership is in the root alone; the edit target is unchanged.
            _assert_tag_in_project_root(self, stage, mod, "crates", _PRIM_PATHS)

    async def test_undo_then_redo_of_a_tag_edit_keeps_it_in_the_project_file(self):
        """Undo and redo of route edits preserve root-layer membership."""
        # Use the mod layer as the edit target so redo must still author into the project root.
        async with open_test_project(_TEST_PROJECT, context_name="") as project_url:
            stage = self.context.get_stage()
            mod = Sdf.Layer.FindOrOpen(str(Path(OmniUrl(project_url.parent_url).path) / "replacements.usda"))
            stage.SetEditTarget(mod)
            # Create a tag and its batch membership as two undo steps.
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "crates"})
            await send_request("POST", f"{self.service.prefix}/crates/prims", json={"prim_paths": _PRIM_PATHS})

            # Undo both edits through the stage route; the tag must disappear before redo.
            undone = await send_request("POST", f"{self.stage_service.prefix}/undo?steps=2")
            self.assertEqual(undone["steps_applied"], 2)
            self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": []})

            # Redo both steps through the stage route to restore the tag and its members.
            redone = await send_request("POST", f"{self.stage_service.prefix}/redo?steps=2")
            self.assertEqual(redone["steps_applied"], 2)

            # Redo restores root-only membership without changing the edit target.
            _assert_tag_in_project_root(self, stage, mod, "crates", _PRIM_PATHS)
            self.assertEqual(
                await send_request("GET", f"{self.service.prefix}/crates/prims"), {"prim_paths": _PRIM_PATHS}
            )

    async def test_create_tag_with_a_reserved_name_is_refused_without_changing_the_project(self):
        """Reserved collection names receive a usable suggestion without authoring a tag."""
        # Try reserved names both before and after another tag has been created.
        for has_existing_tag in (False, True):
            async with open_test_project(_TEST_PROJECT, context_name=""):
                if has_existing_tag:
                    await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "hot"})
                # Snapshot the root so each refused name must leave all authored data unchanged.
                root = self.context.get_stage().GetRootLayer()
                layer_before = root.ExportToString()
                for name in _USD_RESERVED_TAG_NAMES:
                    with self.subTest(title=f"{name}, existing tag={has_existing_tag}"):
                        # Request a name reserved for a USD collection schema property.
                        response = await send_request(
                            "POST", f"{self.service.prefix}/", json={"tag_name": name}, raw_response=True
                        )

                        # Refuse it with a usable suggestion, preserving the root and the existing tag list.
                        self.assertEqual(response.status_code, 422, msg=response.text)
                        self.assertIn(f"'{name}'", response.text)
                        self.assertIn("USD collections reserve", response.text)
                        self.assertIn(f"'{name}_tag'", response.text)
                        self.assertEqual(root.ExportToString(), layer_before)
                        self.assertEqual(
                            await send_request("GET", f"{self.service.prefix}/"),
                            {"tag_names": ["hot"] if has_existing_tag else []},
                        )

    async def test_rename_tag_to_a_reserved_name_is_refused_without_changing_the_project(self):
        """Reserved collection names leave the original tag and its membership readable."""
        # Create a populated tag and snapshot its root-layer data.
        async with open_test_project(_TEST_PROJECT, context_name=""):
            await send_request("POST", f"{self.service.prefix}/", json={"tag_name": "hot"})
            await send_request("POST", f"{self.service.prefix}/hot/prims", json={"prim_paths": _PRIM_PATHS})
            root = self.context.get_stage().GetRootLayer()
            layer_before = root.ExportToString()
            for name in _USD_RESERVED_TAG_NAMES:
                with self.subTest(title=name):
                    # Try to rename the tag to a reserved collection schema-property name.
                    response = await send_request(
                        "PUT", f"{self.service.prefix}/hot", json={"new_name": name}, raw_response=True
                    )

                    # Refuse it with a usable suggestion; the root, tag name, and members remain unchanged.
                    self.assertEqual(response.status_code, 422, msg=response.text)
                    self.assertIn(f"'{name}'", response.text)
                    self.assertIn("USD collections reserve", response.text)
                    self.assertIn(f"'{name}_tag'", response.text)
                    self.assertEqual(root.ExportToString(), layer_before)
                    self.assertEqual(await send_request("GET", f"{self.service.prefix}/"), {"tag_names": ["hot"]})
                    self.assertEqual(
                        await send_request("GET", f"{self.service.prefix}/hot/prims"), {"prim_paths": _PRIM_PATHS}
                    )
