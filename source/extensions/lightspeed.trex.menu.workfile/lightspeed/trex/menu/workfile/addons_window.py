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

__all__ = ["ADD_ONS", "AddOn", "AddOnsWindow", "find_ace_mod_kit_skills"]

import contextlib
import os
import re
import webbrowser
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import carb.settings
import carb.tokens
import omni.kit.clipboard
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common.constants import REMIX_DEPENDENCIES_FOLDER, REMIX_FOLDER, GlobalEventNames
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LSS_LAYER_GAME_NAME, LayerManagerCore, LayerType
from lightspeed.trex.contexts.setup import Contexts
from omni.flux.utils.common.path_utils import open_file_using_os_default

from .agentic_prompt import PromptFacts, build_agentic_remix_prompt

# The window's settings, which hold the pages the add-ons and the setup prompt link to.
_SETTINGS_ROOT = "/exts/lightspeed.trex.menu.workfile"
# Folder names of the submodules in the rtx-remix repository,
# which holds the Toolkit and the ACE Mod Kit Beta side by side.
_TOOLKIT_SUBMODULE = "toolkit-remix"
_ACE_MOD_KIT_SUBMODULE = "ace-mod-kit"
# The game's runtime logs its version first when the game starts, in the rtx-remix folder that the project links to.
_RUNTIME_LOG = Path(REMIX_FOLDER, "logs", "remix-dxvk.log")
# The version line is among the first lines of the log, under 1 KB in, while the whole log grows to megabytes as the
# game runs. Reading the first 4 KB finds the line with room to spare and keeps a large log from being read whole.
_RUNTIME_LOG_START = 4 * 1024
_RUNTIME_VERSION = re.compile(r"DXVK_Remix: (\S+)")
_HEADLESS_LAUNCHER = "lightspeed.app.trex.stagecraft.headless.bat"


class AddOnState(Enum):
    BUILT_IN = "Built-in"
    INSTALLED = "Installed"
    AVAILABLE = "Available"

    @property
    def style_name(self) -> str:
        return f"AddOnBadge{self.name.title().replace('_', '')}"


@dataclass(frozen=True)
class ProjectInfo:
    game_name: str = "<game name>"
    game_path: str = "<game path>"
    project_path: str = "<project path>"


@dataclass(frozen=True)
class AddOnOption:
    key: str
    label: str


@dataclass(frozen=True)
class AddOnDetails:
    state: AddOnState
    summary: str
    description: str
    link_text: str
    url: str
    prompt: str
    # Checkboxes shown above the prompt. Their values reach `AddOn.get_details` by key.
    options: tuple[AddOnOption, ...] = ()
    # A note about a file and a link that shows the file selected in the file explorer. Both show only when it exists.
    reveal_note: str = ""
    reveal_text: str = ""
    reveal_path: Path | None = None


@dataclass(frozen=True)
class AddOn:
    action_id: str
    title: str
    get_details: Callable[[ProjectInfo, Mapping[str, bool]], AddOnDetails]


def find_ace_mod_kit_skills(app_path: Path) -> Path | None:
    """
    Find the skills of an ACE Mod Kit Beta cloned next to the Toolkit in the rtx-remix repository.

    Args:
        app_path: A folder inside the Toolkit checkout.

    Returns:
        The skills folder of the ACE Mod Kit Beta, or None if it holds no skill.
    """
    toolkit = next((p for p in (app_path, *app_path.parents) if p.name.lower() == _TOOLKIT_SUBMODULE), None)
    if toolkit is None:
        return None
    skills = toolkit.parent / _ACE_MOD_KIT_SUBMODULE / ".agents" / "skills"
    return skills if any(skills.glob("*/SKILL.md")) else None


def _get_game_name(layer) -> str | None:
    name = layer.customLayerData.get(LSS_LAYER_GAME_NAME) if layer else None
    # The prompts put the name in one sentence, so accept only one nonblank line.
    return name.strip() if isinstance(name, str) and name.strip() and len(name.splitlines()) == 1 else None


def _get_project_info() -> ProjectInfo:
    """Read the game name, game path and project path of the open project. Missing values stay placeholders."""
    layer_manager = LayerManagerCore(context_name=Contexts.STAGE_CRAFT.value)
    project = layer_manager.get_layer_of_type(LayerType.workfile)
    if not project or not project.realPath:
        return ProjectInfo()
    project_path = os.path.normpath(project.realPath)
    # Older projects keep the game name only in the replacement layer.
    game_name = _get_game_name(layer_manager.get_layer_of_type(LayerType.capture)) or _get_game_name(
        layer_manager.get_layer_of_type(LayerType.replacement)
    )
    game_path = None
    # The project's deps folder links to <game path>/rtx-remix. A looping link raises RuntimeError on resolve().
    with contextlib.suppress(OSError, RuntimeError):
        remix_folder = (Path(project_path).parent / REMIX_DEPENDENCIES_FOLDER).resolve()
        if remix_folder.is_dir() and remix_folder.name.lower() == REMIX_FOLDER:
            game_path = str(remix_folder.parent)
    return ProjectInfo(
        game_name=game_name or ProjectInfo.game_name,
        game_path=game_path or ProjectInfo.game_path,
        project_path=project_path,
    )


