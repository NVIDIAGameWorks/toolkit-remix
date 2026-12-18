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

import dataclasses
import re
from pathlib import Path

import omni.kit.test
from lightspeed.trex.menu.workfile.agentic_prompt import PromptFacts, build_agentic_remix_prompt

__all__ = ["TestAgenticPrompt"]

_GAME = Path("C:/Games/PortalRTX")
_FACTS = PromptFacts(
    game_name="Portal with RTX",
    game_folder=_GAME,
    project_path="C:/Projects/PortalDemo/PortalDemo.usda",
    mcp_url="http://127.0.0.1:18014/mcp/",
    toolkit_folder=Path("C:/RTX Remix"),
    skills_folder=Path("C:/RTX Remix/skills"),
    runtime_version="remix-1.7.0",
    # Not the settings' defaults, so a prompt that ignored a setting would fail.
    arc_urls=("https://example.com/arc.git", "https://example.org/arc.git"),
    runtime_install_url="https://example.com/install-runtime.html",
    comfy_mcp_url="https://example.com/comfy-mcp",
    comfy_install_url="https://example.com/comfyui-portable",
    comfy_manager_url="https://example.com/comfyui-manager",
    home=Path("C:/Users/Ada Lovelace"),
)
_GAME_STEP = "Get the game ready for the in-game view tools"


def _steps(prompt: str) -> list[str]:
    return re.findall(r"^(\d+)\. ", prompt, flags=re.MULTILINE)


def _step(prompt: str, start: str) -> str:
    """Return the numbered step that starts with `start`."""
    return next(line for line in prompt.splitlines() if re.match(rf"\d+\. {re.escape(start)}", line))


