# lightspeed.trex.menu.workfile

Registers the main menu bar items of the RTX Remix Toolkit (File, Edit, Add-Ons, and Help) and their actions.

## Responsibilities

- Register the `File`, `Edit`, `Add-Ons`, and `Help` menu items and the actions they call.
- Send the save, save as, close project, undo, and redo requests to the subscribers of `SetupUI`.
- Show the Preferences, Optional Features, and About windows, and open the logs folder.
- Show the Add-Ons window, which describes each add-on and copies a starter prompt for an AI agent.

## Non-Responsibilities

- Save, close, undo, or redo a project. `lightspeed.trex.control.stagecraft` subscribes to the events and does the work.
- Register the global undo and redo hotkeys. `lightspeed.trex.control.stagecraft` owns them.
- Run an add-on. Agentic Remix uses the Toolkit MCP server and the `rtx-remix-modding` skills. The ACE Mod Kit Beta is a
  separate project.

## Architecture

- `TrexStageCraftLayoutExtension` (`extension.py`) creates one `SetupUI` at startup and destroys it at shutdown.
- `SetupUI` (`setup_ui.py`) registers the actions and the menu items when the app is ready.
- `AddOnsWindow` (`addons_window.py`) is a floating window. It has a list of add-ons on the left and a detail panel on the right.
  Each list row shows the add-on name and its status badge on one line, and a short summary on the second line. The
  prompt uses the `Monospace` label style of `lightspeed.trex.app.style`.
- `ADD_ONS` (`addons_window.py`) is the one list of add-ons. Each `AddOn` gives the action ID, the menu entry name, and the
  function that makes its detail panel. A new add-on in this list gets a menu entry and a row in the window.

### Add-On status

| Status | Meaning |
|:--|:--|
| Built-in | The add-on is part of the Toolkit. |
| Installed | The add-on is on disk next to the Toolkit. |
| Available | The add-on is not found. The prompt keeps a placeholder for its skills path. |

`find_ace_mod_kit_skills` finds the nearest parent folder named `toolkit-remix` (the Toolkit submodule of the
`rtx-remix` repository). The ACE Mod Kit Beta is Installed only when the sibling `ace-mod-kit/.agents/skills` folder
holds at least one `*/SKILL.md` file.

### Prompts

The window fills the prompts from the open project and the app settings:

- Game name: the capture layer data, else the replacement layer data. Only a nonblank, single-line name is used.
- Game path: the parent of the folder that the project `deps` link resolves to, when that folder is named `rtx-remix`.
- MCP server URL: the `/exts/lightspeed.trex.mcp.core/endpoint` setting. `lightspeed.trex.mcp.core` sets it only while
  the MCP server of this process listens on that endpoint, also after a port fallback.
- Toolkit folder and skills: `${app}/..` and `${app}/../skills`.
- Game runtime: the version the game's runtime logged in `rtx-remix/logs/remix-dxvk.log`.

The Agentic Remix prompt is the setup prompt built by `agentic_prompt.build_agentic_remix_prompt`. Its steps connect the
agent to the Toolkit, have it turn on the view tools in the game's `rtx.conf` and tell the user to update a game runtime
older than 1.7, the oldest one with the view tools, and, when their checkboxes are ticked, install the in-game overlay
(ARC) and ComfyUI.

A value that is not available stays a placeholder, for example `<game path>` or `<MCP server URL>`. While the window
is visible, it refreshes the prompts when a project opens or closes, and when a capture is imported. It also refreshes
them when you select an add-on or click `Copy Prompt`, so the copied prompt always uses the current values.

Every link comes from a setting under `/exts/lightspeed.trex.menu.workfile`:

- `agentic_remix_guide_url` and `ace_mod_kit_url`: the add-ons' pages.
- `agentic_remix_arc_urls`: the pages of the in-game overlay (ARC) repository. The Agentic Remix prompt installs the
  overlay from the first one that opens.
- `agentic_remix_runtime_install_url`, `agentic_remix_comfy_mcp_url`, `agentic_remix_comfy_install_url` and
  `agentic_remix_comfy_manager_url`: the pages the prompt sends the agent to for the runtime update, Comfy MCP, ComfyUI
  on Windows on ARM and ComfyUI Manager.
