# Asset Importer Widget

Widgets for selecting files and configuring imports handled by `omni.flux.asset_importer.core`.

## Responsibilities

- Display file and texture input lists, file pickers, directory scanning controls, and selection failure dialogs.
- Browse Asset Library contents and hide known incompatible assets using a bundled static exclusion list.

Supported file extensions are matched case-insensitively, including USD formats.

## Non-Responsibilities

- File discovery and selection validation belong to `omni.flux.asset_importer.core`.
- Asset conversion belongs to the ingestion pipeline.
- Library publication and compatibility auditing happen outside this extension.

## Architecture

- `FileImportListWidget` owns the file input list and opens `AssetBrowserWindow` to select library assets.
- `AssetBrowserWindow` hosts the modal browser and adds selected URLs through the supplied callback.
- `AssetBrowserModel` applies the static exclusion list before Kit builds thumbnails or selects items across a range.
  It also keeps the library from inserting assets directly into the stage.
- `texture_import_list` owns texture paths and semantic texture types; `scan_folder` owns the directory-selection
  dialog and result model.

## Exclusion List Maintenance

Edit [the static exclusion list](../data/asset_library_exclusions.json) manually to add a known incompatible asset's
full URL or remove an entry after its compatibility has been verified. The extension does not audit assets or update
this list at runtime.

See [Ingest Tab](../../../../docs/toolkitinterface/remix-toolkitinterface-ingesttab.md#library-assets) for the selection
workflow.
