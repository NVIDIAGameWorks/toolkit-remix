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
from typing import TypeVar
from unittest.mock import Mock, patch

import carb.settings
import omni.kit.clipboard
import omni.kit.test
import omni.kit.ui_test
import omni.ui
import omni.kit.window.about
import omni.kit.window.preferences
from lightspeed.common.constants import GlobalEventNames
from lightspeed.events_manager import get_instance as get_event_manager_instance
from lightspeed.layer_manager.core import LSS_LAYER_GAME_NAME, LayerManagerCore, LayerType
from lightspeed.trex.contexts.setup import Contexts
from lightspeed.trex.menu.workfile.extension import get_instance
from lightspeed.trex.menu.workfile.setup_ui import SetupUI
from omni.flux.utils.tests.context_managers import open_test_project

_MCP_ENDPOINT_SETTING = "/exts/lightspeed.trex.mcp.core/endpoint"
_PROMPT_LABEL = "Add-Ons//Frame/**/Label[*].name=='Monospace'"

# NOTE: This can be swapped out with typing.Self once we update our version of typing.
AsyncTestMenuT = TypeVar("AsyncTestMenuT", bound="AsyncTestMenu")


class AsyncTestMenu:
    """
    Helper context manager for testing the menu workfile burger menu.

    Example
    -------
    >>> async with AsyncTestMenu() as menu:
    ...     menu.click('properties')
    """

    _MENU_PATH_BY_IDENTIFIER = {
        "preferences": "Edit/Preferences",
        "about": "Help/About",
        "logs": "Help/Show Logs",
        "empty_stage": "File/Close Project",
        "agentic_remix": "Add-Ons/Agentic Remix",
        "ace_mod_kit": "Add-Ons/ACE Mod Kit Beta",
    }

    def __init__(self):
        self._is_built = False

        # Populated in `build` below.
        self._ui_builder: SetupUI | None = None

    @property
    def ui_builder(self) -> SetupUI:
        if self._ui_builder is None:
            raise RuntimeError("Need to build the menu first.")
        return self._ui_builder

    async def build(self):
        # Reuse the live extension instance so the test drives the actual menu entries registered
        # during extension startup.
        self._ui_builder = get_instance()
        if self._ui_builder is None:
            raise RuntimeError("Workfile menu extension is not loaded.")

        await omni.kit.ui_test.human_delay(10)
        self._is_built = True

    async def destroy(self):
        await omni.kit.ui_test.human_delay(10)
        self._ui_builder = None
        self._is_built = False

    async def __aenter__(self) -> AsyncTestMenuT:
        await self.build()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.destroy()

    async def click(self, identifier: str):
        """
        Helper to click a workfile menu entry through the real app menubar.
        """
        if not self._is_built:
            raise RuntimeError("Need to build the menu first.")

        await omni.kit.ui_test.menu_click(self._MENU_PATH_BY_IDENTIFIER[identifier], human_delay_speed=4)
        await omni.kit.ui_test.human_delay(10)


