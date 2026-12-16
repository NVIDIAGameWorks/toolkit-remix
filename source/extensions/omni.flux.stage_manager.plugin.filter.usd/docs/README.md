# omni.flux.stage_manager.plugin.filter.usd

Reusable USD filters and Search for the Stage Manager.

## Responsibilities

- Match USD prim types, visibility, and custom tags in context filters.
- Match row labels and source paths in Search.
- Apply an active Search again when a stored nickname changes.

## Non-Responsibilities

- Tree items supply the rendered labels. Tree models project matching rows.

## Architecture

`AdditionalFilterPlugin` exposes both filter types. See [filter execution phases](../../../../docs_dev/patterns/stage-manager.md#filter-execution-phases).
