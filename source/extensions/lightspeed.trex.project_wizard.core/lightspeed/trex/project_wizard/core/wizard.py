"""
* SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
* SPDX-License-Identifier: Apache-2.0
*
* Licensed under the Apache License, Version 2.0 (the "License");
* you may not use this file except in compliance with the License.
* You may obtain a copy of the License at
*
* https://www.apache.org/licenses/LICENSE-2.0
*
* Unless required by applicable law or agreed to in writing, software
* distributed under the License is distributed on an "AS IS" BASIS,
* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
* See the License for the specific language governing permissions and
* limitations under the License.
"""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path
from shutil import copytree
from subprocess import CalledProcessError
from typing import TYPE_CHECKING, Any
from collections.abc import Callable

import carb
import carb.settings
import omni.usd
from lightspeed.common import constants as _constants
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManager
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.capture.core.shared import Setup as _CaptureCore
from lightspeed.trex.replacement.core.shared import Setup as _ReplacementCore
from lightspeed.trex.rtxio.core import RtxIoCore as _RtxIoCore
from lightspeed.trex.rtxio.core import RtxIoProbeResult as _RtxIoProbeResult
from omni.flux.utils.common import Event as _Event
from omni.flux.utils.common import EventSubscription as _EventSubscription
from omni.flux.utils.common.symlink import create_folder_symlinks as _create_folder_symlinks
from omni.flux.utils.common.symlink import get_path_or_symlink as _get_path_or_symlink
from omni.kit.usd.layers import LayerUtils as _LayerUtils

from .items import ProjectWizardSchema as _ProjectWizardSchema

if TYPE_CHECKING:
    from functools import partial


SETTING_JUNCTION_NAME = "/exts/lightspeed.trex.project_wizard.core/force_use_junction"
PROJECT_LOADING_PROGRESS_START = 30


