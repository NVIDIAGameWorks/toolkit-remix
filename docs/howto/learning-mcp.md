# Using AI Agents with MCP

The RTX Remix Model Context Protocol (MCP) Server enables AI agents and Large Language Models (LLMs) to interact with
the Toolkit. This allows for workflow automation, AI-powered feature integration, and Toolkit control through natural
language commands.

***

```{seealso}
To jump straight into setting up a Remix AI Agent Assistant see the [Connecting AI Agents with MCP](#connecting-ai-agents-to-mcp) section.
```

## Background Information

### What is MCP?

Model Context Protocol (MCP) is an open standard that provides a unified way for AI applications to interact with
external tools and data sources. In the context of RTX Remix, MCP acts as a bridge between AI agents and the Toolkit's
functionality, exposing the REST API endpoints in a format that LLMs can understand and use through tool calling.

#### Key Benefits

- **Natural Language Control**: Interact with the Toolkit using conversational commands
- **Automation**: Create AI-powered workflows to automate repetitive tasks
- **Integration**: Connect the Toolkit with AI platforms and custom agents
- **Standardization**: Use a widely-adopted protocol supported by multiple AI frameworks

***

## Finding the MCP Server Information

When the RTX Remix Toolkit starts, the MCP server automatically begins running with the following default configuration:

- **Protocol**: Streamable HTTP
- **Host**: `127.0.0.1` or `localhost`
- **Preferred port**: `18014`
- **Endpoint**: `http://127.0.0.1:18014/mcp/`

On Windows, read `mcp_endpoint` from `%LOCALAPPDATA%\NVIDIA\RTX Remix\mcp.json` for the
running server's address, including fallback ports. Check that its `pid` is still running and
confirm readiness before connecting; a crash can leave a stale file. See the
[discovery manifest details](../../source/extensions/lightspeed.trex.mcp.core/docs/README.md#discovery-manifest).

If the port is occupied, the Toolkit tries the remaining ports through `18019` in order. If all
six ports are unavailable, MCP startup logs an error and stops. Find `MCP_PORT_FALLBACK` in
the Toolkit log and use its `endpoint=` URL in your client configuration. Wait for
`SERVICE_READY service=mcp` with the matching host and port before connecting. Client settings
do not update automatically when the port changes.

Clients that cannot yet connect over Streamable HTTP can fall back to the protocol's legacy SSE transport by
setting `/exts/lightspeed.trex.mcp.core/transport` to `sse`, which serves `http://127.0.0.1:18014/sse` instead.

***

## Connecting AI Agents to MCP

There are many frameworks that will allow AI Agents to connect to the RTX Remix MCP Server. This guide will go through the steps of connecting an AI Agent to the MCP Server with Langflow, but we also include some general steps for any MCP-Compatible client.

### Using Langflow

[Langflow](https://www.langflow.org/) is a visual framework for building AI agents that supports MCP:

```{important}
An OpenAI API key is required to use the NVIDIA RTX Remix Langflow template as-is, however, the template can be modified
to use different LLM providers. See the [Agent component documentation](https://docs.langflow.org/components-agents) for
more information on the Agent component.
```

1) Install Langflow by following the [installation guide](https://docs.langflow.org/get-started-installation)

```{tip}
- Minimum version of the Langflow Desktop application required is `1.5.13`.
- Minimum version of the Langflow PIP package required is `1.5.0.post2`.
```

2) Launch the RTX Remix Toolkit

3) Launch Langflow and create a new flow in Langflow

   ![Create a new flow](../data/images/langflow_01.png)

4) Select the `NVIDIA RTX Remix` Template in the "Agents" section

   ![Select the RTX Remix Template](../data/images/langflow_02.png)

5) Update the required API Keys. Using Langflow's Environment Variables can simplify this process:

   ![Update the API Keys](../data/images/langflow_03.png)

6) Test the flow by entering the "Playground"

   ![Test the flow](../data/images/langflow_04.png)

7) Interact with the flow by entering a message in the "Input" field and clicking the "Send" button.

   ![Interact with the flow](../data/images/langflow_05.png)

```{tip}
For troubleshooting flow issues, refer to the README node in the Langflow project for detailed information on template
usage and common issue resolution.
```

### Using MCP-Compatible Clients

Any MCP-compatible client can connect to the Toolkit. To connect:

1) Configure the client for Streamable HTTP at `http://127.0.0.1:18014/mcp/`, or the fallback endpoint from the Toolkit log
2) Ensure the RTX Remix Toolkit is running
3) The client will automatically discover available tools through the MCP protocol

