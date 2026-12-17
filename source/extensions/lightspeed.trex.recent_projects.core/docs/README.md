# lightspeed.trex.recent_projects.core

Maintains the persisted list of recent RTX Remix projects and validates the USD layers needed to display project
details.

## Responsibilities

- Load, validate, update, and save recent-project entries, keeping the newest 41.
- Read project metadata and report invalid root or non-capture sublayers.
- Cache validation details with filesystem fingerprints for the project root and every checked non-capture sublayer.
- Locate project thumbnails.
- List the recent projects whose files still exist, newest first, for the `get_recent_projects` route of
  `lightspeed.trex.service.core`.
- Keep the recent-project file in this app's documents folder, or in the one of the app named by the
  `/exts/lightspeed.trex.recent_projects.core/app_name_override` setting when it isn't blank. The headless Toolkit
  sets `RTX Remix`, so it lists and adds to the windowed Toolkit's recent projects.

## Non-Responsibilities

- Render the recent-project list or decide when a caller-owned validation batch is persisted.
- Validate capture sublayers, which are intentionally excluded from recent-project detail validation and fingerprints.
- Open a selected project into the application workspace.

## Architecture

`RecentProjectsCore` owns the recent-project JSON file, list operations, USD validation, thumbnail lookup, and cache
mutation. Saves write a same-directory temporary file and atomically replace the recent-project JSON, preserving the
previous file when replacement fails. Each recent-project entry may contain a `validation` mapping with this schema:

```text
validation:
  schema: 2
  inputs: {game, capture}
  fingerprints: {layer_path: {exists, is_file, size, mtime_ns}}
  details: {project detail fields}
```

A cache hit requires an explicitly successful validation result (`Invalid: []`), matching game/capture inputs, and
matching fingerprints for every checked path. Invalid, missing, or malformed results are not cached, so the next request
retries validation. Changes to recent metadata, the root, or any checked non-capture sublayer invalidate cached details.

When `get_path_detail()` loads recent data itself, it immediately persists a successful cache miss. When a caller
supplies a shared recent-data mapping, the method mutates that mapping without saving it; the caller owns batching and
persistence.

`get_recent_projects_with_data_models()` lists the recent entries newest first and leaves out files that no longer
exist or whose file details it cannot read.