class ProjectWizardCore:
    CONTEXT_NAME = "ProjectWizard"

    def __init__(self):
        """
        Project Wizard core that creates project scaffolding according to a given schema.
        """
        self._rtxio_core = _RtxIoCore()
        self.__on_run_finished = _Event()
        self.__on_run_progress = _Event()
        self.__on_log_info = _Event()
        self.__on_log_error = _Event()

    def subscribe_run_finished(self, callback: partial | Callable[[bool, str | None], Any]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_run_finished, callback)

    def subscribe_run_progress(self, callback: Callable[[float], Any]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_run_progress, callback)

    def subscribe_log_info(self, callback: Callable[[str], Any]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_log_info, callback)

    def subscribe_log_error(self, callback: Callable[[str], Any]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_log_error, callback)

    def destroy(self):
        """Release retained helper cores owned by the wizard."""
        rtxio_core = self._rtxio_core
        if rtxio_core is not None:
            rtxio_core.destroy()
            self._rtxio_core = None

    def setup_project(self, schema: dict, dry_run: bool = False):
        r"""
        Run the project setup using the given schema.

        Args:
            schema: the schema to use for the project creation. Please see the documentation.
            dry_run: whether a dry run or a "real" run should be performed.

        Examples:
            >>> ProjectWizardCore(
            >>>    {
            >>>         "existing_project": False,
            >>>         "project_path": Path("R:\Remix\projects\MyProject\my_project.usda")
            >>>         "remix_directory": Path("R:\Remix\rtx-remix"),
            >>>         "mod_file": Path("R:\Remix\rtx-remix\mods\ExistingMod1\existing_mod_1.usda"),
            >>>         "existing_mods": [
            >>>             Path("R:\Remix\rtx-remix\mods\ExistingMod1\existing_mod_1.usda")
            >>>         ],
            >>>         "capture_file": Path("R:\Remix\rtx-remix\captures\capture_1.usda"),
            >>>    }
            >>>)
        """
        return asyncio.ensure_future(self.setup_project_async(schema, dry_run))

    @omni.usd.handle_exception
    async def setup_project_async(self, schema: dict, dry_run: bool = False) -> tuple[bool, str | None]:
        """
        Asynchronous implementation of setup_project
        """
        return await self.setup_project_async_with_exceptions(schema, dry_run)

    async def setup_project_async_with_exceptions(self, schema: dict, dry_run: bool = False) -> tuple[bool, str | None]:
        """
        Asynchronous implementation of setup_project, but async without error handling.  This is meant for testing.
        """
        layer_manager = None
        capture_core = None
        replacement_core = None
        try:
            self._on_run_progress(0)
            self._log_info("Starting project setup")

            context, stage = await self._setup_usd_stage()
            self._on_run_progress(10)

            self._log_info("Setup core and validated schema")
            layer_manager = _LayerManager(self.CONTEXT_NAME)
            capture_core = _CaptureCore(self.CONTEXT_NAME, notify_capture_imported=False)
            replacement_core = _ReplacementCore(self.CONTEXT_NAME)
            model = _ProjectWizardSchema(**schema)
            self._on_run_progress(20)

            project_directory: Path = model.project_file.parent
            deps_directory: Path = project_directory / _constants.REMIX_DEPENDENCIES_FOLDER
            mods_directory: Path = deps_directory / _constants.REMIX_MODS_FOLDER
            captures_directory: Path = deps_directory / _constants.REMIX_CAPTURE_FOLDER

            if not model.existing_project:
                mods_error = self._create_mods_dir(model.remix_directory, dry_run)

                # If for some reason the user has a file here, tell them
                if mods_error:
                    self._log_error(mods_error)
                    self._on_run_finished(False, error=mods_error)
                    return False, mods_error

            symlink_error: str | None = None
            # If a remix_directory was provided, check for existing symlinks and create them if they don't exist.
            if model.remix_directory:
                symlink_error = await self._create_symlinks(
                    model, project_directory, deps_directory, model.remix_directory, dry_run
                )
            # Confirm that the symlinks were created or existed already.
            try:
                await asyncio.wait_for(
                    self._check_symlinks_exist(model, project_directory, deps_directory, dry_run), timeout=5.0
                )
            except TimeoutError:
                symlink_error = f"{symlink_error}\nTimeout: Symlinks were not created within 5 seconds"

            if symlink_error:
                self._log_error(symlink_error)
                self._on_run_finished(False, error=symlink_error)
                return False, symlink_error
            self._on_run_progress(PROJECT_LOADING_PROGRESS_START)

            if model.existing_project:
                if model.extract_rtxio_packages:
                    extract_error = await self._extract_rtxio_packages(
                        model.project_file.parent,
                        dry_run,
                        overwrite_existing=model.extract_rtxio_overwrite_existing,
                        progress_start=PROJECT_LOADING_PROGRESS_START,
                        progress_end=45 if model.capture_file else 95,
                    )
                    if extract_error:
                        self._log_error(extract_error)
                        self._on_run_finished(False, error=extract_error)
                        return False, extract_error
                if model.capture_file:
                    if not dry_run:
                        result, _ = await context.open_stage_async(str(model.project_file))
                        if not result:
                            error_message = f"Could not open stage for the project file ({model.project_file})."
                            self._log_error(error_message)
                            self._on_run_finished(False, error=error_message)
                            return False, error_message
                    self._on_run_progress(50)
                    await self._insert_capture_layer(capture_core, captures_directory, model.capture_file, dry_run)
                    self._on_run_progress(75)
                    await self._save_project_layer(layer_manager, dry_run)
                    self._on_run_progress(90)
                self._log_info(f"Project is ready: {model.project_file}")
                self._on_run_progress(100)
                self._on_run_finished(True)
                return True, None

            stage = await self._create_project_layer(model.project_file, layer_manager, context, stage, dry_run)
            self._on_run_progress(40)

            if not dry_run and not stage:
                error_message = f"Could not open stage for the project file ({model.project_file})."
                self._log_error(error_message)
                self._on_run_finished(False, error=error_message)
                return False, error_message

            await self._insert_capture_layer(capture_core, captures_directory, model.capture_file, dry_run)
            self._on_run_progress(50)

            await self._insert_existing_mods(
                replacement_core, model.existing_mods, model.mod_file, mods_directory, dry_run
            )
            self._on_run_progress(60)

            if model.mod_file:
                mod_file = await self._setup_existing_mod_project(
                    replacement_core,
                    model.mod_file,
                    project_directory,
                    dry_run,
                    extract_rtxio_packages=model.extract_rtxio_packages,
                    extract_rtxio_overwrite_existing=model.extract_rtxio_overwrite_existing,
                )
            else:
                mod_file = await self._setup_new_mod_project(replacement_core, project_directory, dry_run)
            self._on_run_progress(70)

            await self._save_authoring_layer(mod_file, stage, dry_run)
            self._on_run_progress(80)

            await self._save_project_layer(layer_manager, dry_run)
            self._on_run_progress(90)

            self._log_info(f"Project is ready: {model.project_file}")
            self._on_run_progress(100)
            self._on_run_finished(True)

            return True, None
        except Exception as e:  # noqa: BLE001
            error_message = f"An unknown error occurred: {e}"
            self._log_error(error_message)
            self._on_run_finished(False, error=error_message)

            return False, error_message
        finally:
            for helper in (replacement_core, capture_core, layer_manager):
                if helper is not None:
                    helper.destroy()
            self._destroy_context()

    def _create_mods_dir(self, remix_directory, dry_run):
        # Mod dir validation should check if mods dir exists, if not create
        rtx_remix_mods_directory = remix_directory / _constants.REMIX_MODS_FOLDER
        if not rtx_remix_mods_directory.exists():
            if dry_run:
                self._log_info(f"Creating directory at '{rtx_remix_mods_directory}'")
            else:
                rtx_remix_mods_directory.mkdir()

        # If for some reason the user has a file here, tell them
        if not dry_run and not rtx_remix_mods_directory.is_dir():
            return f"Please delete the file named {_constants.REMIX_MODS_FOLDER}, under {_constants.REMIX_FOLDER}."

        return None

    def _on_run_finished(self, result, error=None):
        self.__on_run_finished(result, error)

    def _on_run_progress(self, progress):
        self.__on_run_progress(progress)

    def _log_info(self, message):
        carb.log_info(message)
        self.__on_log_info(message)

    def _log_error(self, message):
        carb.log_error(message)
        self.__on_log_error(message)

    def _destroy_context(self):
        if omni.usd.get_context(self.CONTEXT_NAME):
            omni.usd.destroy_context(self.CONTEXT_NAME)

    async def _setup_usd_stage(self):
        self._log_info("Setting up USD context and stage")

        if not omni.usd.get_context(self.CONTEXT_NAME):
            omni.usd.create_context(self.CONTEXT_NAME)

        context = omni.usd.get_context(self.CONTEXT_NAME)

        await context.new_stage_async()
        stage = context.get_stage()

        return context, stage

    def need_deps_directory_symlink(self, model):
        project_directory = model.project_file.parent
        deps_directory = project_directory / _constants.REMIX_DEPENDENCIES_FOLDER
        return not _ProjectWizardSchema.is_deps_directory_valid(deps_directory)

    def need_project_directory_symlink(self, model):
        remix_directory = model.remix_directory
        if not remix_directory:
            return False
        remix_mods_directory = remix_directory / _constants.REMIX_MODS_FOLDER
        remix_project_directory = remix_mods_directory / model.project_file.parent.stem
        return not _get_path_or_symlink(remix_project_directory)

    def cancel_rtxio(self):
        rtxio_core = self._rtxio_core
        if rtxio_core is not None:
            rtxio_core.cancel()

    async def probe_rtxio_project(
        self,
        model: _ProjectWizardSchema,
        *,
        on_progress: Callable[[int, int, str], Any] | None = None,
    ) -> _RtxIoProbeResult:
        probe_directory = (
            model.project_file.parent if model.existing_project else model.mod_file.parent if model.mod_file else None
        )
        if not probe_directory:
            return _RtxIoProbeResult(package_files=[], broken_references=[], was_cancelled=False)

        probe_stage_file = model.project_file if model.existing_project else model.mod_file
        rtxio_core = self._rtxio_core
        progress_sub = rtxio_core.subscribe_progress(on_progress) if on_progress else None
        try:
            return await rtxio_core.probe_directory(probe_directory, probe_stage_file)
        finally:
            if progress_sub is not None:
                del progress_sub

    async def _create_symlinks(
        self,
        model: _ProjectWizardSchema,
        project_directory: Path,
        deps_directory: Path,
        remix_directory: Path,
        dry_run: bool,
        create_junction: bool = False,
    ) -> str | None:
        """Create symlinks for the project or return error message"""
        settings = carb.settings.get_settings()
        if settings.get(SETTING_JUNCTION_NAME):
            create_junction = True

        remix_mods_directory = remix_directory / _constants.REMIX_MODS_FOLDER
        remix_project_directory = remix_mods_directory / project_directory.stem

        if not remix_mods_directory.exists():
            if not dry_run:
                remix_mods_directory.mkdir(parents=True)
            else:
                self._log_info(f"Creating parent directory '{remix_mods_directory}'")

        symlink_directories = []

        if self.need_deps_directory_symlink(model):
            if not dry_run:
                symlink_directories.append((deps_directory, remix_directory))
            else:
                self._log_info(f"Symlink from '{remix_directory}' to '{deps_directory}'")

        # If the project doesn't already exists in the rtx-remix dir
        if self.need_project_directory_symlink(model):
            if not dry_run:
                symlink_directories.append((remix_project_directory, project_directory))
            else:
                self._log_info(f"Symlink from '{project_directory}' to '{remix_project_directory}'")
        elif remix_project_directory.resolve() != project_directory.resolve():
            # Don't allow creating a new project with the same name as an existing project.
            # If OPENING a project from the rtx-remix dir it will have the same path.
            return (
                f"A project with the same name already exists in the '{_constants.REMIX_FOLDER}' directory: "
                f"'{remix_project_directory}'"
            )

        if symlink_directories:
            try:
                _create_folder_symlinks(
                    symlink_directories, create_junction=create_junction, replace_existing_links=True
                )
            except (OSError, CalledProcessError) as error:
                return f"Unable to rebuild invalid '{_constants.REMIX_DEPENDENCIES_FOLDER}' directory: {error}"

        return None

    async def _create_project_layer(self, project_file, layer_manager, context, stage, dry_run):
        self._log_info(f"Create project file: {project_file}")

        if dry_run:
            return stage

        layer_manager.create_layer(
            str(project_file), layer_type=_LayerType.workfile, set_edit_target=True, do_undo=False
        )
        result, _ = await context.open_stage_async(str(project_file))

        return context.get_stage() if result else None

    async def _insert_capture_layer(self, capture_core, deps_captures_directory, capture_file, dry_run):
        deps_capture_file = deps_captures_directory / capture_file.name
        self._log_info(f"Add Sub-Layer to Project: {deps_capture_file}")

        if not dry_run:
            capture_core.import_capture_layer(str(deps_capture_file), do_undo=False)

    async def _insert_existing_mods(self, replacement_core, existing_mods, mod_file, mods_directory, dry_run):
        if not existing_mods:
            return

        # Reverse the order since replacement layers will be inserted at index 0
        for mod in reversed(existing_mods):
            if mod == mod_file:
                continue

            mod_path = mods_directory / mod.parent.stem / mod.name
            self._log_info(f"Add Sub-Layer to Project: {mod_path}")

            if not dry_run:
                replacement_core.import_replacement_layer(
                    str(mod_path),
                    use_existing_layer=True,
                    set_edit_target=False,
                    replace_existing=False,
                    sublayer_position=0,
                    do_undo=False,
                )

    async def _setup_existing_mod_project(
        self,
        replacement_core,
        mod_file,
        project_directory,
        dry_run,
        extract_rtxio_packages: bool = False,
        extract_rtxio_overwrite_existing: bool = False,
    ):
        self._log_info(f"Copy content of '{mod_file.parent}' to '{project_directory}'")

        project_mod_file = project_directory / mod_file.name

        if not dry_run:
            copytree(str(mod_file.parent), str(project_directory), dirs_exist_ok=True)
            if extract_rtxio_packages:
                extract_error = await self._extract_rtxio_packages(
                    project_directory,
                    dry_run,
                    overwrite_existing=extract_rtxio_overwrite_existing,
                    progress_start=60,
                    progress_end=70,
                )
                if extract_error:
                    raise RuntimeError(extract_error)
            project_mod_file.chmod(stat.S_IREAD | stat.S_IWRITE)
            replacement_core.import_replacement_layer(
                str(project_mod_file),
                use_existing_layer=True,
                set_edit_target=True,
                replace_existing=False,
                sublayer_position=0,
                do_undo=False,
            )

        return project_mod_file

    async def _extract_rtxio_packages(
        self,
        directory: Path,
        dry_run: bool,
        *,
        overwrite_existing: bool = False,
        progress_start: float | None = None,
        progress_end: float | None = None,
    ) -> str | None:
        rtxio_core = self._rtxio_core
        package_files = rtxio_core.find_rtxio_package_files(directory)
        if not package_files:
            return None

        self._log_info(f"Extract RTX IO packages in '{directory}'")
        if dry_run:
            return None

        def _forward_packaging_progress(current: int, total: int, _status: str):
            if progress_start is None or progress_end is None or total <= 0:
                return
            progress = progress_start + ((progress_end - progress_start) * (current / total))
            self._on_run_progress(progress)

        progress_sub = rtxio_core.subscribe_progress(_forward_packaging_progress)
        try:
            errors = await rtxio_core.extract_packages(directory, force_overwrite=overwrite_existing)
        finally:
            del progress_sub

        if not errors:
            return None
        return "\n".join(errors)

    async def _setup_new_mod_project(self, replacement_core, project_directory, dry_run):
        mod_file = project_directory / _constants.REMIX_MOD_FILE
        self._log_info(f"Create replacement layer: {mod_file}")

        if not dry_run:
            replacement_core.import_replacement_layer(
                str(mod_file),
                use_existing_layer=False,
                set_edit_target=True,
                replace_existing=False,
                sublayer_position=0,
                do_undo=False,
            )

        return mod_file

    async def _save_authoring_layer(self, mod_file, stage, dry_run):
        self._log_info(f"Save Active Edit Target to Project: {mod_file}")

        if dry_run or not stage:
            return

        _LayerUtils.save_authoring_layer_to_custom_data(stage)

    async def _save_project_layer(self, layer_manager, dry_run):
        self._log_info("Save the project file content")

        if dry_run:
            return

        layer_manager.save_layer_of_type(_LayerType.workfile)

    async def _check_symlinks_exist(self, model, project_directory, deps_directory, dry_run):
        """
        Check if the symlinks exist and are accessible to USD.
        """
        if dry_run:
            return
        timeout = 5  # seconds
        start_time = asyncio.get_event_loop().time()
        while True:
            validated_deps_symlink = _ProjectWizardSchema.is_deps_directory_valid(deps_directory)
            if validated_deps_symlink:
                return
            if (asyncio.get_event_loop().time() - start_time) > timeout:
                raise TimeoutError(f"Timed out waiting for symlink to appear for {deps_directory}")
            # make sure just created symlinks have time to be created
            await asyncio.sleep(0.1)