For example, to register the server with Claude Code for the current folder:

```bash
claude mcp add --transport http remix http://127.0.0.1:18014/mcp/
```

`claude mcp list` then shows `remix` as connected while the Toolkit is running.

By default, the server runs in **code mode**. The agent uses `search` and `get_schema` to find actions and `execute`
to run a short Python script that calls them. The script runs in a sandbox that can only reach the Toolkit through
those actions. One script can do several actions at once, and a single Undo reverts them all. A script that fails
saves none of its changes and has them reverted unless its error says otherwise. The agent opens or closes a project
in a script of its own because these actions clear the undo history. To turn code mode off and list every action as
its own tool, set `/exts/lightspeed.trex.mcp.core/sandboxed_code_mode` to `false`.

Call `remix_undo_stage`, `remix_redo_stage`, `remix_apply_job`, and `remix_get_job` directly, not from an `execute`
script. A direct `remix_get_job` call can wait for a job update without holding the script's undo group open.

The agent takes back and puts back changes with the `remix_undo_stage` and `remix_redo_stage` tools, which work on the
same undo history as the Toolkit's Undo and Redo, so the newest step can be one you took. While the agent's script
runs, the Toolkit's Undo and Redo show a notification instead of acting, and work again once it finishes.

In the headless Toolkit, every change the agent makes is saved to the project as soon as it succeeds, so the game shows
it. In the windowed Toolkit, the agent saves with `remix_save_layer`, or you save as usual, and it opens or closes a
project that has unsaved changes only once you save it with **File > Save**, or when you choose to discard the
changes. Saving layers one by one is not enough, as with the Toolkit's own **Save Project?** prompt, which also counts
changes the Toolkit makes when a project opens.

The agent can move, turn and resize objects, with the same rules as the viewport. It moves a prim inside an instance
or one of the game's lights, not an instance root or a captured mesh. To move, turn or resize a whole captured object,
the agent first imports the captured model's file, replaces the model with that copy and tells you. The copy keeps the
captured material, so edits to that game material, and categories or tags on the captured mesh, no longer apply to it;
undoing the change and then one more Undo restores the captured model. Turning or resizing the copy pivots on the
model's origin, which can be far from the object; an animated capture loses its animation; a capture under the game's
visual-correction transform can shift; and lights under the model stay where they were. A move changes the model, so
every instance of that model changes too. A new light starts at the origin of its parent, and the agent can then move
it like any prim.
The edit target must be the mod layer or one of its sublayers.

In the windowed Toolkit, a project the agent opens is shown in the viewport: when the current tab has none, such as the
**Home** page, the Toolkit switches to the **Modding** tab, as for a project you open yourself. The agent can also show
you an object: asked to focus on it, it frames it in the viewport as **Focus in Viewport** does, switching to the
**Modding** tab first in the same way. On the **Modding** tab, with the **Logic Graph** tab in front of the viewport,
the object is framed behind it: click the **Viewport** tab to see it. Framing moves only the viewport camera and, like
pressing **F**, is a step that Undo takes back. The headless Toolkit has no viewport, so the agent says it cannot frame
there.

### Setting Up Agentic Remix from the Toolkit

The Toolkit writes a setup prompt for your agent, such as Claude Code or Codex:

