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

import contextlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import carb.settings
import omni.kit.app
import omni.kit.commands
import omni.usd
from lightspeed.common.constants import GlobalEventNames, LayoutFiles
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerType, LayerTypeKeys
from lightspeed.trex.recent_projects.core import RecentProjectsCore
from lightspeed.trex.service.core.routes.stagecraft.project import ProjectManagerService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.services.core import main
from pxr import Sdf

_TEST_PROJECT = "usd/project_example/combined.usda"
# Per case: the open project's unsaved state, `force`, auto-save, whether the open or close goes through, and whether
# the unsaved edit ends up saved. Auto-save changes nothing: without `force`, unsaved changes are refused.
_UNSAVED_CASES = {
    "layer changed": ("layer", False, False, False, False),
    "pending-edit flag only": ("flag", False, False, False, False),
    "layer changed, forced": ("layer", True, False, True, False),
    "layer changed, auto-save": ("layer", False, True, False, False),
    "pending-edit flag only, auto-save": ("flag", False, True, False, False),
    "layer changed, forced, auto-save": ("layer", True, True, True, False),
}


def _write_layer(path: Path, layer_type: LayerType | None = None) -> Path:
    """Write a layer file, typed when `layer_type` is given, and return its path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    layer = Sdf.Layer.CreateNew(str(path))
    if layer_type:
        layer.customLayerData = {LayerTypeKeys.layer_type.value: layer_type.value}
    layer.Save()
    return path


@contextlib.contextmanager
def _auto_save(enabled: bool) -> Iterator[None]:
    """Turn the routes' auto-save on or off, then back to what it was."""
    settings = carb.settings.get_settings()
    before = settings.get_as_bool(AUTO_SAVE_SETTING)
    settings.set_bool(AUTO_SAVE_SETTING, enabled)
    try:
        yield
    finally:
        settings.set_bool(AUTO_SAVE_SETTING, before)


async def _make_unsaved(kind: str) -> None:
    """Leave the open project unsaved: an edit in a layer, which raises Kit's pending-edit flag on a later update, or
    only the flag, as a render setting does."""
    context = omni.usd.get_context()
    if kind == "layer":
        omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/UnsavedChange")
        for _ in range(10):
            if context.has_pending_edit():
                return
            await omni.kit.app.get_app().next_update_async()
        raise AssertionError("Kit did not raise its pending-edit flag for the edit.")
    context.set_pending_edit(True)


def _saved_in(project_dir: Path, prim_name: str) -> bool:
    """Whether a layer file of the project folder holds the prim."""
    return any(prim_name in path.read_text(encoding="utf-8") for path in project_dir.glob("*.usda"))