def _resolve_app_path(path: str) -> Path:
    return _resolve_token(f"${{app}}/{path}")


def _resolve_token(path: str) -> Path:
    return Path(os.path.normpath(str(carb.tokens.get_tokens_interface().resolve(path))))


def _get_mcp_endpoint() -> str | None:
    # lightspeed.trex.mcp.core sets this only while the MCP server of this process listens on the endpoint.
    return carb.settings.get_settings().get("/exts/lightspeed.trex.mcp.core/endpoint") or None


def _get_setting(name: str) -> str:
    return carb.settings.get_settings().get(f"{_SETTINGS_ROOT}/{name}") or ""


def _get_game_runtime_version(game_folder: Path) -> str | None:
    """Return the version that the game's runtime logged the last time the game ran with it, if any."""
    try:
        with open(game_folder / _RUNTIME_LOG, encoding="utf-8", errors="replace") as log:
            match = _RUNTIME_VERSION.search(log.read(_RUNTIME_LOG_START))
    except OSError:
        return None
    return match.group(1) if match else None


def _get_agentic_remix_facts(info: ProjectInfo) -> PromptFacts:
    game_folder = None if info.game_path == ProjectInfo.game_path else Path(info.game_path)
    return PromptFacts(
        game_name=None if info.game_name == ProjectInfo.game_name else info.game_name,
        game_folder=game_folder,
        project_path=None if info.project_path == ProjectInfo.project_path else info.project_path,
        mcp_url=_get_mcp_endpoint(),
        toolkit_folder=_resolve_app_path(".."),
        skills_folder=_resolve_app_path("../skills"),
        runtime_version=_get_game_runtime_version(game_folder) if game_folder else None,
        arc_urls=tuple(carb.settings.get_settings().get(f"{_SETTINGS_ROOT}/agentic_remix_arc_urls") or ()),
        runtime_install_url=_get_setting("agentic_remix_runtime_install_url"),
        comfy_mcp_url=_get_setting("agentic_remix_comfy_mcp_url"),
        comfy_install_url=_get_setting("agentic_remix_comfy_install_url"),
        comfy_manager_url=_get_setting("agentic_remix_comfy_manager_url"),
        home=Path.home(),
    )


# The Agentic Remix checkboxes. The prompt reads each value by the key of the same option.
_OVERLAY_OPTION = AddOnOption("overlay", "In-game overlay (ARC)")
_COMFYUI_OPTION = AddOnOption("comfyui", "ComfyUI for AI texture tools")


def _get_agentic_remix_details(info: ProjectInfo, options: Mapping[str, bool]) -> AddOnDetails:
    # The launcher sits next to the kit folder it starts.
    launcher = _resolve_token(f"${{kit}}/../{_HEADLESS_LAUNCHER}")
    return AddOnDetails(
        state=AddOnState.BUILT_IN,
        summary="Mod games with an AI agent",
        description=(
            "Use an AI agent, such as Claude Code or Codex, to mod this game in plain language. It can swap models "
            "and textures, change materials, edit lights, move objects in the open RTX Remix project, and tell what "
            "you're looking at in the running game.\n\n"
            "To set it up, pick the extras you want and copy the prompt below into your agent. The agent connects to "
            "the Toolkit over MCP, gets the game ready and installs the extras."
        ),
        link_text="Read the setup guide",
        url=_get_setting("agentic_remix_guide_url"),
        prompt=build_agentic_remix_prompt(
            _get_agentic_remix_facts(info),
            overlay=options.get(_OVERLAY_OPTION.key, False),
            comfyui=options.get(_COMFYUI_OPTION.key, False),
        ),
        options=(_OVERLAY_OPTION, _COMFYUI_OPTION),
        reveal_note=(
            "For less VRAM, use the headless Toolkit instead of this window: it has no viewport, and your agent opens "
            "projects in it."
        ),
        reveal_text="Show the headless Toolkit in File Explorer",
        reveal_path=launcher if launcher.is_file() else None,
    )