class TestWorkFileBurgerMenu(omni.kit.test.AsyncTestCase):
    async def test_properties(self):
        async with AsyncTestMenu() as menu:
            await menu.click("preferences")

            inst = omni.kit.window.preferences.get_instance()
            self.assertTrue(inst._window_is_visible)
            # NOTE: Use this helper to destroy the window to ensure the preferences instance keeps the proper state.
            inst.hide_preferences_window()
            await omni.kit.ui_test.human_delay(10)

    async def test_about(self):
        async with AsyncTestMenu() as menu:
            await menu.click("about")

            inst = omni.kit.window.about.get_instance()
            self.assertTrue(inst._is_visible())
            # NOTE: The about extension doesn't create/destroy the window just toggles its visibility.
            inst.show(False)
            await omni.kit.ui_test.human_delay(10)

    async def test_show_logs(self):
        with patch("lightspeed.trex.menu.workfile.setup_ui.open_file_using_os_default") as mock_open:
            async with AsyncTestMenu() as menu:
                await menu.click("logs")
        self.assertEqual(1, mock_open.call_count)

    async def test_unload_stage(self):
        async with AsyncTestMenu() as menu:
            on_new_workfile = Mock()
            subscription = menu.ui_builder.subscribe_create_new_workfile(on_new_workfile)

            await menu.click("empty_stage")

            self.assertEqual(1, on_new_workfile.call_count)
            del subscription

    async def test_add_ons_copy_the_prompt_of_the_open_project(self):
        # Arrange
        settings = carb.settings.get_settings()
        original_endpoint = settings.get(_MCP_ENDPOINT_SETTING)
        if original_endpoint is None:
            self.addCleanup(settings.destroy_item, _MCP_ENDPOINT_SETTING)
        else:
            self.addCleanup(settings.set, _MCP_ENDPOINT_SETTING, original_endpoint)
        settings.set(_MCP_ENDPOINT_SETTING, "http://127.0.0.1:18019/mcp/")
        self.addCleanup(omni.kit.clipboard.copy, omni.kit.clipboard.paste() or "")
        self.addCleanup(self._hide_window, "Add-Ons")
        copy_button = "Add-Ons//Frame/**/Button[*].text=='Copy Prompt'"
        agentic_remix_row = "Add-Ons//Frame/**/Label[*].text=='Agentic Remix'"
        ace_mod_kit_row = "Add-Ons//Frame/**/Label[*].text=='ACE Mod Kit Beta'"

        async with AsyncTestMenu() as menu:
            async with open_test_project("usd/project_example/combined.usda", "lightspeed.trex.app.resources"):
                # Act
                await menu.click("agentic_remix")
                await omni.kit.ui_test.find(copy_button).click()
                agentic_remix_prompt = omni.kit.clipboard.paste()

                await omni.kit.ui_test.find(ace_mod_kit_row).click()
                await omni.kit.ui_test.find(copy_button).click()
                ace_mod_kit_prompt = omni.kit.clipboard.paste()

            settings.set(_MCP_ENDPOINT_SETTING, "")
            await omni.kit.ui_test.find(agentic_remix_row).click()
            await omni.kit.ui_test.find(copy_button).click()
            closed_agentic_remix_prompt = omni.kit.clipboard.paste()

            await menu.click("ace_mod_kit")
            await omni.kit.ui_test.find(copy_button).click()
            closed_ace_mod_kit_prompt = omni.kit.clipboard.paste()

        # Assert
        self.assertIn("I want to mod testGame - Direct3D 9 with RTX Remix.", agentic_remix_prompt)
        self.assertIn("- MCP server: http://127.0.0.1:18019/mcp/", agentic_remix_prompt)
        # The test project has no link to a game.
        self.assertIn("The Toolkit can't find the game of the open project.", agentic_remix_prompt)
        self.assertIn("I want to mod testGame - Direct3D 9.", ace_mod_kit_prompt)
        self.assertIn("The game files are located here: <game path>", ace_mod_kit_prompt)
        self.assertIn("I want to mod <game name>.", closed_ace_mod_kit_prompt)
        self.assertIn("I want to mod <game name> with RTX Remix.", closed_agentic_remix_prompt)
        self.assertIn("- MCP server: <MCP server URL>", closed_agentic_remix_prompt)
        self.assertIn("No project is open in the Toolkit.", closed_agentic_remix_prompt)

    async def test_add_ons_options_change_the_agentic_remix_prompt(self):
        # Arrange
        self.addCleanup(self._hide_window, "Add-Ons")
        overlay_box = "Add-Ons//Frame/**/CheckBox[*].identifier=='add_on_option_overlay'"

        async with AsyncTestMenu() as menu:
            await menu.click("agentic_remix")
            without_overlay = omni.kit.ui_test.find(_PROMPT_LABEL).widget.text

            # Act
            await omni.kit.ui_test.find(overlay_box).click()
            await omni.kit.ui_test.human_delay()
            with_overlay = omni.kit.ui_test.find(_PROMPT_LABEL).widget.text
            await omni.kit.ui_test.find(overlay_box).click()
            await omni.kit.ui_test.human_delay()

        # Assert
        self.assertNotIn("Install the in-game overlay", without_overlay)
        self.assertIn("Install the in-game overlay", with_overlay)

    async def test_add_ons_show_the_headless_toolkit_in_file_explorer(self):
        # The headless Toolkit needs less VRAM; the link finds its launcher instead of the user searching for it.
        self.addCleanup(self._hide_window, "Add-Ons")
        link = "Add-Ons//Frame/**/Label[*].text=='Show the headless Toolkit in File Explorer'"

        # Stop at the OS: File Explorer selects the launcher with `/select,`, and without it runs the launcher.
        with patch("omni.flux.utils.common.path_utils.subprocess") as subprocess_mock:
            async with AsyncTestMenu() as menu:
                await menu.click("agentic_remix")
                await omni.kit.ui_test.find(link).click()

        subprocess_mock.call.assert_called_once()
        command = subprocess_mock.call.call_args.args[0]
        self.assertEqual(command[:2], ("explorer", "/select,"))
        launcher = Path(command[2])
        self.assertEqual(launcher.name, "lightspeed.app.trex.stagecraft.headless.bat")
        self.assertTrue(launcher.is_file())

    async def test_add_ons_refresh_the_visible_prompt_when_a_capture_is_imported(self):
        # Arrange
        self.addCleanup(self._hide_window, "Add-Ons")
        prompt_label = _PROMPT_LABEL

        async with AsyncTestMenu() as menu:
            async with open_test_project("usd/project_example/combined.usda", "lightspeed.trex.app.resources"):
                await menu.click("agentic_remix")
                capture = LayerManagerCore(context_name=Contexts.STAGE_CRAFT.value).get_layer_of_type(LayerType.capture)
                game_name = capture.customLayerData[LSS_LAYER_GAME_NAME]
                capture.customLayerData = {**capture.customLayerData, LSS_LAYER_GAME_NAME: "Portal"}
                try:
                    # Act: SwitchCaptureCommand and the capture import send this event at the end.
                    get_event_manager_instance().call_global_custom_event(GlobalEventNames.CAPTURE_LAYER_IMPORTED.value)
                    await omni.kit.ui_test.human_delay()
                    prompt = omni.kit.ui_test.find(prompt_label).widget.text
                finally:
                    capture.customLayerData = {**capture.customLayerData, LSS_LAYER_GAME_NAME: game_name}

        # Assert: no click happened, so only the capture subscription can show the new name.
        self.assertIn("I want to mod Portal with RTX Remix.", prompt)

    @staticmethod
    def _hide_window(title: str) -> None:
        window = omni.ui.Workspace.get_window(title)
        if window:
            window.visible = False
