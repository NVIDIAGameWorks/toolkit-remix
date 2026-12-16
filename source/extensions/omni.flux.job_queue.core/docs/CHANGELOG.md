# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [5.1.1]
### Fixed
- An `ApplyConflictError` raised after the claim puts an idle job back as it was, so a later reconcile can apply it.

## [5.1.0]
### Added
- Added the `actions` module with Stop and Retry rules and a duplicate graph ID check for queue clients, and an awaited Apply completion event.
- Added `ApplyConflictError`, `GraphOrderConflictError` and `JobNotFoundError`, so clients can tell a refused request from a handler failure.
- Added `QueueInterface.detach_graphs` and `remove_detached_directories`, so a client can remove deleted graph folders on a worker thread.

## [5.0.1]
### Changed
- Removed agent-plugin tags from code comments.

## [5.0.0]
### Changed
- Required a `UsageSnapshot` for graph deletion and file counts to preserve files in use and remove unused published output folders. A file that refers to an output keeps it only from outside the output folder.
- Added `UsageSnapshot.from_urls`, which normalizes each distinct local URL once per call and removes remote URLs.
- Changed `usage_snapshot_provider` to return an awaitable snapshot with current open-stage usage after project scans and no verified roots after any scan failure.

### Fixed
- Protected persisted job inputs during graph cleanup, rejected linked queue folders, and retained uninspectable published outputs without blocking idle graph deletion.
- Indexed candidate folder ancestors once for usage checks and gave file references named fields.
- Preserved inputs from every remaining graph during deletion, including declined results that still permit Apply.
- Loaded deletion-planner job payloads in one query.
- Stopped automatic Apply from logging an error when graph deletion removes a job before its queued reconciliation runs.

## [4.2.0]
### Added
- Added `JobError.timed_out`, failed-job Retry, and dispatch pause/resume without waiting for active executions.
- Added `QueueInterface.cancel_job`, `QueueInterface.is_cancel_requested`, and `JobError.cancelled` to stop one running job once.

### Fixed
- Retry preserves explicit skips with different prerequisite reasons, and execution writes failure diagnostics before it publishes the failed state.

## [4.1.1]
### Changed
- Retained skipped outputs now have manual and automatic Apply coverage, and saved outputs require every declared port.
- Jobs can return a skip reason with retained outputs that satisfy dependencies and support Apply. The job log records `Skipped: <reason>` instead of `Completed successfully`.

## [4.1.0]
### Added
- Added targeted progress and external-readiness events, handler-owned Apply readiness guidance, and atomic multi-graph submission with one structural-change notification.
- Added deterministic queue ordering plus product-owned apply-handler APIs.

### Changed
- Replaced persistence plugin classes with explicit immutable codec values and a focused registry.
- Replaced the queue with typed graphs, explicit codecs, event-driven per-type scheduling, structured progress, atomic dependency handling and selected-graph deletion, crash-safe Apply/Reapply/Revert state, and a minimal package-root API; removed superseded callback, compatibility, history, dynamic-import, callable-persistence, and synchronous-execution paths.
- Made `QueueInterface` the sole submission API and centralized streamed snapshots and explicit apply policies in the shared runtime.
- Moved job queue settings, apply-handler selection, plugin registration, and lifecycle ownership into the shared core and factory flow.

### Fixed
- Made Decline restore any target covered by a failed Apply receipt before recording the output as declined.
- Hardened dependency retries, atomic dispatch, persistent production storage, interrupted-runtime recovery, event
  replay, main-thread Apply evaluation, Apply retries, and shutdown.
- Fixed executor handling, durable applied-state tracking, persisted validation, database events, and nonblocking shutdown.
- Made an explicit Apply that promotes a running reconciliation still apply. The reconciliation resolved its handler binding off the loop, so a manual-policy job returned and reported success to the caller without applying anything.

### Removed
- Removed graph-owned submission, the ambiguous registry accessor, the obsolete pending state, and unused queue-level
  Revert scheduling and state; successful effects use product-owned undo workflows.

## [1.0.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.0.0] - 2025-10-14
### Added
- Init commit.

### Fixed
- Ignored non-init dataclass fields during job queue serialization.
- Closed job stdout handles if stderr log setup fails and tightened callable job parameter typing.
- Made executor finalization nonblocking and improved job wait timeout diagnostics.
- Clarified job result timeout documentation.
- Added standard logging fallbacks for scheduler status messages.
- Tightened in-memory SQLite path detection for the default process executor.
- Added cleanup for job queue event subscriber threads.
