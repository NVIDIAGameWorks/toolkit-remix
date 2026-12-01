# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [3.7.0]
### Fixed
- Fixed result notifications to give the reason of a skipped or failed job, repeated Delete gestures to show one prompt, and the refresh to drop a job that a Delete removed.

## [3.6.1]
### Fixed
- Kept the replaced job details value trees until the next build, so their native rows no longer call a released delegate, and posted only the result notification for bulk actions, so Kit no longer drops it.

## [3.6.0]
### Fixed
- Used product usage snapshots for graph deletion and file counts, and clarified that deletion keeps files in use.
- Centralized submission counts, skip reasons, and one result notification per registered job for Asset Modifiers and AI Tools. A submission with no valid item shows the No Jobs Created error dialog.
- Replaced the mocked notification unit tests with E2E checks in the queue widget test.
- Registered accepted graphs through `register_graphs()`, read pending states in one snapshot pass, and released callbacks after completion, deletion, or notifier destruction.
- Kept notification implementation helpers in the notifications submodule.
- Awaited a fresh product usage snapshot before each file count and confirmed graph deletion.

## [3.5.0]
### Added
- Added a Target column that shows what each job changes, from `JobDisplayAdapter.get_targets()`.

### Fixed
- Gave the summary row its own `QueueFooterBackground` band so it no longer blends into the job rows.

## [3.4.0]
### Changed
- A display adapter registered for a job base type also serves its subclasses.

## [3.3.1]
### Fixed
- Fixed a race in the delete prompt tests: the tests now wait until the prompt is visible before they read it.

## [3.3.0]
### Added
- Added the Timed Out label with the existing error color and a Retry action for the same job.
- Added a graph Stop action that replaces Delete while a job runs and stays disabled until the job stops, and the Stopped label with Retry.

## [3.2.3]
### Changed
- Added regression coverage for skipped-job details and the Skipped status filter.
- A skipped job that produced outputs now shows as a neutral "Skipped" state, uses its state reason as the tooltip
  and as a "Reason" row in the Job Details overview, and exposes the same Apply controls and Apply display states as
  a done job. A skipped job without outputs keeps its problem presentation.

### Fixed
- Separated the edges in the Topology section of graph and job details. Each edge is one three-line block, and a
  larger gap divides one edge from the next, so several connections no longer read as one chain.

## [3.2.2]
### Fixed
- Fixed the Job Queue and Job Details windows showing no jobs: the queue widget and the job details panel now report their `destroyed` state, which an owning workspace window reads before it shows or cleans up its content.

## [3.2.1]
### Added
- Added queue-owned subscriptions for product adapter action events and targeted model refreshes.
- Added handler-provided Apply guidance, targeted readiness refreshes, a Stopping state that names active graphs, and Delete-key removal for selected graphs.
- Added compact collapsible job details with section-owned actions, severity-aware logs, expandable two-column typed-value trees, declared port-type diagnostics, responsive native middle-elision, and filtered graph reordering that preserves hidden queue order.
- Added an event-driven hierarchical graph/job queue with child-aware filters, collapsible structured details and logs, responsive long-name headers, section-owned detail actions, standard label sizing with monospace input/output values, exclusive state summaries, completion times, explicit Apply controls, deterministic bulk actions and selected-root deletion, exact-type product adapters, and native empty-tree behavior; removed the flat, widget-scheduled callback-era UI.
- Added queue filtering, drag-and-drop ordering, and display adapter hooks for product-owned queue integrations.

### Changed
- Updated queue states, filtering, and Apply controls for streamed snapshots and explicit handler policies.
- Redesigned the queue UI around Flux tree infrastructure, shared core settings, a details workspace panel, factory-backed adapter registration, and standard Kit prompts.

### Fixed
- Coalesced worker events into targeted visible-row updates, kept queue chrome and empty-state rendering stable, and allowed active job details to render before progress counts exist.
- Fixed queue status display, database event subscriptions, and runtime resource cleanup.
- Retained the job details typed-value trees so their native rows keep rendering, and refreshed the details panel when a details link reveals a child.

## [1.0.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.0.0] - 2025-10-20
### Added
- Init commit.

### Fixed
- Opened job folders on Linux and macOS without raising `NotImplementedError`.
- Added explicit queue widget cleanup for event subscribers, schedulers, and owned executors.