def _forbid_listing(folder: Path) -> None:
    """Deny listing `folder`'s contents while it still reads as a folder, as an access rule can."""
    if os.name == "nt":
        subprocess.run(["icacls", str(folder), "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True)
    else:
        folder.chmod(0o300)


def _allow_listing(folder: Path) -> None:
    """Undo `_forbid_listing`."""
    if os.name == "nt":
        subprocess.run(["icacls", str(folder), "/remove:d", "*S-1-1-0"], check=True, capture_output=True)
    else:
        folder.chmod(0o700)


def _forbid_reading(path: Path) -> None:
    """Deny reading a file's attributes, as an access rule can, so even asking whether it is a file fails."""
    if os.name == "nt":
        # Windows reads the attributes from the folder's listing when the file itself denies them.
        _forbid_listing(path.parent)
        subprocess.run(["icacls", str(path), "/deny", "*S-1-1-0:(RA)"], check=True, capture_output=True)
    else:
        path.parent.chmod(0o600)


def _allow_reading(path: Path) -> None:
    """Undo `_forbid_reading`."""
    if os.name == "nt":
        _allow_listing(path.parent)
        subprocess.run(["icacls", str(path), "/remove:d", "*S-1-1-0"], check=True, capture_output=True)
    else:
        path.parent.chmod(0o700)


class TestProjectManagerService(AsyncTestCase):
    # Before running each test
    async def setUp(self):
        # Register the service in the app
        self.project_manager = ProjectManagerService()
        main.register_router(router=self.project_manager.router, prefix=self.project_manager.prefix)

    # After running each test
    async def tearDown(self):
        main.deregister_router(router=self.project_manager.router)

        self.project_manager = None

    async def test_get_loaded_project_valid_should_return_opened_project(self):
        # Arrange
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Act
            response = await send_request("GET", self.project_manager.prefix, raw_response=True)

            # Assert
            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), {"layer_id": project_url.path.replace("/", "\\")})

    async def test_get_loaded_project_no_project_should_return_not_found(self):
        # Arrange
        pass

        # Act
        response = await send_request("GET", self.project_manager.prefix, raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 404)

    async def test_open_project_valid_should_open_project(self):
        # Arrange
        async with open_test_project(_TEST_PROJECT) as project_url:
            # The helper opens the copy; start from an empty stage so the route is what opens it.
            await omni.usd.get_context().new_stage_async()
            # Record the request to show the project where the Remix window, absent here, would answer it.
            requested_with_root_layers = []
            subscription = _get_event_manager_instance().subscribe_global_custom_event(
                GlobalEventNames.OPEN_WORKSPACE.value,
                lambda layout, context_name: requested_with_root_layers.append(
                    (layout, context_name, omni.usd.get_context(context_name).get_stage().GetRootLayer().identifier)
                ),
            )

            try:
                # Act
                response = await send_request(
                    "PUT", f"{self.project_manager.prefix}/{project_url.path}", raw_response=True
                )
            finally:
                # Releasing the subscription ends it, even when a failure's traceback keeps this frame alive.
                del subscription

            # Assert
            self.assertEqual(response.status_code, 200, msg=response.json())

            stage = omni.usd.get_context("").get_stage()
            root_layer = stage.GetRootLayer().identifier
            self.assertEqual(OmniUrl(root_layer).path.lower(), project_url.path.lower())
            # The route asked the window once, after the project opened, to show it on the Modding tab.
            self.assertEqual(
                [(LayoutFiles.WORKSPACE_PAGE, "", project_url.path.lower())],
                [(layout, context, OmniUrl(path).path.lower()) for layout, context, path in requested_with_root_layers],
            )

    async def test_open_project_invalid_should_return_unprocessable_entity(self):
        # Arrange
        project_path = "Z:/Invalid/Project/Path.usd"

        # Act
        response = await send_request("PUT", f"{self.project_manager.prefix}/{project_path}", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 422)

    async def test_open_project_with_a_file_that_is_not_usd_is_refused(self):
        """Opening a file that cannot be read as a layer is refused as a bad request, not a server error."""
        with tempfile.TemporaryDirectory() as folder:
            # Arrange
            broken = Path(folder) / "broken.usda"
            broken.write_text("not a USD layer", encoding="utf-8")

            # Act
            response = await send_request("PUT", f"{self.project_manager.prefix}/{broken}", raw_response=True)

        # Assert
        self.assertEqual(response.status_code, 422, msg=response.text)
        self.assertIn("cannot be read", response.text)

    async def test_open_project_with_unsaved_changes_opens_only_when_forced(self):
        """Over unsaved changes, opening is refused unless forced, auto-save on or off."""
        for name, (unsaved, force, auto_save, opens, saved) in _UNSAVED_CASES.items():
            with self.subTest(title=name), tempfile.TemporaryDirectory() as folder, _auto_save(auto_save):
                async with open_test_project(_TEST_PROJECT) as project_url:
                    # Arrange
                    project_dir = Path(OmniUrl(project_url.parent_url).path)
                    other = Path(folder) / "project_example" / "combined.usda"
                    shutil.copytree(project_dir, other.parent)
                    await _make_unsaved(unsaved)

                    # Act
                    response = await send_request(
                        "PUT",
                        f"{self.project_manager.prefix}/{other.as_posix()}?force={str(force).lower()}",
                        raw_response=True,
                    )
                    root_layer = omni.usd.get_context().get_stage().GetRootLayer().identifier

                    # Assert
                    self.assertEqual(response.status_code, 200 if opens else 403, msg=response.text)
                    self.assertEqual(OmniUrl(root_layer).path.lower() == other.as_posix().lower(), opens)
                    self.assertEqual(_saved_in(project_dir, "UnsavedChange"), saved)

    async def test_close_project_with_unsaved_changes_closes_only_when_forced(self):
        """With unsaved changes, closing is refused unless forced, auto-save on or off."""
        for name, (unsaved, force, auto_save, closes, saved) in _UNSAVED_CASES.items():
            with self.subTest(title=name), _auto_save(auto_save):
                async with open_test_project(_TEST_PROJECT) as project_url:
                    # Arrange
                    project_dir = Path(OmniUrl(project_url.parent_url).path)
                    await _make_unsaved(unsaved)

                    # Act
                    response = await send_request(
                        "DELETE", f"{self.project_manager.prefix}?force={str(force).lower()}", raw_response=True
                    )

                    # Assert
                    self.assertEqual(response.status_code, 200 if closes else 403, msg=response.text)
                    self.assertEqual(omni.usd.get_context().get_stage() is None, closes)
                    self.assertEqual(_saved_in(project_dir, "UnsavedChange"), saved)

    async def test_close_project_without_pending_changes_should_succeed(self):
        # Arrange
        async with open_test_project(_TEST_PROJECT):
            # Act - Close project without pending changes (should succeed)
            response = await send_request("DELETE", self.project_manager.prefix, raw_response=True)

            # Assert - Should return 200 OK (no pending changes, closes successfully)
            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            # Verify no project is loaded after closing
            get_response = await send_request("GET", self.project_manager.prefix, raw_response=True)
            self.assertEqual(get_response.status_code, 404)

    async def test_close_project_with_force_flag_should_succeed(self):
        # Arrange
        async with open_test_project(_TEST_PROJECT):
            # Act - Close project with force flag (should always succeed)
            response = await send_request("DELETE", f"{self.project_manager.prefix}?force=true", raw_response=True)

            # Assert - Should return 200 OK (force flag bypasses pending changes check)
            self.assertEqual(response.status_code, 200, msg=response.json())
            self.assertEqual(response.json(), "OK")

            # Verify no project is loaded after closing
            get_response = await send_request("GET", self.project_manager.prefix, raw_response=True)
            self.assertEqual(get_response.status_code, 404)

    async def test_close_project_without_project_loaded_should_handle_gracefully(self):
        # Arrange - No project loaded

        # Act - Try to close project when none is loaded
        close_response = await send_request("DELETE", self.project_manager.prefix, raw_response=True)

        # Assert - Should still return success (graceful handling for no project)
        self.assertEqual(close_response.status_code, 200)
        self.assertEqual(close_response.json(), "OK")

        # Verify no project is loaded (should still be 404)
        get_response = await send_request("GET", self.project_manager.prefix, raw_response=True)
        self.assertEqual(get_response.status_code, 404)

    async def test_get_recent_projects_with_recent_entries_lists_existing_projects_newest_first(self):
        """The recent projects come newest first, with their game and capture, without files that are gone."""
        with (
            tempfile.TemporaryDirectory() as folder,
            # The app's own recent list is left alone, and its entries cannot crowd out the test's.
            patch.object(
                RecentProjectsCore,
                "_RecentProjectsCore__get_recent_file",
                return_value=str(Path(folder) / "recent.json"),
            ),
        ):
            # Arrange
            older = _write_layer(Path(folder) / "older" / "older.usda", LayerType.workfile)
            newer = _write_layer(Path(folder) / "newer" / "newer.usda", LayerType.workfile)
            gone = Path(folder) / "gone" / "gone.usda"
            for path, game in ((older, "Older Game"), (gone, "Gone Game"), (newer, "Newer Game")):
                RecentProjectsCore().append_path_to_recent_file(str(path), game, f"{game} capture")

            # Act
            response = await send_request("GET", f"{self.project_manager.prefix}/recent")

        # Assert
        self.assertEqual(
            response["projects"],
            [
                {"path": str(newer), "game": "Newer Game", "capture": "Newer Game capture"},
                {"path": str(older), "game": "Older Game", "capture": "Older Game capture"},
            ],
        )

    async def test_get_recent_projects_with_an_entry_it_cannot_check_lists_the_others(self):
        """A recent project whose file the user can no longer check is left out, and the others are still listed."""
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(
                RecentProjectsCore,
                "_RecentProjectsCore__get_recent_file",
                return_value=str(Path(folder) / "recent.json"),
            ),
        ):
            # Arrange
            readable = _write_layer(Path(folder) / "readable" / "readable.usda", LayerType.workfile)
            locked = _write_layer(Path(folder) / "locked" / "locked.usda", LayerType.workfile)
            for path in (readable, locked):
                RecentProjectsCore().append_path_to_recent_file(str(path), "Game", "Capture")
            try:
                _forbid_reading(locked)

                # Act
                response = await send_request("GET", f"{self.project_manager.prefix}/recent", raw_response=True)
            finally:
                _allow_reading(locked)

        # Assert
        self.assertEqual(response.status_code, 200, msg=response.text)
        self.assertEqual([project["path"] for project in response.json()["projects"]], [str(readable)])
