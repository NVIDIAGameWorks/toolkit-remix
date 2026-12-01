# omni.flux.job_queue.widget

Hierarchical UI for queues owned by `omni.flux.job_queue.core`.

## Responsibilities

- Render every job graph as a collapsed native TreeView root with topologically ordered job children.
- Preserve graph expansion and job selection across event-driven refreshes by durable IDs.
- Filter child jobs while retaining roots with matches; aggregate root status from every child.
- Provide generic Apply, Reapply, Decline, Revert, running-job Stop, timed-out and stopped job Retry, and
  selected-graph Delete controls.
- Expose persistent Start and Stop controls for the core-owned scheduler, with Running, Stopping, and Stopped status.
- Confirm Revert and selected-graph Delete, and report exact bulk-action results with native notifications.
- Provide job-type display adapters for job names, user-facing progress, focus/edit, and product actions.
- Show graph summaries, topology, exclusive child-state counts, and clickable child navigation in the details panel.
- Show typed job ports, available values, product metadata/actions, logs, and explicitly labelled technical diagnostics.
- Centralize submission counts, skip reasons, and one result notification per registered job.

## Non-Responsibilities

- Persisting graphs, jobs, execution state, outputs, or Apply lifecycle state.
- Scheduling or executing jobs.
- Applying or reverting product data.
- Defining product-specific job or Apply handler types.

## Architecture

```text
QueueInterface events + snapshots
              |
              v
         QueueModel
          /      \
         v        v
  Queue Tree   Details Panel
         |
         v
Exact JobDisplayAdapter

ApplyExecutor <--- generic Check / X actions
```

`QueueWidget.show(True)` subscribes to targeted progress, job, structural mutation, and external-condition events before
its initial synchronization. Worker-event bursts are coalesced into one UI-loop drain. Progress batches mutate retained
labels in place, targeted job events evaluate only their own filter membership, structural events synchronize once while
retaining unchanged rows, and external conditions compare adapter presentation values before invalidating affected
visible rows. Native TreeView virtualization builds cells only for the viewport, while collapsed children have no cells
to update. Decorative alternating backgrounds rebuild only when visible membership changes. The widget never polls and
never owns a scheduler. Its toolbar
subscribes to the persistent scheduler-enabled setting for the widget lifetime and changes only that setting; core owns
the scheduler and pauses or resumes dispatch. Active jobs finish before the toolbar changes from **Stopping** to **Stopped**.
Its tooltip names each graph still active. **Start** resumes dispatch immediately while those jobs retain their concurrency slots.

`QueueWidget` and `JobDetailsPanel` both report `destroyed` after `destroy()`. An owning workspace window reads that
state to rebuild dead content instead of showing it again, and to skip a second cleanup.

Filters determine which children are visible and which children graph or footer actions capture. Aggregate root status
still considers every child, and the root tooltip reports exact state counts plus decisive jobs hidden by filters.
Graph details merge states that share one user-facing label and describe terminal execution counts as finished jobs.

Execution failures with a `TimeoutError` diagnostic appear as **Timed Out**. Other execution failures remain **Failed**.
Timed-out jobs use the same error color as other failures. The **Timed Out** label and **Retry** action identify them.
The **Failed** status filter includes both states. Timeouts count as terminal execution failures in graph status,
completion times, and Status details. Primary status help uses the safe reason, not the diagnostic message or traceback.
Execution failures with a `CancelledError` diagnostic appear as **Stopped**, with the same color, filter, and Retry
behavior as **Timed Out**. While a graph has a running child, a **Stop** action replaces **Delete** in the graph row.
Stop calls `QueueInterface.cancel_job` for each running child. Stop is disabled while every running child has a stop
request (`QueueInterface.is_cancel_requested`) and waits for its cleanup to end.
Only timed-out and stopped children expose **Retry**, before product actions in the **Actions** column. Retry reserves
the job before it calls `QueueInterface.retry_job` off the UI thread. Core retains the job ID and job data and schedules
another execution attempt.

Check and X reserve every eligible captured job synchronously before scheduling work, so repeated gestures and jobs later
in a bulk sequence are disabled immediately. Core Apply execution remains the authoritative cross-view deduplication
boundary. Apply-operation failures retain the prior stable disposition, remain available for an explicit retry, and do
not automatically loop. Filter-scoped root and footer actions remain available for other eligible jobs. Selected-graph
Delete remains available for completed work and warns that queue cleanup does not restore project changes.

Display adapters register one explicit `name` and one `job_type`. Lookup uses the nearest registered type in the
job's MRO, so an exact registration wins over its base type, and never depends on registration order. Active adapters may provide user-facing status and progress phrases, a temporary waiting reason,
an ordered collection of product actions with stable IDs, and ordered product-detail sections with explicit placement
and optional local directories. They may create one model-scoped action event subscription while the queue is visible.
The queue owns that subscription; the product adapter handles its events and requests the appropriate model rows to
refresh. Generic fallbacks do not expose persisted exception text or implementation class names.
Graph labels always come from the persisted graph snapshot.

