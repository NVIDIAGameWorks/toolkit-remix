## Editing the Agent Skill's Rules

Applies to the `## Rules` section of `skills/rtx-remix-modding/SKILL.md`, the standing instructions
sent to a model on every request. The file is hand-written. Shortening it is legitimate work —
length is a per-request cost. These five things cost real debugging to learn and are not visible
from reading the prompt, so check a cut against them first.

**A prohibition gets walked past; a fact does not.** Three prohibition-shaped wordings were
tried against the same failure and all three failed — each asks the model to catch itself
mid-flow. The one that held stated *why* the action is pointless (a tool and a raw traversal
read one stage, so the second look returns the first answer).

**"Be brief" will swallow a required disclosure.** A rule to state a caveat and a rule to keep
the reply short compete, and short wins. Any required disclosure has to say that it *is* the
sentence, or it silently stops being said.

**A generic "decline when no tool exists" never fires.** The agent can always reach raw USD and
*do* something, so absence of a tool reads as a puzzle rather than a limit. The impossible
operations are listed as facts for that reason.

**Ordering is load-bearing.** A prohibition stated after its exception reads as permission. The
repeat-query rule needs its exception (read back after a write) to come second.

**Undo replaces the question.** A stage edit is one Undo step, and so is a code-mode block, so the
skill asks only where Undo cannot help: the agent cannot tell what the user means, doing it would
change something the user ruled out, or it would discard what Undo cannot restore. A confirmation
gate for every group, copied into each recipe, made the agent ask before "make all the lights green"
and spend the user's turn on a change one Undo takes back. Recipes write a group in one call or block
and carry no confirmation step of their own. When the agent does ask, the question ends the turn: a
non-interactive harness can answer a question tool's question for it. A ComfyUI run is the one other
question: it generates new content the user may not know their request needs, so the agent asks
unless the user named ComfyUI, and lists the workflows first so it never offers one that cannot run.