class TestAgenticPrompt(omni.kit.test.AsyncTestCase):
    """The Agentic Remix setup prompt follows the project and the chosen options."""

    async def test_core_sections_always_present(self):
        prompt = build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=False)

        self.assertIn("I want to mod Portal with RTX with RTX Remix.", prompt)
        self.assertIn("MCP server: http://127.0.0.1:18014/mcp/", prompt)
        self.assertIn("name it `remix`", prompt)
        self.assertIn(str(Path("C:/RTX Remix/skills")), prompt)
        self.assertNotIn("overlay", prompt)
        self.assertNotIn("ComfyUI", prompt)

    async def test_game_step_turns_on_the_view_tools_in_the_games_rtx_conf(self):
        step = _step(build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=False), _GAME_STEP)

        self.assertIn(f"`rtx.visibleSetDump.enable = True` in {_GAME / 'rtx.conf'}", step)
        # The runtime applies the lines after a `[section]` only to the program that section names.
        self.assertIn("before the first line that starts with `[`", step)

    async def test_game_step_has_the_agent_tell_the_user_to_update_a_runtime_older_than_1_7(self):
        facts = dataclasses.replace(_FACTS, runtime_version="remix-1.6.1")

        step = _step(build_agentic_remix_prompt(facts, overlay=False, comfyui=False), _GAME_STEP)

        self.assertIn("runtime, remix-1.6.1, is older than 1.7", step)
        self.assertIn("tell me to update it", step)
        self.assertIn(_FACTS.runtime_install_url, step)

    async def test_game_step_asks_for_no_update_unless_the_runtime_is_known_to_be_older(self):
        # 1.10 is newer than 1.7, which comparing the text would get wrong. A build of the main branch logs no release,
        # and a game that never ran with Remix has no log to read.
        for runtime_version in (
            "remix-1.7.0",
            "remix-1.7",
            "remix-1.10.0",
            "remix-1.7.0+3f2a9c1d",
            "remix-main+c3645d65",
            None,
        ):
            facts = dataclasses.replace(_FACTS, runtime_version=runtime_version)

            step = _step(build_agentic_remix_prompt(facts, overlay=False, comfyui=False), _GAME_STEP)

            self.assertNotIn("update it", step, runtime_version)

    async def test_reused_installs_are_brought_up_to_date(self):
        # An older overlay checkout has no -Toolkit, and older skills stay stale if a reused folder counts as done.
        prompt = build_agentic_remix_prompt(_FACTS, overlay=True, comfyui=False)

        self.assertIn("git pull", _step(prompt, "Install the in-game overlay"))
        self.assertIn("replacing older copies", _step(prompt, "Connect to the Toolkit"))

    async def test_comfy_mcp_is_added_for_all_folders_and_the_restart_command_is_given(self):
        # The overlay's chats run in their own folder, where a server added for one folder is missing.
        prompt = build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=True)

        self.assertIn("for all folders", _step(prompt, "Set up ComfyUI"))
        self.assertIn("launch --background", _step(prompt, "Finish."))
        self.assertNotIn("launch --background", _step(build_agentic_remix_prompt(_FACTS, False, False), "Finish."))

    async def test_comfy_workspace_in_a_home_with_a_space_asks_for_another_folder(self):
        # The AI tools docs warn against ComfyUI paths with spaces.
        spaced = _step(build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=True), "Set up ComfyUI")
        plain = _step(
            build_agentic_remix_prompt(dataclasses.replace(_FACTS, home=Path("C:/Users/ada")), False, True),
            "Set up ComfyUI",
        )

        self.assertIn("without spaces", spaced)
        # The commands use the folder the user gives instead.
        self.assertIn('--workspace "<workspace>"', spaced)
        self.assertNotIn(f'--workspace "{_FACTS.home / "comfy"}"', spaced)
        self.assertNotIn("without spaces", plain)

    async def test_overlay_is_set_up_as_its_repository_describes_when_it_is_available(self):
        # The overlay's own instructions own its setup, so the prompt and the Toolkit's guide stay right before the
        # overlay is published and as its setup changes.
        step = _step(build_agentic_remix_prompt(_FACTS, overlay=True, comfyui=False), "Install the in-game overlay")

        for arc_url in _FACTS.arc_urls:
            self.assertIn(arc_url, step)
        # git asks for a GitHub sign-in at a repository that doesn't exist, which stalls the agent.
        self.assertIn("before you clone", step)
        self.assertIn("isn't available", step)
        self.assertIn(f'"{Path("C:/Users/Ada Lovelace/rtx-remix-agent-hud")}"', step)
        self.assertIn("Toolkit folder", step)
        self.assertNotIn("install-launcher", step)

    async def test_comfyui_section_uses_comfy_workspace_and_port_8188(self):
        prompt = build_agentic_remix_prompt(dataclasses.replace(_FACTS, home=Path("C:/Users/ada")), False, True)

        self.assertIn(_FACTS.comfy_mcp_url, prompt)
        self.assertIn(str(Path("C:/Users/ada/comfy")), prompt)
        self.assertIn("ComfyUI-RTX-Remix", prompt)
        self.assertIn("http://127.0.0.1:8188", prompt)
        # comfy-cli installed with pip puts ComfyUI's packages, PyTorch included, into the system Python; as a uv tool
        # it keeps them in a .venv inside the workspace, made with the tool's Python. The RTX Remix nodes pin packages
        # that have no wheels for the newest Python uv would pick.
        self.assertIn('uv tool install --python 3.12 "comfy-cli>=1.14.0"', prompt)
        # Without it, comfy-cli acts on its default workspace, which can be another ComfyUI install. The quotes keep the
        # backslashes in bash.
        self.assertIn(f'--workspace "{Path("C:/Users/ada/comfy")}"', prompt)
        self.assertNotIn("pip install", prompt)

    async def test_comfy_mcp_is_pinned_to_the_workspace_without_changing_the_users_default(self):
        # Comfy MCP's comfy-cli calls use the ComfyUI tree they run in before comfy-cli's default workspace, which can be
        # another install the user keeps.
        step = _step(build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=True), "Set up ComfyUI")

        self.assertIn("COMFY_PROJECT", step)
        self.assertNotIn("set-default", step)

    async def test_comfyui_step_gives_windows_on_arm_its_manual_steps(self):
        # Only the x64 setup is automatic, and the agent tells the two kinds of PC apart.
        step = _step(build_agentic_remix_prompt(_FACTS, overlay=False, comfyui=True), "Set up ComfyUI")

        self.assertIn("If this PC runs Windows on ARM", step)
        # The install page lists three Nvidia packages, so the step names the one for Windows on ARM.
        self.assertIn(f'"Nvidia GPU on Windows ARM64" portable package from {_FACTS.comfy_install_url}', step)
        # The portable package starts without ComfyUI Manager, which adds the Remix nodes and the nodes their templates
        # need.
        self.assertIn(_FACTS.comfy_manager_url, step)
        self.assertIn("skip the rest of this step", step)

    async def test_paths_are_resolved_for_any_shell(self):
        # Neither PowerShell nor bash expands %USERPROFILE%; comfy-cli would make a folder with that name.
        prompt = build_agentic_remix_prompt(_FACTS, overlay=True, comfyui=True)

        self.assertNotIn("%", prompt)

    async def test_finish_asks_for_a_game_restart_only_when_the_game_was_set_up(self):
        # A running game reads rtx.conf only when it starts.
        with_game = _step(build_agentic_remix_prompt(_FACTS, False, False), "Finish.")
        without_game = _step(
            build_agentic_remix_prompt(dataclasses.replace(_FACTS, game_folder=None), False, False), "Finish."
        )

        self.assertIn("restart it", with_game)
        self.assertNotIn("restart it", without_game)

    async def test_placeholders_when_no_project(self):
        facts = dataclasses.replace(_FACTS, game_name=None, game_folder=None, project_path=None, mcp_url=None)

        prompt = build_agentic_remix_prompt(facts, overlay=False, comfyui=False)

        self.assertIn("I want to mod <game name> with RTX Remix.", prompt)
        self.assertIn("MCP server: <MCP server URL>", prompt)
        self.assertIn("No project is open in the Toolkit", prompt)
        self.assertNotIn(_GAME_STEP, prompt)

    async def test_open_project_without_a_game_folder_says_its_game_is_not_found(self):
        # The project is open, but its deps link doesn't lead to the game's rtx-remix folder.
        prompt = build_agentic_remix_prompt(dataclasses.replace(_FACTS, game_folder=None), False, False)

        self.assertIn("The Toolkit can't find the game of the open project.", prompt)
        self.assertNotIn("No project is open", prompt)

    async def test_steps_are_numbered_in_order(self):
        no_game = dataclasses.replace(_FACTS, game_folder=None)

        self.assertEqual(_steps(build_agentic_remix_prompt(_FACTS, False, False)), ["1", "2", "3"])
        self.assertEqual(_steps(build_agentic_remix_prompt(_FACTS, True, True)), ["1", "2", "3", "4", "5"])
        self.assertEqual(_steps(build_agentic_remix_prompt(no_game, False, False)), ["1", "2"])
