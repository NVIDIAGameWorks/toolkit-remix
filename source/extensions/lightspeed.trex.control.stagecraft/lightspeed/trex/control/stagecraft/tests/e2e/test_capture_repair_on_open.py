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

import asyncio
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import omni.client
import omni.ui as ui
import omni.usd
from carb.input import KeyboardInput
from carb.settings import get_settings
from lightspeed.common.constants import (
    CAPTURED_REMIX_CONFIG_ATTR,
    CAPTURED_REMIX_CONFIG_LEGACY_ATTR,
    CAPTURED_REMIX_SETTINGS,
    GlobalEventNames,
    LayoutFiles,
    WindowNames,
)
from lightspeed.common.constants import REMIX_CAPTURE_FOLDER as _REMIX_CAPTURE_FOLDER
from lightspeed.common.constants import REMIX_DEPENDENCIES_FOLDER as _REMIX_DEPENDENCIES_FOLDER
from lightspeed.common.constants import REMIX_FOLDER as _REMIX_FOLDER
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.trex.contexts.extension import get_instance as _get_context_manager
from lightspeed.trex.contexts.setup import Contexts as _Contexts
from lightspeed.trex.project_wizard.window import extension as _project_wizard_extension
from lightspeed.trex.utils.widget.quicklayout import load_layout as _load_layout
from omni.flux.utils.common.symlink import create_folder_symlinks as _create_folder_symlinks
from omni.flux.utils.widget.file_pickers import LAST_SELECTED_DIRECTORY_SETTING as _LAST_SELECTED_DIRECTORY_SETTING
from omni.flux.utils.widget.file_pickers import destroy_file_picker as _destroy_file_picker
from omni.flux.utils.widget.resources import get_quicklayout_config as _get_quicklayout_config
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.kit.widget.prompt import PromptManager
from pxr import Sdf, Usd

_CAPTURE_NAME = "capture.usda"
_SECOND_CAPTURE_NAME = "capture_2.usda"
_INVALID_DEPS_DIALOG_TITLE = "Invalid Project Dependencies"
_PROJECT_WIZARD_TITLE = "RTX Remix Project Wizard"
_OPEN_PROJECT_PICKER_TITLE = "Open an RTX Remix project"
_MISSING_CAPTURE_PATH = "./deps/captures/missing_capture.usda"
_LEGACY_CONFIG = ["rtx.sceneScale = 0.01", "rtx.zUp = True"]


