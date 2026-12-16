# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.7.1]
### Fixed
- Held Apply and Revert during undo-history edits, and kept pipeline material commands out of the undo history.

## [1.7.0]
### Added
- Added `get_usage_snapshot` for Job Queue cleanup, and Replace Revert now restores the source reference on its owner prim at its original position.

## [1.6.1]
### Changed
- Removed agent-plugin tags from code comments.

## [1.6.0]
### Added
- Added `MetaStepOperation` and `skip_operations` so a caller can skip scale normalization or root wrapping.
- Stored generated reference markers relative to their author layer. Queued Apply and Revert still require the original project paths.
- Added persisted Apply/Revert coverage and reused in-place marker lookup for targets with the same owner.
- Protected persisted file inputs of queued jobs during graph cleanup.

## [1.5.0]
### Added
- Added shared reference Apply, Revert, and capture-owner Undo for asset modifiers and ComfyUI, with private ingestion timelines.
- Added `ApplyStageWatcher`, which refreshes Apply and Revert availability when a project opens or closes, and applies pending automatic jobs once their project opens again, for every Apply handler with a stage target.

## [1.4.0]
### Added
- Added `StandardizeLinearTexturesStep`, which writes every non-DDS texture as a linear float OpenEXR file and resolves every UDIM tile list before channel extraction, factor application, normal conversion, and DDS encoding. Added Skybox textures with linear BC6H UF16 output, and used linear BC4 for Anisotropy and Measurement Distance and linear BC7 for Single Scattering. The pipeline identifies DDS sources by their `DDS ` magic number, not their suffix, and DDS sources skip every step except the final DDS step.

## [1.3.0]
### Changed
- Added public frozen `TextureInfo` and `TEXTURE_INFO` in `constants`, keyed by `TextureTypes` with NVTT `BlockFormat` and `MipmapFilter` settings. `ConvertNormalStep` uses `OctahedralConverter.convert_file_to_octahedral` and does not run when no texture is a DirectX or OpenGL normal. DDS outputs from OpenEXR and Radiance HDR sources encode again one time, because their `src_hash` value now adds a fixed suffix to the file hash.

## [1.2.1]
### Added
- Added glTF/GLB material conversion with packed texture channel extraction and extra textures beside mesh outputs, renamed the optimization stages to Optimization preparation, Texture optimization, and Mesh optimization, restored the default material for meshes without a surface shader, renamed `TextureProcessingJob`, `TextureProcessingRequest`, `TextureProcessingResult`, and `TextureProcessingItem` to `TextureOptimization*` (persisted codec ids unchanged), and made the optimization jobs settle as skipped with outputs when there is no work: the prepare and mesh jobs skip with "Asset already optimized" for a source with a valid `.meta` sidecar and publish it in place so Apply still runs, and the texture job skips with "No textures to optimize" for an empty batch.

### Changed
- Removed the unused `lightspeed.trex.utils.common` dependency.
- `ConvertDDSStep` copies a `.dds` source unchanged, whatever its file name, so an encoded texture is never compressed twice. `RemixAssetPipelineContext.force_dds_reencode` re-enables the re-encode. Removed `get_legacy_dds_suffixes`.

### Fixed
- Preserved distinct texture factor values in output paths and reused DDS tiles already at their workspace destination.
- Restored legacy model material name rules and converter selection, and required successful metadata validation before mesh optimization skips.

## [1.2.0]
### Added
- Added the Remix texture and mesh pipelines as typed job-queue graphs, published lineage, a public `metadata` module, default Apply handlers, and e2e tests that prove legacy-ingested fixtures are named, hashed, and reused as the retired validator did; the collect/update/metadata steps and stage cache are replaced by texture discovery, texture application, and an async pooled USD context lease.
- Added `add_asset_optimization_jobs` to append the Prepare, texture, and mesh optimization jobs to an existing graph from a request or an upstream output.

### Changed
- Matched the legacy output contract: `<stem>.usd` with `./textures/<stem>.<letter>.rtex.dds` beside it, legacy-only sidecar keys with `src_hash`-based DDS reuse, no triangulation; removed the texture job's shared-conversion grouping and consolidated loose helpers into `utils`, `RemixAssetPipelineContext.textures`, `TextureAsset.source_path`, and `omni.flux.utils.common.path_utils.get_local_path`.
- Derived each model material target from its authored shader identifier and removed the caller-selected `MaterialType`; `MeshOptimizationRequest.output_url` now selects a local or remote destination, and the mesh job publishes the complete optimized directory there.
- Let the metadata helpers read and write sidecars for remote URLs, capture a rollback receipt before each Apply, and restore every prior sidecar when a later write fails; create missing remote parent directories before publication.

## [1.1.2]
### Changed
- DDS conversion now calls `omni.flux.nvtt.core.encode_dds` directly with typed `BlockFormat`, `gamma_encoded`, and
  `MipmapFilter` settings derived from `TextureInfo`, instead of starting one `nvtt_export` subprocess per texture.

## [1.1.1]
### Fixed
- Fixed the end-to-end progress test to observe each committed targeted progress notification.

## [1.1.0]
### Added
- Added a reusable typed texture-processing job with asynchronous progress, immutable results, explicit codecs, source-relative semantic output paths, direct USD shader metadata, and transactional local or remote publication.

### Fixed
- Preserved normal-map convention and collected USD dependency identity in stable published texture paths.
- Kept project-independent texture outputs in their durable queue job directory when no publication URL is supplied.

## [1.0.0]
### Added
- Created the Remix asset pipeline foundation with a stable asset item, texture conversion steps, metadata sidecars, canonical step ordering, unit coverage, and high-level README architecture diagrams.
