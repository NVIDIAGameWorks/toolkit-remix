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

import asyncio
from asyncio import ensure_future
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

import carb
import lightspeed.trex.sidebar as sidebar
import omni.client
import omni.kit.app
import omni.kit.commands
import omni.kit.undo
import omni.kit.window.file
import omni.ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from omni.kit.viewport.menubar.lighting import actions as _viewport_lighting_actions
from omni.kit.viewport.menubar.lighting.menu_container import MenuContainer as _ViewportLightingMenuContainer
from pxr import Sdf, Tf
from lightspeed.common.constants import GlobalEventNames
from lightspeed.common.constants import LayoutFiles as _LayoutFiles
from lightspeed.common.constants import REMIX_CAPTURE_FOLDER as _REMIX_CAPTURE_FOLDER
from lightspeed.common.constants import REMIX_DEPENDENCIES_FOLDER as _REMIX_DEPENDENCIES_FOLDER
from lightspeed.common.constants import WindowNames as _WindowNames
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.capture.core.shared import Setup as _CaptureCoreSetup
from lightspeed.trex.contexts import get_instance as _trex_contexts_instance
from lightspeed.trex.contexts.setup import Contexts as _TrexContexts
from lightspeed.trex.hotkeys import TrexHotkeyEvent as _TrexHotkeyEvent
from lightspeed.trex.hotkeys import get_global_hotkey_manager as _get_global_hotkey_manager
from lightspeed.trex.menu.workfile import get_instance as _get_menu_workfile_instance
from lightspeed.trex.project_wizard.core import ProjectFileMetadataError as _ProjectFileMetadataError
from lightspeed.trex.project_wizard.core import ProjectWizardKeys as _ProjectWizardKeys
from lightspeed.trex.project_wizard.core import ProjectWizardSchema as _ProjectWizardSchema
from lightspeed.trex.project_wizard.window import WizardTypes as _WizardTypes
from lightspeed.trex.project_wizard.window import get_instance as _get_wizard_instance
from lightspeed.trex.replacement.core.shared import Setup as _ReplacementCoreSetup
from lightspeed.trex.stage.core.shared import Setup as _StageCoreSetup
from lightspeed.trex.stage.core.shared import UndoHistoryHeldError as _UndoHistoryHeldError
from lightspeed.trex.utils.widget import MessageDialogResult as _MessageDialogResult
from lightspeed.trex.utils.widget import TrexMessageDialog as _TrexMessageDialog
from lightspeed.trex.utils.widget import confirm_invalid_deps_rebuild as _confirm_invalid_deps_rebuild
from lightspeed.trex.utils.widget.quicklayout import load_layout
from lightspeed.trex.utils.widget.ingestcraft_loader import ensure_ingestcraft_loaded
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.flux.utils.common.symlink import should_confirm_link_path_replacement as _should_confirm_link_path_replacement
from omni.flux.utils.widget.resources import get_quicklayout_config as _get_quicklayout_config
from omni.kit.notification_manager import NotificationStatus as _NotificationStatus
from omni.kit.notification_manager import post_notification as _post_notification

_TREX_IGNORE_UNSAVED_STAGE_ON_EXIT = "/app/file/trexIgnoreUnsavedOnExit"
_DEFAULT_LAYOUT = "/app/trex/default_layout"


