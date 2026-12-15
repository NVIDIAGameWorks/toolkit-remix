# AI-Assisted Development

This project ships first-class support for AI coding agents. A shared instruction set in `.agents/` drives every
supported tool — Pi, Claude Code, Cursor, GitHub Copilot, Windsurf, Cline, Gemini CLI, Google Antigravity, and
OpenAI Codex — so all agents follow the same rules, patterns, and commands regardless of which editor you use.

---

## Best Practices

### Context Management

AI agent sessions degrade when the context window fills up — the model loses track of earlier details and responses
become less accurate. Most agents support some form of context compaction (Pi and Claude Code use `/compact`, Cursor uses `/summarize`).
The principle is the same regardless of tool: **compact early, compact often.**

This project's Claude Code config demonstrates this with two safety nets, but the reasoning applies to any agent:

1. **Auto-compact at 80%** — when context usage hits 80%, the agent automatically compresses the conversation history.
   This is a hard safety net.

2. **Manual compact at 50%** — the recommended practice: **compact when you're roughly halfway through the context
   window.** Compacting at 50% preserves more useful context in the summary than waiting for the auto-compact threshold,
   because the model has more room to write a thorough summary. Waiting until 80% means the summary must be more
   aggressive, losing detail.

**Why 50% matters:** After compaction, the agent replaces the full conversation with a compressed summary. The earlier
you compact, the higher-quality that summary is — you retain more architectural decisions, debugging context, and
in-progress reasoning.

**Practical workflow:**