1) Open your project, then select **Add-Ons > Agentic Remix** in the Toolkit menu bar.
2) Tick the extras you want:
    - **In-game overlay (ARC)**: talk to the agent and see its replies over the running game. If
      [its repository](https://github.com/NVIDIAGameWorks/rtx-remix-agent-hud) is available, the agent installs it as
      the repository describes.
    - **ComfyUI for AI texture tools**: the agent installs and starts ComfyUI with the RTX Remix node pack. If you
      already use ComfyUI, leave this box clear and see [Installing ComfyUI](learning-aitools.md#installing-comfyui).
3) Click **Copy Prompt** and paste the prompt into your agent.

The agent adds the Toolkit's MCP server to its settings, installs the modding skills, and turns on the view tools by
setting `rtx.visibleSetDump.enable = True` in the game's `rtx.conf`. A running game picks up the change when it
restarts. If the game's RTX Remix runtime is older than 1.7, the oldest one with the view tools, the agent asks you to
[update it](../installation/install-runtime.md). The prompt shows `<MCP server URL>` until the MCP server is ready. The
agent's app lists the Toolkit's tools in new chats.

### Running the Toolkit without a Window

`lightspeed.app.trex.stagecraft.headless.bat`, in the
[Toolkit installation directory](../remix-faq.md#how-can-i-locate-the-rtx-remix-toolkit-installation-folder), starts
the Toolkit without a window or viewport. It uses less GPU memory, which leaves more for the game. It serves the same
MCP server and lists the same recent projects as the windowed Toolkit, so ask your agent to open your project there.
Close the windowed Toolkit first, so the headless one gets the same MCP endpoint, which your agent already uses.

***

## Modding skill

The `rtx-remix-modding` skill teaches agents how to use the Toolkit's MCP tools. It requires Toolkit `1.6.0` or newer,
including [prebuilt development packages](../installation/install-toolkit.md#download-a-prebuilt-development-package).
To install the published version from the [NVIDIA skills repository](https://github.com/nvidia/skills), run this with
[Node.js](https://nodejs.org/en/download) 22.20 or newer, in the folder you start your agent from:

```bash
npx skills add https://github.com/nvidia/skills --skill rtx-remix-modding
```

When prompted, make sure your agent is selected.

The Toolkit also bundles the skill and its reference files. Start your coding agent from the Toolkit installation
directory, or open that directory as its workspace, to use its bundled skill discovery files. The skill's instructions
are in `skills/rtx-remix-modding/SKILL.md`.

[Connect the agent to MCP](#connecting-ai-agents-to-mcp) separately; loading the skill does not
establish a connection to the Toolkit.

The Toolkit also bundles the `rtx-remix-modding-runtime` skill, in `skills/rtx-remix-modding-runtime/SKILL.md`. It
handles requests about what the player is looking at in the running game: it finds the object under the crosshair, or
one named by where it is on screen, as prims of the open project, so the Toolkit can select, tag or edit it. The game
must run with `rtx.visibleSetDump.enable = True` in its `rtx.conf`, which the setup prompt has your agent set
([Setting Up Agentic Remix from the Toolkit](#setting-up-agentic-remix-from-the-toolkit)), and the open project's
capture must cover the area the player is in.

***

## How MCP Works with RTX Remix

The RTX Remix MCP server operates as follows:

1. **Automatic Startup**: The MCP server starts automatically when launching the RTX Remix Toolkit
2. **REST API Translation**: It translates the Toolkit's REST API endpoints into MCP-compatible tools
3. **Streamable HTTP**: Carries MCP requests and responses between clients and the Toolkit
4. **Tool Definitions**: Provides structured descriptions of available actions that LLMs can understand

```{seealso}
See the [REST API Documentation](./learning-restapi.md) for more information on the RTX Remix Toolkit's REST API.
```

### Technical Architecture

![MCP Architecture Diagram](../data/images/remix-mcp-architecture-diagram.png)

The diagram labels the legacy SSE transport; the default transport is Streamable HTTP.

***

## Troubleshooting

### Testing the MCP Server

The [MCP Inspector](https://github.com/modelcontextprotocol/inspector) is the recommended tool for testing:

1) Make sure `Node.js` 22.19 or newer is installed. If not, follow the instructions
   [here](https://nodejs.org/en/download). Older versions fail to start the Inspector with an error about
   `styleText` missing from `node:util`.
2) Start the RTX Remix Toolkit (ensures MCP server is running)
3) Launch MCP Inspector:
   ```bash
   npx @modelcontextprotocol/inspector
   ```
   It prints a `http://127.0.0.1:6274` URL with an auth token already filled in. Open that URL.
4) Add the RTX Remix MCP server:
    - Choose "Add Servers", then "Add manually"
    - Server ID: any name, for example `rtx-remix`
    - Transport: `streamable-http`
    - URL: `http://127.0.0.1:18014/mcp/` (use the logged endpoint if the preferred port is occupied)
    - Click "Add"
5) Turn on the new server's Connect toggle. Once connected, the card reports the negotiated protocol
   revision.
6) Use the Tools tab to explore and invoke Toolkit operations, and the Messages pane to inspect the
   request and response traffic. In code mode, run Toolkit actions from the `execute` tool, for example
   `return await call_tool("remix_get_layer_types", {})`.

***
<sub> Need to leave feedback about the RTX Remix Documentation?  [Click here](https://github.com/NVIDIAGameWorks/rtx-remix/issues/new?assignees=nvdamien&labels=documentation%2Cfeedback%2Ctriage&projects=&template=documentation_feedback.yml&title=%5BDocumentation+feedback%5D%3A+) </sub>