Repeated Delete requests for the same selection use one file count and show one confirmation.

Selected-graph Delete first renames every existing queue-owned `<database parent>/jobs/<job_id>` directory into
same-volume inactive staging directories. All selected graphs are removed in one SQLite transaction; if staging or
SQLite deletion fails, every directory is restored and every graph remains. After SQLite commits, staged files are
deleted asynchronously. Cleanup failure cannot resurrect committed graph deletions; a warning identifies each retained
inactive staging directory.

`JobDetailsPanel.show(True)` subscribes before reading model selection. Hiding the panel releases its subscriptions.
The panel reads topology, ports, and optional typed values only through `QueueInterface.get_job_details`. A compact
three-row identity header places the ellipsized title and graph actions first, then the graph/stage context, then the
status and progress; complete title text remains available in a tooltip. Overview, product sections, and the
severity-aware log viewer place common information first. Every
information group uses the native collapsible property frame and retains its expanded state through live refreshes.
Inputs, outputs, topology, identifiers, and durable diagnostics follow as structured key/value sections. Inputs and
outputs use native expandable trees for dataclasses, mappings, sequences, enums, paths, and IDs instead of displaying
object representations. Their aligned key/value columns use the shared monospace font without reducing the standard
label size. Nested data indents inside one proportional key column, so every value retains a stable second-column
boundary; long keys ellipsize and expose their complete text in a tooltip.
Exact directories appear as actions in their owning Inputs, Outputs, or product section. Logs own their copy action;
technical sections own actions that copy their identifiers and diagnostics. Technical exception types and tracebacks
appear only in the final **Technical details** section. Detail labels use the same standard sizes as the rest of the app.

The six columns are **Job / Stage**, **Target**, **Status**, **Completed**, **Apply**, and **Actions**. Target shows the
first path from `JobDisplayAdapter.get_targets()` like the Stage Manager (`mesh_123/mesh`), a bold count of the
others, and every full path in the tooltip. Only the longer of the parent name and the name elides. A graph
shows the targets of its first job that has any. Status combines the current state with structured job or graph progress. Completed shows execution completion time; clicking its header or any
completed timestamp toggles the persistent relative/absolute format. Only graph roots are
draggable or deletable. A one-job graph still renders as a root and one child. The toolbar filter button opens one
Stage Manager-style popup containing the graph/stage, status, and Apply filters. The Apply filter exposes the five
durable dispositions directly: **Not Ready**, **No Apply Needed**, **Ready to Apply**, **Applied**, and **Declined**.
The adjacent **AUTO**/**MANUAL** badge toggles the persistent automatic-Apply preference. Detailed operation failures
remain in Status and tooltips.

## Notifications

Asset Modifiers and AI Tools use the shared notification API.
`omni.flux.job_queue.widget.notifications.post_submission_notification(submitted_count, skip_reasons, button_infos=None)`
reports the accepted count.
If items were skipped, it also reports their count and the first reason.
Skips use `WARNING`. Other submissions use `INFO`.
Zero accepted jobs is an error. Kit notifications have no error status, so it shows the modal **No Jobs Created**
dialog with the first skip reason instead of a notification.
Callers can supply buttons that open the relevant workspace.

Register the prepared graphs after submission settles, including when it raises or is cancelled:

```python
from omni.flux.job_queue.widget import get_job_result_notifier

get_job_result_notifier().register_graphs(graphs)
```

`register_graphs(graphs, summarize=None, on_result=None)` registers each graph's first job with its graph name.
Graphs that the queue did not accept are ignored.
This preserves result notifications when persistence completes before submission cancellation reaches the caller.
Call `register_graphs()` in a `finally` block around the awaited submission.
The submission must settle persistence before it propagates cancellation.

`register(job_id: UUID, graph_name: str, summarize=None, on_result=None)` tracks that job, not the whole graph.
The notifier posts once when the job reaches a terminal state.
Registration reports an already-terminal job synchronously before it returns.
For `DONE`, `summarize(job_id)` can return the result text.
If no summary is available, the text is `graph name: state`, followed by the stored state reason when the job has one.
A skipped or failed job thus reports why it did not finish.
Status tooltips and result notifications replace known job IDs with `another job` and keep unrelated identifiers.
`FAILED` uses `WARNING`. Other terminal states use `INFO`.
After the notification, `on_result(message)` can update a caller-owned result field, such as **Last Run**.

The widget extension owns the `JobResultNotifier` instance and releases its queue subscriptions at shutdown.
The notifier retains callbacks until the job completes, its graph is deleted, or the notifier is destroyed.
Queue events reach the main loop before the notifier posts notifications or calls result callbacks.
Callers use `get_job_result_notifier()` instead of creating their own notifier or queue subscription.
