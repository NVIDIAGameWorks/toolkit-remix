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

__all__ = ["PromptFacts", "build_agentic_remix_prompt"]

import re
from dataclasses import dataclass
from pathlib import Path

# A release runtime logs its version as `remix-1.7.0`, and a build between releases adds `+<commit>`. A build of the main
# branch logs `remix-main+<commit>`, which tells nothing about its age.
_RELEASE = re.compile(r"remix-(\d+)\.(\d+)(?:\.(\d+))?")
# The oldest runtime release with the in-game view tools.
_VIEW_TOOLS_RELEASE = (1, 7, 0)


@dataclass(frozen=True)
class PromptFacts:
    """What the Toolkit knows for the Agentic Remix setup prompt. None stands for a value it doesn't have."""

    game_name: str | None
    game_folder: Path | None
    project_path: str | None
    mcp_url: str | None
    toolkit_folder: Path
    skills_folder: Path
    # The version the game's runtime logged the last time the game ran, such as `remix-1.7.0`.
    runtime_version: str | None
    # The pages the prompt sends the agent to, from the window's settings: the overlay (ARC) repository, the runtime
    # install guide, Comfy MCP's Quickstart, ComfyUI's portable install page and the ComfyUI Manager guide. The overlay
    # installs from the first of its pages that opens.
    arc_urls: tuple[str, ...]
    runtime_install_url: str
    comfy_mcp_url: str
    comfy_install_url: str
    comfy_manager_url: str
    # The user's home folder, which holds the overlay and the ComfyUI workspace. A path written out, rather than
    # %USERPROFILE%, works in every shell an agent runs commands in.
    home: Path


def _connect(facts: PromptFacts) -> str:
    return (
        "Connect to the Toolkit. Add the MCP server above to your own settings, for all folders and not only this one, "
        f"and name it `remix`. Copy each folder inside {facts.skills_folder} into the folder your app loads skills "
        "from for every project, replacing older copies. Then check with your app's MCP list command that `remix` is "
        "connected."
    )


def _release(version: str | None) -> tuple[int, ...] | None:
    match = _RELEASE.match(version or "")
    return tuple(int(number or 0) for number in match.groups()) if match else None


def _game(facts: PromptFacts) -> str:
    step = (
        "Get the game ready for the in-game view tools. Set `rtx.visibleSetDump.enable = True` in "
        f"{facts.game_folder / 'rtx.conf'}: change that line if it is there, otherwise add it before the first line "
        "that starts with `[`, creating the file if it is missing."
    )
    game = _release(facts.runtime_version)
    if game and game < _VIEW_TOOLS_RELEASE:
        step += (
            f" The game's RTX Remix runtime, {facts.runtime_version}, is older than 1.7, which the view tools need: "
            f"tell me to update it as {facts.runtime_install_url} describes."
        )
    return step


def _overlay(facts: PromptFacts) -> str:
    # The overlay's own instructions own its setup, so this step stays right before it is published and as it changes.
    return (
        f"Install the in-game overlay (ARC) from the first of these pages that opens: {', '.join(facts.arc_urls)}. "
        "Check them with a web request before you clone, because git asks for a GitHub sign-in at a repository that "
        "doesn't exist. If none opens, tell me it isn't available yet and skip this step. "
        f'Get it into "{facts.home / "rtx-remix-agent-hud"}", or update that folder with '
        "`git pull` if it is there. Then set it up for the Toolkit folder above as the repository's instructions for "
        "agents describe, and tell me how I start a session."
    )