class TestCaptureRepairOnOpen(AsyncTestCase):
    async def setUp(self):
        await self._destroy_test_windows()
        self._temp_dir = tempfile.TemporaryDirectory(dir=Path.cwd())
        # The renderer can finish queued thumbnail reads after the wizard is destroyed.
        self.addClassCleanup(self._temp_dir.cleanup)
        self._context_name = _Contexts.STAGE_CRAFT.value
        _get_context_manager().set_current_context(_Contexts.STAGE_CRAFT)
        self._usd_context = omni.usd.get_context(self._context_name)

    async def tearDown(self):
        await self._destroy_test_windows()
        await self._close_open_stage()
        self._usd_context = None

    async def test_missing_capture_requires_repair_and_cancel_returns_home(self):
        """Require repair for missing captures, including cached files, and unload when cancelled."""
        for cached in (False, True):
            with self.subTest(cached=cached):
                # Open a valid linked project after deleting its real capture, optionally retaining its USD layer.
                project_path = self._copy_project(str(cached))
                capture_path = project_path.parent / _REMIX_DEPENDENCIES_FOLDER / _REMIX_CAPTURE_FOLDER / _CAPTURE_NAME
                cached_layer = Sdf.Layer.FindOrOpen(str(capture_path)) if cached else None
                if cached:
                    self.assertIsNotNone(cached_layer)
                capture_path.unlink()
                await self._open_project_from_home(project_path)
                await self._wait_for_stagecraft_project(project_path)
                self.assertEqual(cached, cached_layer in self._usd_context.get_stage().GetLayerStack())
                self.assertIsNotNone(await self._wait_for_visible_window(_PROJECT_WIZARD_TITLE, timeout_steps=120))
                self.assertFalse(any(self._usd_context.get_stage_loading_status()[1:]))
                self.assertFalse(self._usd_context.get_stage_streaming_status())

                # Cancelling the required repair closes the incomplete project and returns to Home.
                cancel = await self._wait_for_widget(
                    f"{_PROJECT_WIZARD_TITLE}//Frame/**/Button[*].identifier=='CancelButton'"
                )
                self.assertIsNotNone(cancel)
                await cancel.click()
                await ui_test.human_delay()
                async with asyncio.timeout(10):
                    while self._usd_context.get_stage() is not None or not self._is_window_visible(
                        WindowNames.HOME_PAGE
                    ):
                        await ui_test.human_delay()
                self.assertFalse(self._is_window_visible(_PROJECT_WIZARD_TITLE))

    async def test_direct_open_with_populated_invalid_deps_cancel_preserves_files(self):
        """Declining dependency replacement preserves files and unloads the incomplete project."""
        project_path = self._copy_project()
        deps_directory = project_path.parent / _REMIX_DEPENDENCIES_FOLDER
        if deps_directory.is_symlink():
            deps_directory.unlink()
        else:
            deps_directory.rmdir()
        deps_directory.mkdir()
        existing_file = deps_directory / "existing.txt"
        existing_file.write_text("keep", encoding="utf-8")

        # Direct USD opening also requires consent before the repair wizard may replace populated dependencies.
        await self._usd_context.open_stage_async(str(project_path))
        self.assertIsNotNone(await self._wait_for_visible_window(_INVALID_DEPS_DIALOG_TITLE, timeout_steps=120))
        self.assertFalse(self._is_window_visible(_PROJECT_WIZARD_TITLE))
        cancel = await self._wait_for_widget(f"{_INVALID_DEPS_DIALOG_TITLE}//Frame/**/Button[*].text=='Cancel'")
        self.assertIsNotNone(cancel)
        await cancel.click()
        await ui_test.human_delay()

        # Declining replacement keeps the user's files and returns to Home without retaining an invalid project.
        async with asyncio.timeout(10):
            while self._usd_context.get_stage() is not None or not self._is_window_visible(WindowNames.HOME_PAGE):
                await ui_test.human_delay()
        self.assertEqual(existing_file.read_text(encoding="utf-8"), "keep")

    async def test_open_project_with_valid_capture_stays_in_workspace(self):
        """Load a valid capture completely without presenting the repair wizard."""
        project_path = self._copy_project()
        # Normal project opening must finish loading and streaming into the workspace without a repair prompt.
        await self._open_project_from_home(project_path)
        await self._wait_for_stagecraft_project(project_path)
        self.assertIsNotNone(
            await self._wait_for_widget(f"{WindowNames.SIDEBAR}//Frame/**/Image[*].name=='Modding'", timeout_steps=120)
        )
        self.assertFalse(self._is_window_visible(_PROJECT_WIZARD_TITLE))

    async def test_missing_capture_opens_existing_picker_and_saves_selected_capture(self):
        """Repair a missing capture through the required wizard after project loading finishes."""
        project_path = self._copy_project()
        capture_stage = Usd.Stage.Open(
            str(project_path.parent / _REMIX_DEPENDENCIES_FOLDER / _REMIX_CAPTURE_FOLDER / _SECOND_CAPTURE_NAME)
        )
        settings = capture_stage.DefinePrim(CAPTURED_REMIX_SETTINGS, "RenderSettings")
        settings.CreateAttribute(CAPTURED_REMIX_CONFIG_LEGACY_ATTR, Sdf.ValueTypeNames.StringArray).Set(_LEGACY_CONFIG)
        capture_stage.GetRootLayer().Save()
        project_layer = Sdf.Layer.FindOrOpen(str(project_path))
        project_layer.subLayerPaths[-1] = _MISSING_CAPTURE_PATH
        project_layer.Save()

        # The loaded project must automatically require capture selection before modding continues.
        await self._open_project_from_home(project_path)
        await self._wait_for_stagecraft_project(project_path)
        imported_configs = []

        def capture_imported():
            prim = self._usd_context.get_stage().GetPrimAtPath(CAPTURED_REMIX_SETTINGS)
            attribute = prim.GetAttribute(CAPTURED_REMIX_CONFIG_ATTR) if prim else None
            imported_configs.append(list(attribute.Get()) if attribute else None)

        self._capture_import_subscription = _get_event_manager_instance().subscribe_global_custom_event(
            GlobalEventNames.CAPTURE_LAYER_IMPORTED.value, capture_imported
        )
        self.addCleanup(setattr, self, "_capture_import_subscription", None)
        await self._select_capture_and_verify_saved(project_path, _MISSING_CAPTURE_PATH)
        self.assertEqual(imported_configs, [_LEGACY_CONFIG])
        attribute = (
            self._usd_context.get_stage()
            .GetPrimAtPath(CAPTURED_REMIX_SETTINGS)
            .GetAttribute(CAPTURED_REMIX_CONFIG_ATTR)
        )
        self.assertEqual(list(attribute.Get()), _LEGACY_CONFIG)

    async def test_open_project_with_capture_selection_saves_and_opens_selected_capture(self):
        """Open with Capture shows its picker before loading the project stage."""
        project_path = self._copy_project()
        await self._close_open_stage()
        # The Open with Capture action must select a capture before opening the saved project.
        _get_event_manager_instance().call_global_custom_event(
            GlobalEventNames.LOAD_PROJECT_PATH.value, str(project_path), select_capture=True
        )
        self.assertIsNotNone(await self._wait_for_visible_window(_PROJECT_WIZARD_TITLE, timeout_steps=120))
        self.assertIsNone(self._usd_context.get_stage())
        await self._select_capture_and_verify_saved(
            project_path, f"./{_REMIX_DEPENDENCIES_FOLDER}/{_REMIX_CAPTURE_FOLDER}/{_CAPTURE_NAME}"
        )

    async def _select_capture_and_verify_saved(self, project_path: Path, displaced_capture_path: str):
        """Choose the alternate capture through the wizard and verify its saved and composed result."""
        self.assertIsNotNone(await self._wait_for_visible_window(_PROJECT_WIZARD_TITLE, timeout_steps=120))
        second_capture_label = await self._wait_for_capture_label(_SECOND_CAPTURE_NAME)
        self.assertIsNotNone(second_capture_label)
        await second_capture_label.click()
        await ui_test.human_delay()

        open_button = await self._wait_for_widget(
            f"{_PROJECT_WIZARD_TITLE}//Frame/**/Button[*].identifier=='NextButton'", timeout_steps=120
        )
        self.assertIsNotNone(open_button)
        with patch.object(omni.client, "create_checkpoint", return_value=(omni.client.Result.OK, None)) as checkpoint:
            await open_button.click()
            await ui_test.human_delay()
            async with asyncio.timeout(10):
                while _SECOND_CAPTURE_NAME not in project_path.read_text():
                    await ui_test.human_delay()
            await self._wait_for_stagecraft_project(project_path)
        checkpoint.assert_called_once_with(str(project_path), "", force=True)

        # The saved workfile drops the broken reference and the live stage composes the selected capture.
        expected_capture_path = f"./{_REMIX_DEPENDENCIES_FOLDER}/{_REMIX_CAPTURE_FOLDER}/{_SECOND_CAPTURE_NAME}"
        project_layer = Sdf.Layer.OpenAsAnonymous(str(project_path))
        self.assertIn(expected_capture_path, project_layer.subLayerPaths)
        self.assertNotIn(displaced_capture_path, project_layer.subLayerPaths)
        live_layers = {
            Path(layer.realPath).resolve() for layer in self._usd_context.get_stage().GetLayerStack() if layer.realPath
        }
        self.assertIn((project_path.parent / expected_capture_path).resolve(), live_layers)
        self.assertNotIn((project_path.parent / displaced_capture_path).resolve(), live_layers)

    async def _open_project_from_home(self, project_path: Path):
        """Choose the fixture through Home's Open button and the real project picker."""
        await _load_layout(_get_quicklayout_config(LayoutFiles.HOME_PAGE))
        settings = get_settings()
        previous_directory = settings.get(_LAST_SELECTED_DIRECTORY_SETTING) or ""
        self.addCleanup(settings.set, _LAST_SELECTED_DIRECTORY_SETTING, previous_directory)
        settings.set(_LAST_SELECTED_DIRECTORY_SETTING, project_path.parent.as_posix())
        open_button = await self._wait_for_widget(f"{WindowNames.HOME_PAGE}//Frame/**/Button[*].text=='Open'")
        self.assertIsNotNone(open_button)
        await open_button.click()
        await ui_test.human_delay()

        # The remembered picker directory points at this test's real project, so select its filename normally.
        filename = await self._wait_for_widget(
            f"{_OPEN_PROJECT_PICKER_TITLE}//Frame/**/StringField[*].style_type_name_override=='Field'"
        )
        self.assertIsNotNone(filename)
        await filename.input(project_path.name, end_key=KeyboardInput.ENTER)
        await ui_test.human_delay()
        apply_button = await self._wait_for_widget(f"{_OPEN_PROJECT_PICKER_TITLE}//Frame/**/Button[*].text=='Open'")
        self.assertIsNotNone(apply_button)
        async with asyncio.timeout(10):
            while not apply_button.widget.enabled:
                await ui_test.human_delay()
        await apply_button.click()
        await ui_test.human_delay()

    def _copy_project(self, case: str = "") -> Path:
        """Copy the centralized project with linked dependencies and an alternate capture."""
        project_root = Path(self._temp_dir.name) / case / "project_example"
        shutil.copytree(_get_test_data("usd/project_example"), project_root)
        project_path = project_root / "combined.usda"
        deps_path = project_path.parent / _REMIX_DEPENDENCIES_FOLDER
        remix_path = project_path.parent.parent / _REMIX_FOLDER
        shutil.move(deps_path, remix_path)
        project_directory = remix_path / "mods" / project_path.parent.name
        shutil.rmtree(project_directory)
        shutil.move(project_path.parent, project_directory)
        project_path = project_directory / project_path.name
        deps_path = project_directory / _REMIX_DEPENDENCIES_FOLDER
        captures_path = remix_path / _REMIX_CAPTURE_FOLDER
        shutil.copy(captures_path / _CAPTURE_NAME, captures_path / _SECOND_CAPTURE_NAME)
        _create_folder_symlinks([(deps_path, remix_path)], create_junction=True)
        return project_path

    async def _wait_for_stagecraft_project(self, project_path: Path):
        """Wait until the requested live project has completed USD loading and streaming."""
        async with asyncio.timeout(30):
            while True:
                stage = self._usd_context.get_stage()
                if stage and Path(stage.GetRootLayer().realPath).resolve() == project_path.resolve():
                    busy = (
                        any(self._usd_context.get_stage_loading_status()[1:])
                        or self._usd_context.get_stage_streaming_status()
                    )
                    if not busy:
                        return
                    self.assertFalse(self._is_window_visible(_PROJECT_WIZARD_TITLE))
                await ui_test.human_delay()

    async def _wait_for_capture_label(self, capture_name: str):
        for _ in range(120):
            for label in ui_test.find_all(f"{_PROJECT_WIZARD_TITLE}//Frame/**/Label[*].identifier=='item_title'"):
                if label.widget.visible and label.widget.text == capture_name:
                    return label
            await ui_test.wait_n_updates(2)
        return None

    async def _close_open_stage(self):
        if self._usd_context is not None and self._usd_context.can_close_stage():
            self._usd_context.get_selection().clear_selected_prim_paths()
            await ui_test.wait_n_updates(5)
            await self._usd_context.close_stage_async()
            await ui_test.wait_n_updates(5)

    @staticmethod
    async def _wait_for_visible_window(title: str, timeout_steps: int = 80):
        for _ in range(timeout_steps):
            window = TestCaptureRepairOnOpen._find_visible_window(title)
            if window:
                return window
            await ui_test.wait_n_updates(2)
        return None

    @staticmethod
    async def _wait_for_widget(query: str, timeout_steps: int = 80):
        for _ in range(timeout_steps):
            widget = ui_test.find(query)
            if widget:
                return widget
            await ui_test.wait_n_updates(2)
        return None

    @staticmethod
    def _is_window_visible(title: str) -> bool:
        return bool(TestCaptureRepairOnOpen._find_visible_window(title))

    @staticmethod
    def _find_visible_window(title: str) -> ui.Window | None:
        for window in ui.Workspace.get_windows():
            if window.title == title and window.visible:
                return window
        return None

    @staticmethod
    async def _destroy_test_windows():
        _destroy_file_picker()
        if _project_wizard_extension._INSTANCE is not None:
            _project_wizard_extension._INSTANCE.destroy()
            _project_wizard_extension._INSTANCE = None
        for prompt in list(PromptManager._prompts):
            if prompt._title in {_INVALID_DEPS_DIALOG_TITLE, _PROJECT_WIZARD_TITLE}:
                prompt.destroy()
        for window in list(ui.Workspace.get_windows()):
            if window.title in {_INVALID_DEPS_DIALOG_TITLE, _PROJECT_WIZARD_TITLE}:
                window.visible = False
        await ui_test.wait_n_updates(5)