def _get_ace_mod_kit_details(info: ProjectInfo, _options: Mapping[str, bool]) -> AddOnDetails:
    skills = find_ace_mod_kit_skills(_resolve_app_path(""))
    description = (
        "Lets an AI agent add AI companions to a PC game with NVIDIA ACE.\n\n"
        "The ACE Mod Kit Beta is a separate project that is not part of RTX Remix. The agent changes the game files "
        "directly and does not use the Toolkit. "
    )
    if skills:
        description += f"It was found at:\n{skills.parents[1]}"
    else:
        description += (
            "It was not found next to the Toolkit. Download it, or clone rtx-remix with its submodules. Then replace "
            "the skills path in the prompt."
        )
    return AddOnDetails(
        state=AddOnState.INSTALLED if skills else AddOnState.AVAILABLE,
        summary="Add AI companions with NVIDIA ACE",
        description=description,
        link_text="Read more on GitHub" if skills else "Get the ACE Mod Kit Beta on GitHub",
        url=_get_setting("ace_mod_kit_url"),
        prompt=(
            f"I want to mod {info.game_name}.\n"
            f"The game files are located here: {info.game_path}\n"
            f"The skills necessary to do this are located here: {skills or '<ACE Mod Kit Beta skills path>'}"
        ),
    )


ADD_ONS = (
    AddOn("show_add_on_agentic_remix", "Agentic Remix", _get_agentic_remix_details),
    AddOn("show_add_on_ace_mod_kit", "ACE Mod Kit Beta", _get_ace_mod_kit_details),
)


def _build_badge(state: AddOnState) -> None:
    with ui.ZStack(width=0, height=ui.Pixel(18)):
        ui.Rectangle(name=state.style_name)
        with ui.HStack():
            ui.Spacer(width=ui.Pixel(6))
            ui.Label(state.value, name="QueueApplyModeBadge", width=0)
            ui.Spacer(width=ui.Pixel(6))