def _comfyui(facts: PromptFacts) -> str:
    workspace = facts.home / "comfy"
    if " " in str(workspace):
        use_workspace = (
            "Ask me for a directory path without spaces for the workspace: some ComfyUI nodes can't handle the space in "
            f"{workspace}."
        )
        argument = "<workspace>"
    else:
        use_workspace = f"Use the workspace {workspace}."
        argument = str(workspace)
    return (
        "Set up ComfyUI for the AI texture tools. If this PC runs Windows on ARM, it can't be set up automatically "
        'yet: tell me to download and extract ComfyUI\'s "Nvidia GPU on Windows ARM64" portable package from '
        f"{facts.comfy_install_url}, turn on its ComfyUI Manager as {facts.comfy_manager_url} describes, use the "
        'Manager to add "NVIDIA RTX Remix Nodes" and the custom nodes its template workflows need, and run ComfyUI on '
        "port 8188, then skip the rest of this step. "
        "Otherwise, install comfy-cli and Comfy MCP as uv tools, never into the system Python: "
        '`uv tool install --python 3.12 "comfy-cli>=1.14.0"` and `uv tool install comfy-mcp`, installing uv first if '
        f"it is missing. {use_workspace} Run every comfy command with "
        f'`--workspace "{argument}"` before its subcommand, so my other ComfyUI installs stay as they are, and leave '
        "comfy-cli's default workspace as it is. Reuse the workspace if it exists; otherwise tell me it takes several "
        "GB, then create it with `install` for an NVIDIA GPU, which keeps ComfyUI's packages in a .venv inside the "
        "workspace. Add Comfy MCP to your own settings for all folders, as its Quickstart at "
        f"{facts.comfy_mcp_url} describes, with the full paths of `comfy-mcp` and `comfy` from the folder "
        "`uv tool dir --bin` prints, and with `COMFY_PROJECT` set to the workspace, which makes Comfy MCP work on it. "
        "Install the RTX Remix node pack with `node install ComfyUI-RTX-Remix`, then the custom nodes its template "
        "workflows need, with `node install-deps --workflow <template>` for each template in the pack. Skip their "
        "models: the templates download them the first time they run. Start ComfyUI with `launch --background` so it "
        "listens on http://127.0.0.1:8188, where the Toolkit connects. If another program already uses port 8188, ask "
        "me to close it. During this setup run the `comfy` command directly: Comfy MCP's tools appear only in new chats."
    )


def _finish(facts: PromptFacts, comfyui: bool) -> str:
    # A running game reads its rtx.conf only when it starts.
    game_restart = (
        "If the game is running, tell me to restart it for the in-game view tools. " if facts.game_folder else ""
    )
    restart = (
        'If you set up ComfyUI with comfy-cli, tell me that `comfy --workspace "<workspace>" launch --background`, '
        "with the workspace you used, starts ComfyUI again after a restart. "
        if comfyui
        else ""
    )
    return (
        f"Finish. {game_restart}{restart}Tell me in a few lines what you set up and anything I still need to do. New "
        "chats get the Remix tools; to keep using this chat, I can exit it and resume it with your app's resume "
        "command."
    )


def build_agentic_remix_prompt(facts: PromptFacts, overlay: bool, comfyui: bool) -> str:
    """Build the prompt that has the user's agent set up Agentic Remix.

    Args:
        facts: What the Toolkit knows about itself, the open project and its game.
        overlay: Whether to install the in-game overlay (ARC).
        comfyui: Whether to set up ComfyUI for the AI texture tools.

    Returns:
        The prompt, with numbered steps in a fixed order. Every step skips work that is already done.
    """
    header = [
        f"I want to mod {facts.game_name or '<game name>'} with RTX Remix. The RTX Remix Toolkit is running. Set up "
        "Agentic Remix for me: do the steps below in order, skip anything that is already done, and ask me when "
        "something is unclear.",
        "",
        "Facts from the Toolkit:",
        f"- MCP server: {facts.mcp_url or '<MCP server URL>'}",
        f"- Toolkit folder: {facts.toolkit_folder}",
        f"- Skills: {facts.skills_folder}",
        f"- Project: {facts.project_path or '<project path>'}",
        f"- Game folder: {facts.game_folder or '<game folder>'}",
        "",
    ]
    if facts.game_folder is None:
        # Opening a project whose link to its game is broken asks for the game's rtx-remix folder.
        missing = (
            "No project is open in the Toolkit."
            if facts.project_path is None
            else "The Toolkit can't find the game of the open project."
        )
        header += [
            f"{missing} After step 1, ask me to open my project in the Toolkit and copy this prompt again.",
            "",
        ]
    steps = [_connect(facts)]
    if facts.game_folder is not None:
        steps.append(_game(facts))
    if overlay:
        steps.append(_overlay(facts))
    if comfyui:
        steps.append(_comfyui(facts))
    steps.append(_finish(facts, comfyui))
    numbered = [f"{number}. {step}" for number, step in enumerate(steps, start=1)]
    return "\n".join(header + numbered)
