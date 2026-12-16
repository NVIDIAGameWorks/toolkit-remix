# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.2.0]
### Added
- Added the prebundle's `bin` folder to `PATH` at startup so its console scripts are found, and pointed `MONTY_BIN` at its `monty` worker so another Monty install cannot replace it

### Changed
- Upgraded `fastmcp` to 4.1.3 and added `pydantic-monty` 1.2.0, the Code Mode sandbox

## [4.1.0]
### Added
- Added SQLAlchemy, Alembic, and aiosqlite to the shared pip archive.

## [4.0.0]
### Removed
- Removed `fast-version`.

## [3.0.0]
### Changed
- Upgraded `fastmcp` to 4.0.10, `fastapi` to 0.142.2, `pydantic` to 2.13.5 and `pyperclip` to 1.11.0, which brings `starlette` 1.7.0 and `mcp` 2.2.0 and drops `httpx`, `httpx-sse`, `httpcore`, `typer`, `shellingham` and `colorama`. Prebundled package metadata now resolves by its hyphenated name, such as `importlib.metadata.version("email-validator")`, which Kit's importer does not normalize

## [2.2.5]
### Fixed
- Added regression coverage for incompatible package files in the shared pip archive.

## [2.2.4]
### Removed
- Removed unused Hugging Face dependencies from the shared pip archive.

## [2.2.3]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.2.2]
### Removed
- Removed internal pip prebundle module path

## [2.2.1]
### Changed
- Modernize python style and enable more ruff checks

## [2.2.0]
### Changed
- Expose Internal & Flux Pip Archives in the same extension

### Added
- Added module-level fix for `pygit2` DLL loading on Windows Python 3.8+

## [2.1.1]
### Fixed
- Fixed Test assets too large to work without LFS

## [2.1.0]
### Added
- Added missing automodule directives for documentation

## [2.0.2]
### Changed
- Conform to ${target_deps} for path

## [2.0.1]
### Fixed
- Fixed tests flakiness

## [2.0.0]
### Changed
- Change the PIP Archive input directory

## [1.9.0] - 2024-03-01
### Added
- Add `fast-version`

### Changed
- Update `remix-client` and `remix-models-i2m`

## [1.8.4]
### Changed
- Added centralized test settings

## [1.8.3]
### Changed
- Set Apache 2 license headers

## [1.8.2] - 2024-02-23
### Changed
- Update `remix-client` and `remix-models-i2m`

## [1.8.1] - 2024-01-23
### Changed
- Update `remix-client` and `remix-models-i2m`

## [1.8.0] - 2024-01-12
### Changed
- Update `remix-client` and `remix-models-i2m`

## [1.7.0] - 2023-12-20
### Changed
- Update `remix-client` and `remix-models-i2m`

## [1.6.1] - 2023-12-08
### Fixed
- Fix remix libs resolution

## [1.6.0] - 2023-12-08
### Added
- Add `remix-client` and `remix-models-i2m`

## [1.5.0] - 2023-08-24
### Added
- Add `pyperclip`

## [1.4.0] - 2023-08-02
### Changed
- Add target platform to publish different version for Linux/Window

## [1.3.0] - 2023-07-19
### Changed
- upgrade shapely to 2.0.1

## [1.2.1] - 2023-06-23
### Fixed
- shapely import

## [1.2.0] - 2023-06-23
### Changed
- upgrade for publish

## [1.1.0] - 2023-03-08
### Changed
- upgrade for publish

## [1.0.0] - 2023-03-08
### Added
- Init commit.
