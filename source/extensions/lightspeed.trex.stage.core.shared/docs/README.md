# lightspeed.trex.stage.core.shared

The undo history, unsaved changes, saving and units of the project open in a USD context, shared by the Remix window
and the Toolkit's REST routes.

## Responsibilities

- Run Undo, Redo, Save and Save As the way the Remix window does, and refuse Undo and Redo while a multi-step edit,
  such as a code-mode block, holds the undo history.
- Undo or redo several steps, report whether the project has unsaved changes, and save every changed layer.
- Wait for work a cancelled caller started, such as a save, until it is done.
- Report the stage's units as the game draws the project.

## Non-Responsibilities

- REST routes and when edits save on their own: `lightspeed.trex.service.core`.
- Code-mode blocks: `lightspeed.trex.mcp.core`.
- Operations on single layers, such as saving or muting one: `lightspeed.layer_manager.core`.

## Architecture

**`Setup`** (`setup.py`) works on one USD context.
- `undo(steps=1)` and `redo(steps=1)` take back or put back steps, stopping early when the history runs out. While
  `holding_undo_history()` holds the history, they raise `UndoHistoryHeldError` and change nothing: Kit has one undo
  group for the whole app, so an Undo then would split the held step. The Remix window and the REST undo routes both
  go through them.
- `is_undo_history_held()` reports a hold. `subscribe_undo_history_held(callback)` notifies when the first hold starts,
  and `subscribe_undo_history_released(callback)` after the last hold ends. A failing subscriber is logged. Retain the
  returned subscription. Queue handlers use these methods to refresh Apply availability and to delay automatic Apply
  until an edit ends.
- `has_dirty_layers()` reports unsaved changes in the project's layers, muted ones included; the context's pending-edit
  flag and the session layer do not count.
- `has_unsaved_changes()` reports what a project switch would lose: layers with unsaved edits or Kit's pending-edit
  flag, which also stands for changes Kit writes only when it saves, such as render settings. The REST project routes
  check it before opening or closing a project; auto-save, which writes layers, checks `has_dirty_layers()`.
- `wait_for_mute_records()` returns once Kit has written each layer's mute into the root layer, which it does an update
  after the mute: a save made before then leaves the project unsaved. It returns at once when no mute is left to
  record or muteness is not kept in the root layer, and raises `RuntimeError` when Kit has not written the records
  within 5 seconds. The REST routes' auto-save waits on it.
- `get_stage_units()` returns the meters in one stage unit and the up axis. A capture stores the runtime's scene scale,
  game units per centimeter, as its `metersPerUnit`, and a project copies it. While the stage carries that value, one
  unit is `0.01 / value` meters. Any other value is read as authored. It raises `ValueError` when no project is open.

**`outlast_cancellation`** (`cancellation.py`) waits for a task until it is done, however often the wait is cancelled,
and logs the task's failure, which a cancelled caller cannot report. `Setup.save_async` uses it so a cancelled save
finishes before its caller moves on; code-mode blocks use it for the tool calls and cleanup they leave running.
