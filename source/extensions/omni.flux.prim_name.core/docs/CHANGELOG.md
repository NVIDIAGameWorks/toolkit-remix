# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.1.0]
### Added
- Added `get_label()` to return the visible prim name with an optional ancestor prefix.

## [1.0.0]
### Added
- Added shared prim nickname display and editing with Undo and label refreshes on stage changes.
- Added `get_prim_name_core_instance(context_name="")`. It creates one core for each USD context at the first call.
- Added the `_<index>` at the end of an instance name to the shared nickname of its source in labels.
- Added `get_display_name()`, `get_display_nickname()`, and `get_prefix()` to get the visible name, the nickname with
  its instance index, and the names of up to `prefix_depth` ancestors. `PrimNameCore.get_prefix_paths()` gives these
  ancestor paths.