class Setup:
    """Wire StageCraft services, menu actions, hotkeys, and startup layout behavior."""

    _SWITCH_CAPTURE_COMMAND_NAME = "SwitchCaptureCommand"
    _DISABLE_STAGE_OPEN_LIGHTING_UNDO = False
    _LIGHTING_ADD_RIG_REFERENCE_ORIGINAL = None
    _LIGHTING_STAGE_OPEN_ORIGINAL = None

    def __init__(self) -> None:
        """Create StageCraft setup services, subscriptions, and startup layout guards."""
        self._default_attr = {
            "_sub_wizard_completed": None,
            "_stage_core_setup": None,
            "_capture_core_setup": None,
            "_replacement_core_setup": None,
            "_sub_import_capture_layer": None,
            "_sub_load_workfile": None,
            "_layer_manager": None,
            "_sub_menu_workfile_save": None,
            "_sub_menu_workfile_save_as": None,
            "_sub_menu_workfile_undo": None,
            "_sub_menu_workfile_redo": None,
            "_sub_menu_workfile_new_workfile": None,
            "_menu_workfile_instance": None,
            "_sub_key_undo": None,
            "_sub_key_redo": None,
            "_sub_key_save": None,
            "_sub_key_save_as": None,
            "_sub_key_unselect_all": None,
            "_sub_stage_event": None,
            "_context": None,
            "_capture_swap_undo_dialog_open": False,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)
        self._ingest_activation_task = None
        self._wizard_cancelled_subscription = None
        self._capture_validation_task = None
        self._workspace_layout_load = None
        self._deferred_tasks: set[asyncio.Task] = set()

        self._context_name = _TrexContexts.STAGE_CRAFT.value
        self._context = _trex_contexts_instance().get_usd_context(_TrexContexts.STAGE_CRAFT)
        self._layer_manager = _LayerManagerCore(context_name=_TrexContexts.STAGE_CRAFT.value)
        self._menu_workfile_instance = _get_menu_workfile_instance()
        self._stage_core_setup = _StageCoreSetup(self._context_name)
        self._capture_core_setup = _CaptureCoreSetup(self._context_name)
        self._replacement_core_setup = _ReplacementCoreSetup(self._context_name)

        event_manager = _get_event_manager_instance()
        self._sub_import_capture_layer = event_manager.subscribe_global_custom_event(
            GlobalEventNames.IMPORT_LAYER.value, self._on_import_layer
        )
        self._sub_load_workfile = event_manager.subscribe_global_custom_event(
            GlobalEventNames.LOAD_PROJECT_PATH.value, self._on_open_workfile
        )
        self.__sub_open_workspace = event_manager.subscribe_global_custom_event(
            GlobalEventNames.OPEN_WORKSPACE.value, self._on_open_workspace
        )

        hotkey_manager = _get_global_hotkey_manager()
        self._sub_key_undo = hotkey_manager.subscribe_hotkey_event(
            _TrexHotkeyEvent.CTRL_Z, self._on_undo, context=_TrexContexts.STAGE_CRAFT
        )
        self._sub_key_redo = hotkey_manager.subscribe_hotkey_event(
            _TrexHotkeyEvent.CTRL_Y, self._on_redo, context=_TrexContexts.STAGE_CRAFT
        )
        # save and save-as will trigger regardless of the current layout screen
        self._sub_key_save = hotkey_manager.subscribe_hotkey_event(_TrexHotkeyEvent.CTRL_S, self._on_save)
        self._sub_key_save_as = hotkey_manager.subscribe_hotkey_event(_TrexHotkeyEvent.CTRL_SHIFT_S, self._on_save_as)
        self._sub_key_unselect_all = hotkey_manager.subscribe_hotkey_event(_TrexHotkeyEvent.ESC, self._on_unselect_all)

        self._sub_menu_workfile_save = self._menu_workfile_instance.subscribe_save(self._on_save)
        self._sub_menu_workfile_save_as = self._menu_workfile_instance.subscribe_save_as(self._on_save_as)
        self._sub_menu_workfile_undo = self._menu_workfile_instance.subscribe_undo(self._on_undo)
        self._sub_menu_workfile_redo = self._menu_workfile_instance.subscribe_redo(self._on_redo)
        self._sub_menu_workfile_new_workfile = self._menu_workfile_instance.subscribe_create_new_workfile(
            self._on_new_workfile
        )
        self._sub_stage_event = [
            get_eventdispatcher().observe_event(
                event_name=self._context.stage_event_name(omni.usd.StageEventType.OPENED),
                on_event=lambda _: self.__own_deferred_task(asyncio.ensure_future(self._on_stage_opened_deferred())),
                observer_name="lightspeed.trex.control.stagecraft:Setup._on_stage_opened_deferred",
            ),
            get_eventdispatcher().observe_event(
                event_name=self._context.stage_event_name(omni.usd.StageEventType.CLOSING),
                on_event=lambda _: self.__own_deferred_task(
                    asyncio.ensure_future(self._update_modding_button_state_deferred())
                ),
                observer_name="lightspeed.trex.control.stagecraft:Setup._update_modding_button_state_deferred",
            ),
        ]
        self.__sub_sidebar_items = None
        self.__sub_ingestion_sidebar_item = None

        settings = carb.settings.get_settings()
        default_layout = settings.get(_DEFAULT_LAYOUT) or ""
        # Only force the Home Page layout on a genuine first launch. A stale startup Home layout request can otherwise
        # race with project opening and pull the user back to Home after the workspace is already active.
        if default_layout == "stagecraft" and not self.__has_open_project():
            self.__load_layout(_get_quicklayout_config(_LayoutFiles.HOME_PAGE))
        self.__install_light_rig_reference_validation_patch()
        self.__install_stage_open_lighting_undo_patch()

    def __own_deferred_task(self, task: asyncio.Task) -> asyncio.Task:
        self._deferred_tasks.add(task)
        task.add_done_callback(self._deferred_tasks.discard)
        return task

    def __load_layout(self, layout_file: str) -> asyncio.Task:
        return self.__own_deferred_task(load_layout(layout_file))

    def __load_workspace_layout(self) -> asyncio.Task:
        """Load the Modding tab, and keep the load while it runs so that a request to show the viewport waits for it."""
        load = self.__load_layout(_get_quicklayout_config(_LayoutFiles.WORKSPACE_PAGE))
        self._workspace_layout_load = load
        load.add_done_callback(self.__forget_workspace_layout_load)
        return load

    def __forget_workspace_layout_load(self, load: asyncio.Task):
        if self._workspace_layout_load is load:
            self._workspace_layout_load = None

    def __has_open_project(self) -> bool:
        """Whether the stage is a project file: the Modding tab needs one."""
        stage = self._context.get_stage()
        return bool(stage and not stage.GetRootLayer().anonymous)

    @classmethod
    def __install_light_rig_reference_validation_patch(cls):
        if cls._LIGHTING_ADD_RIG_REFERENCE_ORIGINAL is not None:
            return

        original = vars(_viewport_lighting_actions)["_add_rig_reference"]
        cls._LIGHTING_ADD_RIG_REFERENCE_ORIGINAL = original

        def _add_rig_reference_with_validation(light_rig_prim, rig_path: str):
            try:
                asset_layer = Sdf.Layer.FindOrOpen(rig_path)
            except Tf.ErrorException as exc:
                raise RuntimeError(f"Invalid light rig USD file: {rig_path}") from exc
            if not asset_layer:
                raise RuntimeError(f"Invalid light rig USD file: {rig_path}")
            return original(light_rig_prim, rig_path)

        vars(_viewport_lighting_actions)["_add_rig_reference"] = _add_rig_reference_with_validation

    @classmethod
    def __uninstall_light_rig_reference_validation_patch(cls):
        if cls._LIGHTING_ADD_RIG_REFERENCE_ORIGINAL is None:
            return

        vars(_viewport_lighting_actions)["_add_rig_reference"] = cls._LIGHTING_ADD_RIG_REFERENCE_ORIGINAL
        cls._LIGHTING_ADD_RIG_REFERENCE_ORIGINAL = None

    @classmethod
    def __install_stage_open_lighting_undo_patch(cls):
        if cls._LIGHTING_STAGE_OPEN_ORIGINAL is not None:
            return

        # Capture the original as a local so the closure below is immune to
        # ``__uninstall_stage_open_lighting_undo_patch`` setting the class
        # attribute back to ``None``. Event-stream subscriptions hold strong
        # references to this closure; if it dereferences the class attribute
        # at call time, an in-flight stage-open event firing after uninstall
        # crashes with ``TypeError: 'NoneType' object is not callable`` and
        # corrupts the lighting-menu state, which has been observed to
        # cascade into a GPU crash on the ImGui pixel-shader pass.
        original = _ViewportLightingMenuContainer._MenuContainer__on_stage_open  # noqa: SLF001
        cls._LIGHTING_STAGE_OPEN_ORIGINAL = original

        def _on_stage_open_with_undo_disabled(menu_container, menu_context, usd_context_name, usd_context, prev_mode):
            undo_scope = (
                omni.kit.undo.disabled()
                if cls._DISABLE_STAGE_OPEN_LIGHTING_UNDO and usd_context_name == _TrexContexts.STAGE_CRAFT.value
                else nullcontext()
            )
            with undo_scope:
                return original(menu_container, menu_context, usd_context_name, usd_context, prev_mode)

        _ViewportLightingMenuContainer._MenuContainer__on_stage_open = _on_stage_open_with_undo_disabled  # noqa: SLF001

    @classmethod
    def __uninstall_stage_open_lighting_undo_patch(cls):
        if cls._LIGHTING_STAGE_OPEN_ORIGINAL is None:
            return

        _ViewportLightingMenuContainer._MenuContainer__on_stage_open = cls._LIGHTING_STAGE_OPEN_ORIGINAL  # noqa: SLF001
        cls._LIGHTING_STAGE_OPEN_ORIGINAL = None

    @classmethod
    def __set_stage_open_lighting_undo_disabled(cls, value: bool):
        cls._DISABLE_STAGE_OPEN_LIGHTING_UNDO = value

    def __has_unsaved_project(self) -> bool:
        layer_capture = self._layer_manager.get_layer_of_type(_LayerType.capture)
        layer_replacement = self._layer_manager.get_layer_of_type(_LayerType.replacement)
        return bool(layer_capture and layer_replacement and self._context.has_pending_edit())

    async def __confirm_unsaved_project(self, action_text: str) -> bool:
        if not self.__has_unsaved_project():
            return True

        result = await _TrexMessageDialog.prompt_async(
            f"Do you want to save your changes before {action_text}?",
            title="Save Project?",
            ok_label="Save",
            middle_label="Save As",
            middle_2_label="Discard",
        )
        if result == _MessageDialogResult.MIDDLE_2:
            self._context.set_pending_edit(False)
            return True
        if result not in {_MessageDialogResult.OK, _MessageDialogResult.MIDDLE}:
            return False
        if await self.__save_project(save_as=result == _MessageDialogResult.MIDDLE):
            return True

        _TrexMessageDialog(
            message="An error occurred while saving the project.",
            disable_cancel_button=True,
        )
        return False

    async def __save_project(self, save_as: bool) -> bool:
        result = asyncio.get_running_loop().create_future()

        def on_save_done(success, error):
            if not result.done():
                result.set_result(bool(success and not error))

        if save_as:
            self._stage_core_setup.save_as(on_save_done=on_save_done)
        else:
            self._stage_core_setup.save(on_save_done=on_save_done)
        return await result

    def should_interrupt_shutdown(self) -> bool:
        """
        Implements `lightspeed.event.shutdown_base.InterrupterBase` protocol.

        Show a user prompt and decide whether to continue shutting down the app.

        Returns:
            True to interrupt shutdown, else False
        """
        ignore_unsaved_stage = carb.settings.get_settings().get(_TREX_IGNORE_UNSAVED_STAGE_ON_EXIT) or False
        return (
            (not ignore_unsaved_stage)
            and self._context
            and (self._context.can_close_stage() and self._context.has_pending_edit())
        )

    def interrupt_shutdown(self, shutdown_callback):
        """
        Implements `lightspeed.event.shutdown_base.InterrupterBase` protocol.

        Show a user prompt and decide whether to continue shutting down the app.
        """

        self.__own_deferred_task(ensure_future(self.__continue_shutdown(shutdown_callback)))

    async def __continue_shutdown(self, shutdown_callback):
        if not await self.__confirm_unsaved_project("closing app"):
            return
        self._context.set_pending_edit(False)
        shutdown_callback(self)

    def register_sidebar_items(self):
        self.__sub_sidebar_items = sidebar.register_items(
            [
                sidebar.ItemDescriptor(
                    name="Modding",
                    tooltip="Modding",
                    disabled_tooltip="Modding (Only available if a project is opened).",
                    group=sidebar.Groups.LAYOUTS,
                    mouse_released_fn=self.__open_layout,
                    sort_index=0,
                    enabled=False,
                )
            ]
        )
        self.__sub_ingestion_sidebar_item = sidebar.register_items(
            [
                sidebar.ItemDescriptor(
                    name="Ingestion",
                    tooltip="Asset Import/Ingestion",
                    group=sidebar.Groups.LAYOUTS,
                    mouse_released_fn=self.__open_ingest_layout,
                    sort_index=10,
                ),
            ]
        )
        self._update_modding_button_state()

    def _on_import_layer(self, layer_type: _LayerType, path: str, existing_file: bool = False):
        if layer_type == _LayerType.capture:
            capture_layer = self._capture_core_setup.get_layer()
            requested_capture_identifier = omni.client.normalize_url(path) if path else None
            current_capture_identifier = capture_layer.identifier if capture_layer else None
            if current_capture_identifier is None:
                self._capture_core_setup.import_capture_layer(path, do_undo=False)
            elif requested_capture_identifier != current_capture_identifier:
                omni.kit.commands.execute(
                    self._SWITCH_CAPTURE_COMMAND_NAME,
                    new_capture_path=path,
                    context_name=self._context_name,
                )
        elif layer_type == _LayerType.replacement:
            self._replacement_core_setup.import_replacement_layer(path, use_existing_layer=existing_file)
        self._update_modding_button_state()

    def _on_open_workfile(self, path: str, select_capture: bool = False) -> bool:
        """Validate and open a project after resolving any unsaved StageCraft edits.

        Args:
            path: Project layer path.
            select_capture: Whether to select a capture before opening the project.

        Returns:
            Whether the project-open request can proceed.
        """
        project_path = Path(path)

        try:
            valid = _ProjectWizardSchema.is_project_file_valid(
                project_path, {_ProjectWizardKeys.EXISTING_PROJECT.value: True}
            )
        except _ProjectFileMetadataError:
            self.__show_missing_metadata_dialog()
            return False
        except ValueError as exc:
            _TrexMessageDialog(
                message=str(exc),
                title="Invalid Selected Project",
                disable_cancel_button=True,
            )
            return False
        if not valid:
            self.__show_project_open_wizard(project_path, select_capture=select_capture)
            return False
        deps_directory = project_path.parent / _REMIX_DEPENDENCIES_FOLDER
        if not _ProjectWizardSchema.is_deps_directory_valid(deps_directory) and _should_confirm_link_path_replacement(
            deps_directory
        ):
            self.__own_deferred_task(
                ensure_future(self.__continue_open_workfile(project_path, select_capture, deps_directory))
            )
            return False
        if not _ProjectWizardSchema.are_project_symlinks_valid(project_path):
            self.__show_project_open_wizard(project_path, select_capture=select_capture)
            return False
        has_unsaved_project = self.__has_unsaved_project()
        self.__own_deferred_task(ensure_future(self.__continue_open_workfile(project_path, select_capture)))
        return not has_unsaved_project

    async def __continue_open_workfile(
        self, project_path: Path, select_capture: bool, invalid_deps_directory: Path | None = None
    ):
        if invalid_deps_directory:
            if await _confirm_invalid_deps_rebuild(invalid_deps_directory):
                self.__show_project_open_wizard(project_path, select_capture=select_capture)
            return
        if not await self.__confirm_unsaved_project("changing project"):
            return
        if select_capture:
            self.__show_project_open_wizard(project_path, select_capture=True)
        else:
            self.__open_stage_and_load_layout(project_path)

    def __open_stage_and_load_layout(self, project_path: Path):
        self.__set_stage_open_lighting_undo_disabled(True)
        omni.kit.window.file.open_stage(str(project_path))
        self.__load_workspace_layout()

    def _on_save_as(self, on_save_done: Callable[[bool, str], None] = None):
        self._stage_core_setup.save_as(on_save_done=on_save_done)

    def _on_save(self, on_save_done: Callable[[bool, str], None] = None):
        self._stage_core_setup.save(on_save_done=on_save_done)

    def _on_unselect_all(self):
        self._context.get_selection().clear_selected_prim_paths()

    def _show_capture_swap_undo_dialog(self):
        if self._capture_swap_undo_dialog_open:
            return

        self._capture_swap_undo_dialog_open = True

        def _close_dialog(undo_capture_change: bool = False):
            self._capture_swap_undo_dialog_open = False
            if undo_capture_change:
                self._undo_or_redo(self._stage_core_setup.undo)

        _TrexMessageDialog(
            message="Undoing this action will change the loaded capture.\n\nDo you want to load the previous capture?",
            title="Undo Capture Change",
            ok_label="Load Capture",
            cancel_label="Cancel",
            ok_handler=lambda: _close_dialog(undo_capture_change=True),
            cancel_handler=_close_dialog,
            on_window_closed_fn=_close_dialog,
        )

    def _on_undo(self):
        if self._capture_swap_undo_dialog_open:
            return
        if omni.kit.undo.can_undo():
            undo_stack = list(omni.kit.undo.get_undo_stack())
            if undo_stack and undo_stack[-1].name == self._SWITCH_CAPTURE_COMMAND_NAME:
                self._show_capture_swap_undo_dialog()
                return
        self._undo_or_redo(self._stage_core_setup.undo)

    def _on_redo(self):
        self._undo_or_redo(self._stage_core_setup.redo)

    @staticmethod
    def _undo_or_redo(action: Callable[[], int]) -> None:
        """Run the window's Undo or Redo, or say why it did nothing: a multi-step edit holds the undo history."""
        try:
            action()
        except _UndoHistoryHeldError as error:
            _post_notification(str(error), status=_NotificationStatus.WARNING)

    def _on_new_workfile(self):
        has_unsaved_project = self.__has_unsaved_project()
        self.__own_deferred_task(ensure_future(self.__continue_new_workfile()))
        return not has_unsaved_project

    async def __continue_new_workfile(self):
        if await self.__confirm_unsaved_project("unloading the current stage"):
            self.__create_stage_and_save_previous_identifier()

    def __create_stage_and_save_previous_identifier(self):
        self.__own_deferred_task(ensure_future(self._context.close_stage_async()))
        self.__load_layout(_get_quicklayout_config(_LayoutFiles.HOME_PAGE))

    def __open_layout(self, x, y, b, m):
        if b != 0:
            return
        self.__load_workspace_layout()

    def _on_open_workspace(self, layout: _LayoutFiles, context_name: str) -> asyncio.Task | None:
        """Show the open project's viewport: load the Modding tab, as the Modding button does, when no viewport shows.

        Args:
            layout: The layout to show; StageCraft shows the Modding tab's, `LayoutFiles.WORKSPACE_PAGE`.
            context_name: The USD context whose project should show; only StageCraft's has a Modding tab.

        Returns:
            The layout load to wait for, the pending one included; None for another layout or context, without a
            project, as the Modding button is disabled then, or when the viewport shows.
        """
        if layout != _LayoutFiles.WORKSPACE_PAGE or context_name != self._context_name or not self.__has_open_project():
            return None
        # The load shows the Viewport window before it lays out the tab: requests that come meanwhile wait for it too.
        # A finished load stays here until its done callback runs, so check it is still running.
        if self._workspace_layout_load and not self._workspace_layout_load.done():
            return self._workspace_layout_load
        # A layout load closes every window the layout does not show, an open dialog included, so load only when the
        # Viewport window is not open.
        viewport_window = omni.ui.Workspace.get_window(_WindowNames.VIEWPORT.value)
        if viewport_window and viewport_window.visible:
            return None
        return self.__load_workspace_layout()

    def __open_ingest_layout(self, x, y, b, m):
        if b != 0:
            return
        if self._ingest_activation_task and not self._ingest_activation_task.done():
            return
        self._ingest_activation_task = self.__own_deferred_task(ensure_future(self._open_ingest_layout_async()))

    @omni.usd.handle_exception
    async def _open_ingest_layout_async(self):
        """Load IngestCraft on demand before opening its layout."""
        try:
            if not await ensure_ingestcraft_loaded():
                _TrexMessageDialog(
                    message="IngestCraft did not become ready. Please try again and check the log for details.",
                    title="Unable to Open IngestCraft",
                    disable_cancel_button=True,
                )
                return
            self.__load_layout(_get_quicklayout_config(_LayoutFiles.INGESTCRAFT))
        finally:
            self._ingest_activation_task = None

    async def _on_stage_opened_deferred(self):
        """Validate a loaded project before refreshing StageCraft navigation."""
        self._capture_validation_task = asyncio.current_task()
        self._update_modding_button_state()
        try:
            await omni.kit.app.get_app().next_update_async()
            self.__set_stage_open_lighting_undo_disabled(False)
            await self._check_capture_on_open()
        finally:
            if self._capture_validation_task is asyncio.current_task():
                self._capture_validation_task = None
                self._update_modding_button_state()

    async def _update_modding_button_state_deferred(self):
        await omni.kit.app.get_app().next_update_async()
        self._update_modding_button_state()

    async def _check_capture_on_open(self):
        """Require a valid capture after the current project's assets finish loading."""
        stage = self._context.get_stage()
        if not stage or stage.GetRootLayer().anonymous:
            return
        while any(self._context.get_stage_loading_status()[1:]) or self._context.get_stage_streaming_status():
            await omni.kit.app.get_app().next_update_async()
            if self._context.get_stage() != stage:
                return
        project_layer = self._layer_manager.get_layer_of_type(_LayerType.workfile)
        if not project_layer or not project_layer.realPath:
            return
        while True:
            capture_layer = self._layer_manager.get_layer_of_type(_LayerType.capture)
            if not capture_layer:
                break
            # USD can retain a capture in memory after its file disappears.
            result, entry = await omni.client.stat_async(capture_layer.realPath or capture_layer.identifier)
            if self._context.get_stage() != stage:
                return
            if self._layer_manager.get_layer_of_type(_LayerType.capture) != capture_layer:
                continue
            if result not in {
                omni.client.Result.OK,
                omni.client.Result.ERROR_NOT_FOUND,
                omni.client.Result.ERROR_ACCESS_DENIED,
            }:
                choice = await _TrexMessageDialog.prompt_async(
                    message=f"The capture could not be checked: {result.name}.\nRetry after restoring access to the file.",
                    title="Unable to Validate Capture",
                    ok_label="Retry",
                    cancel_label="Close Project",
                )
                if self._context.get_stage() != stage:
                    return
                if choice != _MessageDialogResult.OK:
                    await self.__cancel_capture_repair(stage)
                    return
                continue
            if (
                result == omni.client.Result.OK
                and entry.flags & omni.client.ItemFlags.READABLE_FILE
                and entry.access & omni.client.AccessFlags.READ
            ):
                return
            break
        project_path = Path(project_layer.realPath)
        deps_directory = project_path.parent / _REMIX_DEPENDENCIES_FOLDER
        if not _ProjectWizardSchema.is_deps_directory_valid(deps_directory) and _should_confirm_link_path_replacement(
            deps_directory
        ):
            rebuild = await _confirm_invalid_deps_rebuild(deps_directory)
            if self._context.get_stage() != stage:
                return
            if not rebuild:
                await self.__cancel_capture_repair(stage)
                return
        carb.log_warn(
            "The project requires a valid capture. Select a capture to continue, or Cancel to close the project."
        )
        wizard = self.__show_project_open_wizard(project_path, select_capture=True, require_capture=True)
        self._wizard_cancelled_subscription = wizard.subscribe_wizard_cancelled(
            lambda: self.__own_deferred_task(ensure_future(self.__cancel_capture_repair(stage)))
        )

    async def __cancel_capture_repair(self, stage):
        if self._context.get_stage() != stage:
            return
        self._sub_wizard_completed = None
        self._wizard_cancelled_subscription = None
        success, error = await self._context.close_stage_async()
        if self._context.get_stage() is None:
            self.__load_layout(_get_quicklayout_config(_LayoutFiles.HOME_PAGE))
        elif self._context.get_stage() == stage:
            if not success:
                carb.log_warn(f"Unable to close the project after cancelling capture repair: {error}")
            # Release this attempt's frames before a recheck can ask for another close.
            self._capture_validation_task = self.__own_deferred_task(ensure_future(self._on_stage_opened_deferred()))

    @staticmethod
    def __find_project_capture(project_path: Path) -> Path | None:
        """Return the capture sublayer referenced by a project."""
        project_layer = Sdf.Layer.FindOrOpen(str(project_path))
        if not project_layer:
            return None
        for sublayer_path in project_layer.subLayerPaths:
            sublayer = Sdf.Layer.FindOrOpenRelativeToLayer(project_layer, sublayer_path)
            if sublayer and _CaptureCoreSetup.is_layer_a_capture_file(sublayer):
                return Path(sublayer.realPath or sublayer.identifier)
        return None

    def __show_project_open_wizard(
        self, project_path: Path, select_capture: bool = False, require_capture: bool = False
    ):
        """Show the project-open wizard with optional capture selection."""
        self._wizard_cancelled_subscription = None
        wizard = _get_wizard_instance(_WizardTypes.OPEN, self._context_name)
        payload = {_ProjectWizardKeys.PROJECT_FILE.value: project_path}
        if select_capture:
            deps_directory = project_path.parent / _REMIX_DEPENDENCIES_FOLDER
            if _ProjectWizardSchema.is_deps_directory_valid(deps_directory):
                remix_directory = deps_directory.resolve()
                payload[_ProjectWizardKeys.REMIX_DIRECTORY.value] = remix_directory
                capture_path = self.__find_project_capture(project_path)
                if capture_path:
                    payload[_ProjectWizardKeys.CAPTURE_FILE.value] = (
                        remix_directory / _REMIX_CAPTURE_FOLDER / capture_path.name
                    )
        wizard.set_payload(payload)
        wizard.show_capture_picker = select_capture
        if require_capture:
            wizard.create_wizard_window(flags=omni.ui.WINDOW_FLAGS_NO_CLOSE)
        self._sub_wizard_completed = wizard.subscribe_wizard_completed(self.__on_project_open_wizard_completed)
        wizard.show_project_wizard(reset_page=True)
        return wizard

    def __on_project_open_wizard_completed(self, payload=None):
        if payload and payload.get(_ProjectWizardKeys.CAPTURE_FILE.value):
            stage = self._context.get_stage()
            project_path = payload.get(_ProjectWizardKeys.PROJECT_FILE.value)
            if (
                stage
                and project_path
                and Path(stage.GetRootLayer().realPath).resolve() == Path(str(project_path)).resolve()
            ):
                self._capture_core_setup.refresh_capture()
        self.__load_workspace_layout()
        self._sub_wizard_completed = None
        self._wizard_cancelled_subscription = None

    def __show_missing_metadata_dialog(self):
        _TrexMessageDialog(
            message=(
                "This project was created without the required metadata. Please use the "
                "Open > Edit workflow in the Project Wizard to repair the project by picking "
                "MOD layers in the edit workflow and opening the newly edited project."
            ),
            title="Missing Project Metadata Detected",
            disable_cancel_button=True,
        )

    def _update_modding_button_state(self):
        if not self.__sub_sidebar_items:
            return
        self.__sub_sidebar_items.set_enabled(self.__has_open_project() and not self._capture_validation_task)

    def destroy(self):
        """Release StageCraft subscriptions, patches, and owned tasks."""
        self._wizard_cancelled_subscription = None
        self._capture_validation_task = None
        for task in tuple(self._deferred_tasks):
            task.cancel()
        self._deferred_tasks.clear()
        self._ingest_activation_task = None
        self._workspace_layout_load = None
        self.__set_stage_open_lighting_undo_disabled(False)
        self.__uninstall_light_rig_reference_validation_patch()
        self.__uninstall_stage_open_lighting_undo_patch()
        self.__sub_sidebar_items = None
        self.__sub_ingestion_sidebar_item = None
        self.__sub_open_workspace = None
        _reset_default_attrs(self)