class AddOnsWindow:
    """Window that lists the add-ons of RTX Remix and gives a starter prompt for each."""

    def __init__(self):
        self._selected = ADD_ONS[0]
        self._details: dict[str, AddOnDetails] = {}
        self._options: dict[str, bool] = {}
        self._subscriptions = None
        self._window = ui.Window(
            "Add-Ons",
            width=1000,
            height=680,
            padding_x=0,
            padding_y=0,
            visible=False,
            dockPreference=ui.DockPreference.DISABLED,
            flags=ui.WINDOW_FLAGS_NO_COLLAPSE | ui.WINDOW_FLAGS_NO_DOCKING | ui.WINDOW_FLAGS_NO_SCROLLBAR,
        )
        self._window.set_visibility_changed_fn(self._on_visibility_changed)
        with self._window.frame:
            with ui.ZStack():
                ui.Rectangle(name="WizardBackground")
                self._content = ui.Frame(build_fn=self._build_content)

    def _build_content(self) -> None:
        if not self._details:
            return
        with ui.HStack(spacing=ui.Pixel(12)):
            ui.Spacer(width=0)
            with ui.VStack(width=ui.Pixel(240)):
                ui.Spacer(height=ui.Pixel(12))
                with ui.ZStack():
                    ui.Rectangle(name="WizardTreeBackground")
                    with ui.ScrollingFrame(
                        name="TreePanelBackground",
                        horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF,
                        vertical_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_AS_NEEDED,
                    ):
                        with ui.VStack(height=0):
                            for add_on in ADD_ONS:
                                self._build_row(add_on)
                ui.Spacer(height=ui.Pixel(12))
            with ui.VStack():
                ui.Spacer(height=ui.Pixel(12))
                with ui.ZStack():
                    ui.Rectangle(name="WizardTreeBackground")
                    self._build_detail()
                ui.Spacer(height=ui.Pixel(12))
            ui.Spacer(width=0)

    def _build_row(self, add_on: AddOn) -> None:
        with ui.ZStack(
            height=ui.Pixel(56),
            mouse_pressed_fn=lambda x, y, b, m: self._select(add_on) if b == 0 else None,
        ):
            ui.Rectangle(name="MenuBurgerBackground", selected=add_on is self._selected)
            with ui.HStack():
                ui.Spacer(width=ui.Pixel(12))
                with ui.VStack(spacing=ui.Pixel(4)):
                    ui.Spacer()
                    with ui.HStack(height=ui.Pixel(20)):
                        ui.Label(add_on.title)
                        _build_badge(self._details[add_on.title].state)
                    ui.Label(
                        self._details[add_on.title].summary,
                        name="PropertiesPaneSectionTreeItem60",
                        height=0,
                        elided_text=True,
                    )
                    ui.Spacer()
                ui.Spacer(width=ui.Pixel(12))

    def _build_detail(self) -> None:
        details = self._details[self._selected.title]
        with ui.HStack():
            ui.Spacer(width=ui.Pixel(16))
            with ui.VStack(spacing=ui.Pixel(8)):
                ui.Spacer(height=ui.Pixel(8))
                with ui.HStack(height=ui.Pixel(32)):
                    ui.Label(self._selected.title, name="TreePanelTitle", selected=True, width=0)
                    ui.Spacer()
                    with ui.VStack(width=0):
                        ui.Spacer()
                        _build_badge(details.state)
                        ui.Spacer()
                ui.Label(details.description, word_wrap=True, height=0)
                ui.Label(
                    details.link_text,
                    name="FilterSectionAction",
                    height=0,
                    tooltip=details.url,
                    mouse_released_fn=lambda x, y, b, m: webbrowser.open(details.url) if b == 0 else None,
                )
                if details.reveal_path:
                    ui.Spacer(height=ui.Pixel(4))
                    ui.Label(details.reveal_note, word_wrap=True, height=0)
                    ui.Label(
                        details.reveal_text,
                        name="FilterSectionAction",
                        height=0,
                        tooltip=str(details.reveal_path),
                        mouse_released_fn=lambda x, y, b, m: (
                            open_file_using_os_default(str(details.reveal_path)) if b == 0 else None
                        ),
                    )
                if details.options:
                    ui.Spacer(height=ui.Pixel(4))
                for option in details.options:
                    with ui.HStack(height=ui.Pixel(20), spacing=ui.Pixel(8)):
                        model = ui.SimpleBoolModel(self._options.get(option.key, False))
                        model.add_value_changed_fn(lambda m, key=option.key: self._on_option_changed(key, m.as_bool))
                        ui.CheckBox(model, width=ui.Pixel(16), identifier=f"add_on_option_{option.key}")
                        ui.Label(option.label, height=0)
                ui.Spacer(height=ui.Pixel(4))
                ui.Label("Prompt to paste into your agent", height=0)
                # Only the prompt scrolls, so the description and the checkboxes above it stay in view.
                with ui.ZStack():
                    ui.Rectangle(name="Background_GREY_26")
                    with ui.ScrollingFrame(
                        name="TreePanelBackground",
                        horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF,
                        vertical_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_AS_NEEDED,
                    ):
                        with ui.HStack(height=0):
                            ui.Spacer(width=ui.Pixel(8))
                            with ui.VStack(height=0):
                                ui.Spacer(height=ui.Pixel(8))
                                ui.Label(details.prompt, name="Monospace", word_wrap=True, height=0)
                                ui.Spacer(height=ui.Pixel(8))
                            ui.Spacer(width=ui.Pixel(8))
                ui.Button("Copy Prompt", height=ui.Pixel(24), clicked_fn=self._copy_prompt)
                ui.Spacer(height=ui.Pixel(8))
            ui.Spacer(width=ui.Pixel(16))

    def _select(self, add_on: AddOn) -> None:
        self._selected = add_on
        self._refresh()

    def _on_option_changed(self, key: str, value: bool) -> None:
        self._options[key] = value
        self._refresh()

    def _copy_prompt(self) -> None:
        # Copy the current values, for example an MCP server that started after the window opened.
        self._refresh()
        omni.kit.clipboard.copy(self._details[self._selected.title].prompt)

    def _refresh(self) -> None:
        info = _get_project_info()
        self._details = {add_on.title: add_on.get_details(info, self._options) for add_on in ADD_ONS}
        self._content.rebuild()

    def _on_visibility_changed(self, visible: bool) -> None:
        if not visible:
            self._subscriptions = None

    def show(self, add_on: AddOn) -> None:
        """
        Show the window with an add-on selected. While the window is visible, the prompts follow the open project.

        Args:
            add_on: The add-on to select.
        """
        self._selected = add_on
        if not self._subscriptions:
            context = omni.usd.get_context(Contexts.STAGE_CRAFT.value)
            self._subscriptions = [
                get_eventdispatcher().observe_event(
                    event_name=context.stage_event_name(event_type),
                    on_event=lambda _: self._refresh(),
                    observer_name="lightspeed.trex.menu.workfile:AddOnsWindow._refresh",
                )
                for event_type in (omni.usd.StageEventType.CLOSED, omni.usd.StageEventType.OPENED)
            ]
            # A capture import or switch in the open project does not open the stage again.
            self._subscriptions.append(
                _get_event_manager_instance().subscribe_global_custom_event(
                    GlobalEventNames.CAPTURE_LAYER_IMPORTED.value, self._refresh
                )
            )
        self._refresh()
        self._window.visible = True
        self._window.focus()

    def destroy(self) -> None:
        self._subscriptions = None
        self._details = {}
        self._content = None
        self._window.destroy()
        self._window = None