- Watch for context usage indicators (Cursor's token counter, etc.)
- At roughly 50% usage, look for a natural pause point and compact
- If you're mid-task with no good break point, it's fine to continue — the auto-compact safety net will catch you
- After compacting, briefly re-state any critical context the agent should keep in mind

### One Task per Session

Avoid cramming multiple unrelated tasks into a single agent session. Each task accumulates context — file reads, edits,
tool output — and mixing concerns makes the conversation harder to summarize and easier to confuse. Start a fresh
session for each distinct task (bug fix, feature, refactor). If a task naturally branches, that's a good signal to
compact or start fresh.

### Let the Agent Use Commands

You don't need to memorize slash commands. Describe what you want naturally — "scaffold a new extension", "bump versions
for my changes", "run the tests for this extension" — and the agent will auto-dispatch the right command from
`.agents/commands/`. The slash command syntax (`/create-extension`, `/kit-test`, etc.) is a shortcut, not a requirement.

### Recommended Plugins and Skills

Use these plugins and skills to cut token use and keep agent work focused on code, tests, and review instead of filler
or raw log noise:

| Plugin/skill | Use |
|--------------|-----|
| Superpowers | Workflow skills for planning, debugging, TDD, review, and verification when the task warrants the extra structure. |
| Ponytail | Keeps scope small: prefer existing repo patterns, standard tools, and the smallest correct diff. Install the plugin; no repo wiring is required. Do not commit its `# ponytail:` comments. |
| Caveman | Forces terse agent responses while preserving exact code, commands, and technical terms. Install/configure it user-locally; this repo does not enable terse mode by default. |
| tokf | Filters verbose command output before it reaches the agent. Keep normal repo commands; the repo-local `.tokf` rewrites and filters make `build.bat`, `build_docs.bat`, `format_code.bat`, `lint_code.bat`, `repo.bat` subcommands, Kit tests, and Toolkit app BAT launches plug-and-play. |

`tokf raw last` can expose full unfiltered command output; scrub it before sharing when commands may include tokens or
service arguments.

### Inject Dynamic Context (Claude Code only)

Use `` !`command` `` in your Claude Code prompt to inject the output of a shell command directly into the message. This
gives the agent real-time context without a separate tool call. For example:

- `` /commit !`git diff` `` — runs the commit command with the current diff already in context
- `` Fix the errors in !`git diff --name-only` `` — tells the agent which files changed
- `` Explain !`git log --oneline -5` `` — feeds recent commit history into the prompt

This syntax is not available in Cursor or other agents at the moment.

---

## Supported Agents

| Agent                  | Entry point                       | Import mechanism                                       |
|------------------------|-----------------------------------|--------------------------------------------------------|
| **Pi**                 | `AGENTS.md`, `.pi/`               | Reads canonical refs recursively; thin project adapters |
| **OMP** (oh-my-pi)     | `AGENTS.md`, `.omp/`              | Same wrappers as Pi; OMP discovers `.omp/`, never `.pi/` |
| **Claude Code**        | `CLAUDE.md`                       | `@.agents/instructions.md`                             |
| **Cursor**             | `.cursor/rules/*.mdc`             | Thin wrappers with `@.agents/...` imports              |
| **GitHub Copilot**     | `.github/copilot-instructions.md` | Critical rules inline + pointers to `.agents/`         |
| **Windsurf**           | `.windsurf/rules/project.md`      | Critical rules inline (6K char/file limit, no imports) |
| **Cline**              | `.clinerules`                     | `!include .agents/instructions.md`                     |
| **Gemini CLI**         | `GEMINI.md`                       | Thin pointer to `.agents/instructions.md`              |
| **Google Antigravity** | `GEMINI.md`                       | Shares entry point with Gemini CLI                     |
| **OpenAI Codex**       | `AGENTS.md`                       | Lists commands, points to `.agents/`                   |
| **Aider**              | *(no repo file)*                  | User runs `aider --read .agents/instructions.md`       |

Every agent gets the same project context, code-style rules, engineering standards, and commands. Differences are
limited to permission/trust boundaries (which live in each agent's own config) and import syntax.

---

## Primary Agent Surfaces

The Toolkit team primarily uses **Pi**, **OMP**, **Codex**, **Claude Code**, and **Cursor**. The exact maintenance protocol
lives in `.agents/rules/agent-config.md`; this page is the human overview.

| Surface                         | Purpose                                                                                  |
|---------------------------------|------------------------------------------------------------------------------------------|
| `.agents/instructions.md`       | Shared project instruction index                                                         |
| `.agents/context/`              | Shared project context and resource pointers                                             |
| `.agents/rules/`                | Canonical agent behavior rules                                                           |
| `.agents/commands/`             | Canonical multi-step procedures                                                          |
| `.agents/skills/`               | Shared Agent Skills wrappers that point to canonical commands or rules                   |
| `.agents/subagents/`            | Canonical specialist role instructions                                                   |
| `.agents/hooks/`                | Shared hook targets                                                                      |
| `.agents/scripts/`              | Portable helper launchers used by hooks or commands                                      |
| `AGENTS.md`                     | Pi, Codex, Antigravity, and other compatible agents                                       |
| `CLAUDE.md`                     | Claude Code entry point                                                                  |
| `.cursor/rules/`                | Cursor project rule wrappers                                                             |
| `.codex/`                       | Codex project config, hook config, and subagent wrappers                                  |
| `.pi/`                          | Pi specialist wrappers                                                                   |
| `.omp/`                         | OMP mirror of the Pi specialist wrappers                                                  |
| `.claude/`                      | Claude Code project settings, skills, and subagent wrappers                              |
| `.cursor/hooks.json`            | Cursor hook config that invokes the shared `.agents/` hook targets                       |
| `.mcp.json` and mirrored config | Shared MCP server configuration                                                          |

Agent-specific files should stay thin. Put human-readable setup and rationale in `docs_dev/`; put agent behavior in
`.agents/`; put only the wrapper syntax required by each tool under `.pi/`, `.omp/`, `.codex/`, `.claude/`, or `.cursor/`.

### Commands and Skills

Full procedures live in `.agents/commands/`. These files are the source of truth for repeatable tasks such as creating
extensions, running Kit tests, committing, preparing MRs, adding pip dependencies, removing extensions, and bumping
extension changelogs.

Shared skill wrappers in `.agents/skills/` expose those procedures to tools that support Agent Skills. Pi and OMP
discover these shared skills directly. Claude Code has matching `.claude/skills/` wrappers because Claude discovers project
skills there. The wrappers should stay as aliases to the canonical `.agents/` files; do not copy the procedure text
into tool-specific folders.

Describe the operation naturally ("create an extension", "prepare an MR", "run this extension's tests") or use the
slash/skill command if your tool exposes one. If behavior needs to change, edit the `.agents/commands/` procedure or
the relevant `.agents/rules/` file first, then update wrappers only when discovery changes.

Internal-only procedures live under `.agents/commands/internal/` and are indexed from that directory's README. They are
not listed in the public command tables. Their `internal-<name>` skill wrappers make them discoverable, and the GitHub
mirror removes the wrappers with the procedures.

### Codex Reviews on Windows

On Windows, Codex review workers use the built-in `:read-only` permission profile: shell commands can read the file
system, but cannot write, and have no network access. Codex has no separate file-read tool, so the shell stays enabled
for reads. The workers keep the shell, the built-in web search tool, and the read-only image viewer. Apps, hooks,
plugins, memories, subagents, goals, image generation, the sleep tool, tool suggestions, skill search, and skill
dependency installation are disabled. With Codex 0.169, a custom profile that limits reads to the review workspace
does not work on Windows: the elevated sandbox requires `:root` read access and fails every canary with
`elevated Windows sandbox requires effective :root read access`. On other platforms, workers keep the custom
`remix_reviewer` profile, which reads only the review workspace and the declared read paths.

The elevated sandbox runs commands as separate local accounts. It grants them read access only on the Codex working
folder. On Windows, Python 3.12.4 and later give each `tempfile.mkdtemp` folder an owner-only ACL. Codex workers on
Windows therefore start in the temporary run root, not in its `project/` folder, so that the Codex grant also covers
the review checkout beside `project/`. The run root is not a Git repository, so workers pass `--skip-git-repo-check`,
and the review tool stages the worker `AGENTS.md` in the run root as well. The review tool changes no ACL. Claude
keeps `project/` as its working folder, so it never loads instructions from the reviewed checkout.

### Kit SDK Sources for Reviews

Review workers read Kit SDK sources from `extscache`, `kit/exts`, and `kit/extscore` in
`_build/windows-x86_64/release` or `_build/linux-x86_64/release` of the checkout that starts the review. These sources
let workers check Kit and USD API contracts, such as thread safety. If a folder is missing or empty, the review prints
a warning at startup, and workers can report those checks as gaps. Before you start a review, run `build.bat -r` on
Windows or `./build.sh -r` on Linux in the checkout.

### Review Scheduling

These scheduling rules apply to every caller of the review CLI, including direct local use. `--deadline-seconds`
remains optional: omitting it imposes no whole-run or synthesis-reservation cutoff, while the normal per-worker
timeouts still apply. With an explicit deadline, all callers use the budget rules below. Provider defaults and
`--jobs` remain the source of concurrency; no Coworker environment variables, 100-minute cap, or 16-worker cap are
required or imposed by this scheduler.

The scripted Remix review reserves synthesis time from the candidate evidence already produced. It starts with a
900-second reserve and caps growth at 25% of the caller's budget, or 900 seconds for a shorter budget. Planning
rejects budgets that cannot fit the measured minimum upstream stages plus that floor. File count does not reserve
speculative compaction waves. New evidence cannot shorten the window of workers already in flight.

Worker timeouts are maximum runtimes. A queued packet can start with less time left than its normal timeout; its
timeout is clipped to the remaining stage budget. Compaction shares the remaining synthesis time with the final
pass. All stages remain bounded by the absolute whole-run deadline, including time spent preparing workers.

J01 interaction units group static import links between changed production Python files in the reviewed snapshot.
The host records a gap if it cannot parse a file. Each unit has at most eight files. Each packet has at most three
units. A timeout can split a packet by unit, not by file. The result counts the planned units and links in
`coverage.interaction_units`. Static imports do not show interactions through events, USD stage data, settings, or
caches. Thus each review also has one `J01@shared` unit that holds all changed files and has no links.

A queue with pending packets, no active workers, and no admission or completion progress fails immediately with
`SCHEDULER_STALLED`. A stage cutoff reports time still available in the whole run; it is distinct from whole-run
deadline expiry. Packets with no time left do not split. Missing required review or verification receipts prevent
publication of an assessment. A review receipt is invalid if it omits an assigned rule or J01 unit result.
The immutable checkout checks remain mandatory.

### Specialist Roles

Specialist role instructions live in `.agents/subagents/`. Use them when a task matches the domain: documentation,
unit tests, E2E tests, USD, omni.ui, or review. Pi, Claude Code, and Codex have tool-specific subagent wrappers that
point back to the same canonical role files. Cursor does not get duplicate role files unless a verified Cursor
requirement is documented in `.agents/rules/agent-config.md`.

### Shared Hooks

Hooks run through one shared entrypoint: `.agents/scripts/run_packman_python.cmd`. The file is a polyglot shim: POSIX
shells run its first line and exec `tools/packman/python.sh`; Windows `cmd.exe` treats that line as a label and runs
`tools\packman\python.bat`. Codex, Claude Code, and Cursor all call the same shim; their config differs only in path
syntax and arg-list syntax. Keep hook args as argv tokens; do not wrap hooks in Git aliases or call system Python.

The shared hook targets are:

| Hook target                               | Purpose                                                                                |
|-------------------------------------------|----------------------------------------------------------------------------------------|
| `.agents/hooks/run_stop_checks.py`        | Stop-hook runner; runs configured checks and formats failures per agent                 |
| `.agents/hooks/check_completion_gates.py` | Checks changed source Python files against formatting/lint completion expectations      |
| `.agents/hooks/check_memory_promotion.py` | Detects configured local memory changes that may need promotion to repo docs or rules   |

Stop hooks run the checks on every invocation and allow at most one automatic continuation to repair a failure or
request feedback. That continuation asks for one focused repair; if a check cannot be satisfied or conflicts with
the user's direction, the agent's final response should name the failed checks, explain why automatic continuation
stopped, and ask one concrete question for guidance. Ending with a blocker does not mean the checks passed or waive
version, changelog, or release requirements.

The runner uses each agent's Stop input to bound continuation: Codex and Claude Code require an explicit
`stop_hook_active: false`; Cursor requires integer `loop_count: 0` and `status: "completed"`. A first failure returns
Codex's `decision: "block"`, Claude Code's exit code `2`, or Cursor's `followup_message`. These request another agent
turn. When continuation is withheld, the failure report distinguishes a prior Stop continuation, missing or invalid
Stop metadata, and Cursor's `aborted` or `error` status. Codex and Claude Code receive `continue: false` with
`stopReason` and `systemMessage`; Cursor receives `{}` on stdout and diagnostics on stderr. No further automatic
continuation is requested. Cursor also sets `loop_limit: 1` in its hook configuration. See the
[Codex Stop contract](https://learn.chatgpt.com/docs/hooks#stop),
[Claude Code Stop contract](https://code.claude.com/docs/en/hooks#stop), and
[Cursor Stop contract](https://cursor.com/docs/hooks#stop).

Cursor documents `loop_count` as the number of automatic Stop follow-ups in the conversation. The native client
controls this counter and may stop invoking the hook once `loop_limit` is reached, so a final hook report is not
guaranteed. Its Stop output contract documents only `followup_message`, whose nonempty value requests another agent
turn; stderr diagnostics are not guaranteed to appear in chat. The allowed continuation therefore asks the agent to
include unresolved failures and the guidance question in its final response.

Tool-specific hook configuration stays in `.claude/settings.json`, `.codex/hooks.json`, and `.cursor/hooks.json`.
Those files should invoke shared `.agents/scripts/` launchers and `.agents/hooks/` targets instead of cloning logic.
Claude-specific permission prompts remain in `.claude/settings.json`; trust and approval policy is agent-specific
and does not belong in `.agents/`.

Pi and OMP settings, packages, and built-in hooks stay user-local. The project ships no Pi/OMP settings or hook adapter.

For workspace setup, recommended extensions, tasks, and debug config, see [VSCode / Cursor Setup](ide-vscode.md).

---

## Adding a New Agent

To add support for a new AI coding tool:

1. Create an entry-point file in the repo root or tool-specific directory
2. Import or reference `.agents/instructions.md` using the tool's native syntax
3. Add command wrappers if the tool supports slash commands
4. Add MCP server config if the tool supports MCP
5. Update `.agents/rules/agent-config.md` with the new entry
6. Update this page

See `.agents/rules/agent-config.md` for the full maintenance protocol.

---

## How It Works

### Shared Instruction Set (`.agents/`)

`.agents/` is the **single source of truth** for all agent instructions. Content is never duplicated across agent
configs — wrappers import from here.

| Directory           | Purpose                                                              |
|---------------------|----------------------------------------------------------------------|
| `.agents/context/`  | Project knowledge — always loaded. Describes what, how, and where.   |
| `.agents/rules/`    | Behavioral directives — always loaded or contextual. Constrains how. |
| `.agents/commands/` | Multi-step procedures — invoked by slash command or auto-dispatched. |
| `.agents/skills/`   | Agent Skills wrappers that expose shared commands and on-demand rules. |
| `.agents/subagents/` | Specialist role instructions shared through tool-specific wrappers.   |
| `.agents/hooks/`    | Hook targets used by Codex, Claude Code, and Cursor.                  |
| `.agents/scripts/`  | Portable helper launchers, including Packman Python runners.          |

`instructions.md` is the master index that imports everything. See `.agents/rules/agent-config.md` for the full
maintenance protocol (how to add rules, commands, and new agent wrappers).

### MCP Servers

Agents have access to Model Context Protocol servers that provide live API documentation and code search.

The MCP endpoints currently configured in this repo are NVIDIA-internal services. They may require NVIDIA network/VPN
access; external/public checkout users should expect those servers to be unavailable and use `docs_dev/`, official docs,
and repo patterns instead.

**`.mcp.json`** (project root) is the canonical MCP config. It follows the emerging cross-IDE standard and is read
directly by Claude Code (via `enableAllProjectMcpServers`). For tools that require their own config file, changes are
synced to:

| File                 | Tool           |
|----------------------|----------------|
| `.codex/config.toml` | Codex          |
| `.cursor/mcp.json`   | Cursor         |
| `.vscode/mcp.json`   | GitHub Copilot |
| `.windsurf/mcp.json` | Windsurf       |

When adding or removing an MCP server, edit `.mcp.json` first, then sync to the tool-specific files. Stock Pi does not
consume `.mcp.json`; use the documented repository fallbacks until an audited Pi MCP adapter is configured.
