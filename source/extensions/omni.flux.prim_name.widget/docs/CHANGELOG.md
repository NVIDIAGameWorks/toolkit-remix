# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.0.0]
### Added
- Added a prim nickname editor and a visibility indicator. The editor discards unsaved text when the stage changes or
  the stored nickname of its prim changes.
- Elided a prefix or a name that is wider than its field, so that the visibility indicator stays visible.
- Added `prefix_depth` to show the names of the ancestors before the prim name.
- Added `context_name` to bind a field to the USD context that holds the stage of its prim.
