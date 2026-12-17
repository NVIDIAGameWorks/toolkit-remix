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
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import carb.input
import carb.settings
import omni.appwindow
import omni.kit.app
import omni.kit.widget.toolbar as _toolbar_module
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common.constants import GlobalEventNames
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.hydra.remix.core import REMIX_HYDRA_ENGINE_NAME
from lightspeed.hydra.remix.core import REMIX_RENDER_MODE
from lightspeed.hydra.remix.core import RemixSupport
from lightspeed.hydra.remix.core import is_remix_extern_ready
from lightspeed.hydra.remix.core.extern import RemixExtern
from lightspeed.trex.contexts.extension import get_instance as _get_context_manager
from lightspeed.trex.contexts.setup import Contexts as _TrexContext
from lightspeed.trex.viewports.shared.widget import create_instance as _create_viewport_instance
from lightspeed.trex.viewports.shared.widget import extension as _viewport_extension
from lightspeed.trex.viewports.shared.widget import setup_ui as _setup_ui
from lightspeed.trex.viewports.shared.widget import type_visibility as _type_visibility
from lightspeed.trex.viewports.shared.widget.tools import teleport as _teleport_tool
from omni.flux.utils.widget.resources import get_test_data as _get_test_data
from omni.kit import ui_test
from omni.kit.ui_test import Vec2
from omni.kit.ui_test.query import MenuRef
from omni.kit.widget.prompt import PromptManager as _PromptManager
from omni.ui.tests.test_base import OmniUiTest
from pxr import Usd, UsdGeom, UsdRender, UsdSkel

if TYPE_CHECKING:
    from lightspeed.trex.viewports.shared.widget.setup_ui import SetupUI as _ViewportSetupUI

WINDOW_HEIGHT = 1000
WINDOW_WIDTH = 1436

_PROJECT_FIXTURE_PATH = "usd/project_example/combined.usda"

_CONTEXT_NAME = "TestSharedViewportContextA"
_CONTEXT_2_NAME = "TestSharedViewportContextB"
_FRAMED_INSTANCE_PATH = "/RootNode/instances/inst_CED45075A077A49A_0"


class TestSharedViewportWidget(OmniUiTest):
    # Before running each test
    async def setUp(self):
        await super().setUp()
        usd_context_1 = self.__ensure_context(_CONTEXT_NAME)
        await usd_context_1.open_stage_async(_get_test_data(_PROJECT_FIXTURE_PATH))
        await self.__wait_stage_loading(usd_context_1)
        usd_context_2 = self.__ensure_context(_CONTEXT_2_NAME)
        await usd_context_2.open_stage_async(_get_test_data("usd/project_example/ingested_assets/source/cube.usda"))
        await self.__wait_stage_loading(usd_context_2)

    # After running each test
    async def tearDown(self):
        await self.release_hydra_engines_workaround(_CONTEXT_NAME)
        await self.release_hydra_engines_workaround(_CONTEXT_2_NAME)
        await super().tearDown()

    async def release_hydra_engines_workaround(self, usd_context_name: str = ""):
        # copied from omni/kit/widget/viewport/tests/test_ray_query.py
        await self.wait_n_updates(10)
        usd_context = omni.usd.get_context(usd_context_name)
        if usd_context:
            omni.usd.release_all_hydra_engines(usd_context)
        await self.wait_n_updates(10)

    def __ensure_context(self, usd_context_name: str):
        usd_context = omni.usd.get_context(usd_context_name)
        if not usd_context:
            usd_context = omni.usd.create_context(usd_context_name)
        return usd_context

    async def __setup_widget(
        self, width=WINDOW_WIDTH, height=WINDOW_HEIGHT, context_names=(_CONTEXT_NAME, _CONTEXT_2_NAME)
    ) -> (ui.Window, list["_ViewportSetupUI"]):
        window = ui.Window("TestSharedViewportUI", width=width, height=height)
        with window.frame:
            with omni.ui.HStack():
                print(f"[viewport setup] Creating {context_names[0]}", flush=True)
                widget1 = _create_viewport_instance(context_names[0])
                print(f"[viewport setup] Created {context_names[0]}; creating {context_names[1]}", flush=True)
                widget2 = _create_viewport_instance(context_names[1])

        print(f"[viewport setup] Created {context_names[1]}; showing {context_names[0]}", flush=True)
        widget1.show(True)
        print(f"[viewport setup] Shown {context_names[0]}; showing {context_names[1]}", flush=True)
        widget2.show(True)
        print(f"[viewport setup] Shown {context_names[1]}; waiting for viewport widgets", flush=True)
        await self.__wait_for_viewports(window.title, 2, [widget1, widget2])

        print("[viewport setup] Both viewport widgets found", flush=True)
        return window, [widget1, widget2]

    async def __setup_single_widget(self, width=WINDOW_WIDTH, height=WINDOW_HEIGHT) -> (ui.Window, "_ViewportSetupUI"):
        window = ui.Window("TestSharedViewportSingleUI", width=width, height=height)
        with window.frame:
            widget = _create_viewport_instance(_CONTEXT_NAME)

        widget.show(True)
        await self.__wait_for_viewports(window.title, 1, [widget])

        return window, widget

    async def __wait_stage_loading(self, usd_context, wait_frames: int = 2, timeout: int = 1000):
        maxloops = timeout
        while True:
            _, files_loaded, total_files = usd_context.get_stage_loading_status()
            if not files_loaded and not total_files:
                break
            await ui_test.wait_n_updates()
            maxloops -= 1
            if maxloops == 0:
                self.fail(f"Timed out waiting for stage loading in context {usd_context.get_name()!r}")

        usd_context.reset_renderer_accumulation()
        for _ in range(wait_frames):
            await ui_test.wait_n_updates()

    async def __wait_widget_stage_loading(self, widget):
        await self.__wait_stage_loading(widget.viewport_api.usd_context)

    async def __wait_for_viewports(self, window_title: str, count: int, widgets):
        viewports = []
        all_viewports = []
        for _ in range(60):
            viewports = ui_test.find_all(f"{window_title}//Frame/**/.identifier == 'viewport'")
            if len(viewports) == count:
                return
            all_viewports = ui_test.find_all("**/.identifier == 'viewport'")
            await ui_test.wait_n_updates()
        widget_details = []
        for widget in widgets:
            viewport_frame = widget.viewport_frame()
            viewport_api = widget.viewport_api
            widget_details.append(
                (
                    widget.viewport_id,
                    viewport_api.usd_context_name,
                    viewport_api.updates_enabled,
                    widget.viewport_layers.viewport_widget.visible,
                    viewport_frame.computed_width,
                    viewport_frame.computed_height,
                )
            )
        self.fail(
            f"Expected {count} viewports in {window_title!r}; found {len(viewports)} scoped, "
            f"{len(all_viewports)} total; widgets={widget_details!r}"
        )

    async def __destroy(self, window, widgets):
        for widget in widgets:
            widget.destroy()
        window.destroy()

    def __count_snap_toolbar_groups(self) -> int:
        toolbar = _toolbar_module.get_instance()
        groups = list(getattr(toolbar, "_toolbar_widget_groups", []))
        count = 0
        for _priority, widget_group in groups:
            widget_type = type(widget_group)
            widget_name = f"{widget_type.__module__}.{widget_type.__name__}".lower()
            if "snap" in widget_name:
                count += 1
        return count

    async def test_activate_project_after_startup_stage_has_render_product_and_native_remix_ready(self):
        """Open a project during viewport startup and verify real render-product and native readiness."""
        # Start from a real anonymous stage, as Kit does before a project replaces the startup scene.
        context = omni.usd.get_context(_CONTEXT_NAME)
        await context.new_stage_async()
        self.assertTrue(context.get_stage().GetRootLayer().anonymous)
        window = ui.Window("TestRemixProjectStartup", width=WINDOW_WIDTH, height=WINDOW_HEIGHT)
        with window.frame:
            widget = _create_viewport_instance(_CONTEXT_NAME)

        async def wait_for_activation():
            """Wait for the current stage's activation to finish without driving renderer initialization."""
            while True:
                task = widget._remix_renderer_activation_task
                if task is not None and task.done() and not task.cancelled():
                    task.result()
                    return
                await omni.kit.app.get_app().next_update_async()

        try:
            # Show the viewport and immediately open the committed project, without waiting for anonymous-stage
            # rendering or using a renderer-menu/minimize workaround.
            widget.show(True)
            self.assertIsNotNone(widget._remix_renderer_activation_task)
            self.assertFalse(widget._remix_renderer_activation_task.done())
            opened, error = await context.open_stage_async(_get_test_data(_PROJECT_FIXTURE_PATH))
            self.assertTrue(opened, error)
            await asyncio.wait_for(wait_for_activation(), timeout=60)

            # The replacement stage must own a real render product and keep Remix selected for this viewport.
            viewport_api = widget.viewport_api
            stage = context.get_stage()
            self.assertFalse(stage.GetRootLayer().anonymous)
            self.assertEqual(stage, viewport_api.stage)
            render_product = UsdRender.Product.Get(stage, viewport_api.render_product_path)
            self.assertTrue(render_product, f"No valid UsdRender.Product at {viewport_api.render_product_path}")
            self.assertEqual(REMIX_HYDRA_ENGINE_NAME, viewport_api.hydra_engine)
            self.assertEqual(REMIX_RENDER_MODE, viewport_api.render_mode)

            # Query the native DLL directly: cached support or configured renderer names alone cannot prove readiness.
            support, diagnostic = RemixExtern.check_support()
            self.assertEqual(RemixSupport.SUPPORTED, support, diagnostic)
            self.assertTrue(is_remix_extern_ready(), "The application did not initialize the Remix extern")
        finally:
            await self.__destroy(window, [widget])

    async def __open_show_by_type(self, display_widget):
        """Open the native Display submenu for a viewport."""
        display = MenuRef(display_widget.widget, display_widget.path)
        await display.click()
        await ui_test.human_delay()
        show_by_type = display.find_menu("Show By Type")
        self.assertIsNotNone(show_by_type)
        await ui_test.emulate_mouse_move(show_by_type.center)
        await ui_test.human_delay()
        return show_by_type

    async def test_show_by_type_first_click_persists_visibility_per_context(self):
        """Apply mesh and skeleton visibility from the native menu and restore saved choices."""
        settings = carb.settings.get_settings()
        mesh_path = "/Root/Toto"
        skeleton_path = "/Skeleton"
        stage_path = _get_test_data("usd/project_example/ingested_assets/source/cube.usda")
        context_names = ("TestShowByTypeA", "TestShowByTypeB")
        context_a, context_b = [self.__ensure_context(name) for name in context_names]
        preference_root = "/persistent/exts/lightspeed.trex.viewports.shared.widget/showByType"
        mesh_preference_a = f"{preference_root}/{context_names[0]}/Meshes"
        skeleton_preference_a = f"{preference_root}/{context_names[0]}/Skeletons"
        mesh_preference_b = f"{preference_root}/{context_names[1]}/Meshes"
        skeleton_preference_b = f"{preference_root}/{context_names[1]}/Skeletons"
        kinds = _type_visibility._scene_kinds()
        live_paths = [
            f"/app/viewport/usdcontext-{context}/scene/{kind}/visible" for context in context_names for kind in kinds
        ]
        saved_paths = [
            f"{preference_root}/{context}/{kind.capitalize()}" for context in context_names for kind in kinds
        ]
        previous_settings = {path: settings.get(path) for path in (*saved_paths, *live_paths)}

        def visibility(context, path=mesh_path):
            return UsdGeom.Imageable.Get(context.get_stage(), path).ComputeVisibility()

        window = None
        try:
            # Kit retains its stage-open filters between runs, so open the fixtures with all types shown.
            for path in live_paths:
                settings.set(path, True)
            # Both contexts start with a visible mesh. Add an authored-visible skeleton to the first stage.
            for context in (context_a, context_b):
                print(f"[show by type] Opening stage in {context.get_name()}", flush=True)
                success, error = await context.open_stage_async(stage_path)
                print(f"[show by type] Stage opened in {context.get_name()}", flush=True)
                self.assertTrue(success, error)
            stage = context_a.get_stage()
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                UsdSkel.Skeleton.Define(stage, skeleton_path).CreateVisibilityAttr(UsdGeom.Tokens.inherited)
            del stage
            self.assertEqual(visibility(context_b), UsdGeom.Tokens.inherited)

            # Start with no live visibility and no saved Skeletons choice for the first viewport.
            settings.set(mesh_preference_a, True)
            settings.destroy_item(skeleton_preference_a)
            settings.set(mesh_preference_b, False)
            settings.set(skeleton_preference_b, False)
            for path in live_paths:
                settings.destroy_item(path)
            print("[show by type] Creating viewport pair", flush=True)
            window, widgets = await self.__setup_widget(context_names=context_names)
            print("[show by type] Viewport pair ready", flush=True)
            self.assertEqual(visibility(context_a), UsdGeom.Tokens.inherited)
            self.assertEqual(visibility(context_a, skeleton_path), UsdGeom.Tokens.inherited)
            self.assertIsNone(settings.get(skeleton_preference_a))
            self.assertEqual(visibility(context_b), UsdGeom.Tokens.invisible)

            # Open Show By Type in the first viewport. Meshes and Skeletons both start checked.
            displays = ui_test.find_all(f"{window.title}//Frame/**/Menu[*].text=='Display'")
            self.assertEqual(len(displays), 2)
            print("[show by type] Opening menu 1", flush=True)
            show_by_type = await self.__open_show_by_type(displays[0])
            print("[show by type] Menu 1 opened", flush=True)
            mesh_rows = [
                row
                for row in show_by_type.find_all("**/")
                if isinstance(row.widget, ui.MenuItem) and row.widget.text == "Meshes"
            ]
            self.assertEqual(len(mesh_rows), 1)
            meshes = show_by_type.find_menu("Meshes")
            skeletons = show_by_type.find_menu("Skeletons")
            self.assertIsNotNone(meshes)
            self.assertIsNotNone(skeletons)
            self.assertTrue(meshes.widget.delegate.selected)
            self.assertTrue(skeletons.widget.delegate.selected)

            # The first click hides meshes and updates both the menu and saved preference.
            print("[show by type] Clicking Meshes", flush=True)
            await meshes.click()
            print("[show by type] Meshes click returned", flush=True)
            await ui_test.human_delay()
            self.assertFalse(meshes.widget.delegate.selected)
            self.assertIs(settings.get(mesh_preference_a), False)
            self.assertEqual(visibility(context_a), UsdGeom.Tokens.invisible)

            # One click also hides the initially visible skeleton and saves the unchecked state.
            print("[show by type] Clicking Skeletons", flush=True)
            await skeletons.click()
            print("[show by type] Skeletons click returned", flush=True)
            await ui_test.human_delay()
            self.assertFalse(skeletons.widget.delegate.selected)
            self.assertIs(settings.get(skeleton_preference_a), False)
            self.assertEqual(visibility(context_a, skeleton_path), UsdGeom.Tokens.invisible)

            # Showing meshes in the second viewport leaves the first viewport's meshes hidden.
            print("[show by type] Opening menu 2", flush=True)
            show_by_type = await self.__open_show_by_type(displays[1])
            print("[show by type] Menu 2 opened", flush=True)
            meshes = show_by_type.find_menu("Meshes")
            self.assertIsNotNone(meshes)
            self.assertFalse(meshes.widget.delegate.selected)
            print("[show by type] Clicking Meshes", flush=True)
            await meshes.click()
            print("[show by type] Meshes click returned", flush=True)
            await ui_test.human_delay()
            self.assertTrue(meshes.widget.delegate.selected)
            self.assertIs(settings.get(mesh_preference_b), True)
            self.assertIs(settings.get(mesh_preference_a), False)
            self.assertEqual(visibility(context_b), UsdGeom.Tokens.inherited)
            self.assertEqual(visibility(context_a), UsdGeom.Tokens.invisible)

            # Hide the viewport previews, then reopen both stages with opposite Meshes choices saved.
            for widget in widgets:
                print(f"[show by type] Hiding {widget.viewport_id}", flush=True)
                widget.show(False)
                print(f"[show by type] Hidden {widget.viewport_id}", flush=True)
            for context, expected in ((context_a, UsdGeom.Tokens.invisible), (context_b, UsdGeom.Tokens.inherited)):
                print(f"[show by type] Opening stage in {context.get_name()}", flush=True)
                success, error = await context.open_stage_async(stage_path)
                print(f"[show by type] Stage opened in {context.get_name()}", flush=True)
                self.assertTrue(success, error)
                self.assertEqual(visibility(context), expected)
        finally:
            if window is not None:
                print("[show by type] Destroying viewport pair", flush=True)
                await self.__destroy(window, widgets)
                print("[show by type] Viewport pair destroyed", flush=True)
            # Unsubscribe before restoring settings so the test bindings cannot rewrite them.
            for name in context_names:
                binding = _viewport_extension._VISIBILITY_BY_CONTEXT.pop(name, None)
                if binding is not None:
                    binding.destroy()
            for context in (context_a, context_b):
                print(f"[show by type] Closing {context.get_name()}", flush=True)
                await context.close_stage_async()
                print(f"[show by type] Closed {context.get_name()}; releasing Hydra engines", flush=True)
                omni.usd.release_all_hydra_engines(context)
                print(f"[show by type] Hydra engines released for {context.get_name()}", flush=True)
            for path, value in previous_settings.items():
                if value is None:
                    settings.destroy_item(path)
                else:
                    settings.set(path, value)

        print("[show by type] Cleanup and setting restoration finished", flush=True)
        self.assertEqual({path: settings.get(path) for path in previous_settings}, previous_settings)

    async def test_terminal_remix_failure_dialog_requests_quit_for_each_dismissal_path(self):
        """Request app exit for every user-visible way to dismiss a terminal Remix failure."""
        dialog_title = "RTX Remix Renderer failed to initialize"
        popup_setting = _setup_ui._SHOW_REMIX_SUPPORT_POPUP_SETTING
        settings = carb.settings.get_settings()
        original_popup_setting = settings.get(popup_setting)
        original_dialog_shown = _setup_ui._REMIX_FAILURE_DIALOG_SHOWN
        prompts = []
        windows = []
        wrapped_app = MagicMock(wraps=omni.kit.app.get_app())
        wrapped_app.post_quit = MagicMock()

        async def show_fresh_dialog():
            # The class setup keeps real committed stages open. Renderer failure depends on the host GPU, so
            # establish only that terminal state directly.
            _setup_ui._REMIX_FAILURE_DIALOG_SHOWN = False
            _setup_ui._show_remix_failure_dialog("RTX Remix Renderer is unavailable.")

            for _ in range(50):
                prompt = _PromptManager.query_prompt_by_title(dialog_title)
                window = ui.Workspace.get_window(dialog_title)
                visible_buttons = [
                    button
                    for button in ui_test.find_all(f"{dialog_title}//Frame/**/Button[*]")
                    if button.widget.visible
                ]
                if prompt is not None and window is not None and window.visible and visible_buttons:
                    break
                await ui_test.human_delay()
            else:
                self.fail("Terminal Remix failure dialog did not become visible")

            self.assertIsInstance(window, ui.Window)
            self.assertEqual(["Exit"], [button.widget.text for button in visible_buttons])
            prompts.append(prompt)
            windows.append(window)
            return prompt, window, visible_buttons[0]

        with patch.object(_setup_ui.omni.kit.app, "get_app", return_value=wrapped_app):
            try:
                settings.set(popup_setting, True)

                # A mouse user dismisses the first fresh dialog through its sole visible action.
                prompt, window, exit_button = await show_fresh_dialog()
                quit_requests = wrapped_app.post_quit.call_count
                await exit_button.click()
                await ui_test.human_delay()
                self.assertFalse(window.visible)
                self.assertEqual(quit_requests + 1, wrapped_app.post_quit.call_count)
                wrapped_app.post_quit.assert_called_with(0)
                prompt.destroy()
                window.destroy()
                await ui_test.human_delay(human_delay_speed=10)

                # A keyboard user focuses the next dialog and dismisses it with Escape.
                prompt, window, _ = await show_fresh_dialog()
                dialog = ui_test.find(dialog_title)
                self.assertIsNotNone(dialog)
                await dialog.focus()
                await ui_test.human_delay()
                quit_requests = wrapped_app.post_quit.call_count
                await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.ESCAPE)
                await ui_test.human_delay()
                self.assertFalse(window.visible)
                self.assertEqual(quit_requests + 1, wrapped_app.post_quit.call_count)
                wrapped_app.post_quit.assert_called_with(0)
                prompt.destroy()
                window.destroy()
                await ui_test.human_delay(human_delay_speed=10)

                # Closing the final fresh dialog through the real window exercises the native visibility callback.
                _, window, _ = await show_fresh_dialog()
                quit_requests = wrapped_app.post_quit.call_count
                window.visible = False
                await ui_test.human_delay()
                self.assertFalse(window.visible)
                self.assertEqual(quit_requests + 1, wrapped_app.post_quit.call_count)
                wrapped_app.post_quit.assert_called_with(0)
            finally:
                for prompt in prompts:
                    prompt.destroy()
                for prompt in list(_PromptManager._prompts):
                    if prompt._title == dialog_title:
                        prompt.destroy()
                for window in windows:
                    window.destroy()
                for window in list(ui.Workspace.get_windows()):
                    if window.title == dialog_title:
                        window.destroy()
                if original_popup_setting is None:
                    settings.destroy_item(popup_setting)
                else:
                    settings.set(popup_setting, original_popup_setting)
                _setup_ui._REMIX_FAILURE_DIALOG_SHOWN = original_dialog_shown
                await ui_test.human_delay(human_delay_speed=10)

    async def test_property_panel_splitter_enforces_minimum_width(self):
        window, widget = await self.__setup_single_widget(width=600)
        try:
            widget.toggle_viewport_property_panel(forced_value=True, value=True)
            await ui_test.wait_n_updates(4)

            splitter_width = widget._property_panel_frame_spacer.computed_width
            expected_panel_width = 240
            self.assertAlmostEqual(expected_panel_width, widget._property_panel_frame.computed_width, delta=1)

            requested_panel_width = 200
            requested_offset = ui.Pixel(widget._root_frame.computed_width - splitter_width - requested_panel_width)
            widget._on_property_viewport_splitter_change(requested_offset)
            await ui_test.wait_n_updates(4)

            expected_offset = widget._root_frame.computed_width - splitter_width - expected_panel_width
            self.assertAlmostEqual(expected_panel_width, widget._property_panel_frame.computed_width, delta=1)
            self.assertAlmostEqual(expected_offset, widget._splitter_property_viewport.offset_x.value, delta=1)
        finally:
            await self.__destroy(window, [widget])

    async def test_always_one_vp_enabled(self):
        """Test global viewport events that ensure only one viewport is active."""

        # setup
        _window, _widgets = await self.__setup_widget()  # Keep in memory during test
        try:
            self.assertTrue(len(_widgets) == 2)

            # make sure they were built
            viewports = ui_test.find_all(f"{_window.title}//Frame/**/.identifier == 'viewport'")
            self.assertTrue(len(viewports) == len(_widgets))

            # last created viewport should be enabled
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is True)

            # after clicking on viewport 1, it should be enabled
            await viewports[0].click()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is True)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)

            # after clicking on viewport 2, it should be enabled and True disabled
            await viewports[1].click()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is True)
        finally:
            await self.__destroy(_window, _widgets)

    async def test_deactivate_when_minimized(self):
        # setup
        carb.settings.get_settings().set("/app/renderer/skipWhileMinimized", True)
        _window, _widgets = await self.__setup_widget()  # Keep in memory during test
        app_window = omni.appwindow.get_default_app_window()
        minimize_event_payload = dict(app_window.get_event_key())
        viewports = ui_test.find_all(f"{_window.title}//Frame/**/.identifier == 'viewport'")
        try:
            # after clicking on viewport 1, it should be enabled
            await viewports[0].click()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is True)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)
            await self.__wait_widget_stage_loading(_widgets[0])

            # while minimized, viewports should pause
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": True},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)

            # while restoring, last active viewport should unpause
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": False},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is True)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)
            await self.__wait_widget_stage_loading(_widgets[0])

            # check that it will respect this preference and keep updating viewport 1
            carb.settings.get_settings().set("/app/renderer/skipWhileMinimized", False)
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": True},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is True)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)

            # while restoring, last active viewport should unpause
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": False},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is True)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)

            # after clicking on viewport 2, it should be enabled, and after minimizing and
            # restoring it should still be the one that is enabled.
            carb.settings.get_settings().set("/app/renderer/skipWhileMinimized", True)
            await viewports[1].click()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is True)
            await self.__wait_widget_stage_loading(_widgets[1])
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": True},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is False)
            get_eventdispatcher().dispatch_event(
                omni.appwindow.GLOBAL_EVENT_WINDOW_MINIMIZE_IMMEDIATE,
                payload={**minimize_event_payload, "isMinimized": False},
            )
            await ui_test.wait_n_updates()
            self.assertTrue(_widgets[0].viewport_api.updates_enabled is False)
            self.assertTrue(_widgets[1].viewport_api.updates_enabled is True)
        finally:
            await self.__destroy(_window, _widgets)

    async def test_mouse_wheel_zoom_changes_active_viewport_camera(self):
        # Build the real shared viewport widgets with real USD stages so the event delegate is connected as it is in
        # app.
        window, widgets = await self.__setup_widget()
        try:
            viewports = ui_test.find_all(f"{window.title}//Frame/**/.identifier == 'viewport'")
            self.assertEqual(len(widgets), len(viewports))

            # Click the first viewport to make it active, then snapshot its active camera transform before scrolling.
            await self.__wait_widget_stage_loading(widgets[0])
            await viewports[0].click()
            await ui_test.human_delay(human_delay_speed=2)
            viewport_api = widgets[0].viewport_api
            stage = omni.usd.get_context(viewport_api.usd_context_name).get_stage()
            camera_prim = stage.GetPrimAtPath(viewport_api.camera_path)
            self.assertTrue(camera_prim.IsValid())

            def camera_matrix() -> tuple[float, ...]:
                return tuple(
                    component
                    for row in UsdGeom.Xformable(camera_prim).GetLocalTransformation(viewport_api.time)
                    for component in row
                )

            initial_camera_matrix = camera_matrix()

            # Scroll over the viewport like a user would; the delegate should route this to the shared zoom operation.
            await ui_test.input.emulate_mouse_move(viewports[0].center)
            await ui_test.input.emulate_mouse_scroll(Vec2(0, -1200))

            # Wait for the viewport camera to settle after the discrete wheel event.
            for _ in range(60):
                if camera_matrix() != initial_camera_matrix:
                    break
                await ui_test.wait_n_updates()
            else:
                self.fail("Mouse-wheel zoom did not update the active viewport camera")
        finally:
            await self.__destroy(window, widgets)

    async def test_frame_prims_request_with_live_viewport_centers_camera_and_reports_framed(self):
        """Frame an instance through Focus in Viewport's event, and report that the viewport framed it."""
        # Build a real viewport on the project so a frame request reaches it as Stage Manager's Focus in Viewport does.
        window, widget = await self.__setup_single_widget()
        try:
            await self.__wait_widget_stage_loading(widget)
            viewport_api = widget.viewport_api
            stage = omni.usd.get_context(_CONTEXT_NAME).get_stage()
            instance = stage.GetPrimAtPath(_FRAMED_INSTANCE_PATH)
            self.assertTrue(instance.IsValid())
            bound_center = (
                UsdGeom.BBoxCache(viewport_api.time, [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
                .ComputeWorldBound(instance)
                .ComputeAlignedRange()
                .GetMidpoint()
            )

            def center_in_camera_space():
                camera = stage.GetPrimAtPath(viewport_api.camera_path)
                world_to_camera = UsdGeom.Xformable(camera).ComputeLocalToWorldTransform(viewport_api.time).GetInverse()
                return world_to_camera.Transform(bound_center)

            # The camera starts off the instance, so a centered view afterwards comes from the frame request.
            start = center_in_camera_space()
            self.assertGreater(abs(start[0]) + abs(start[1]), 1.0)

            # Ask for the instance through the global event that Focus in Viewport fires.
            framed = _get_event_manager_instance().call_global_custom_event(
                GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value, [_FRAMED_INSTANCE_PATH], _CONTEXT_NAME
            )

            # The viewport reports the frame, and its camera now looks straight at the instance's center.
            self.assertEqual([True], framed)
            center = center_in_camera_space()
            self.assertLess(center[2], 0.0)
            # The center's offset from the view axis, as the tangent of its angle, on both screen axes.
            self.assertLess(max(abs(center[0]), abs(center[1])) / -center[2], 1e-3)
        finally:
            await self.__destroy(window, [widget])

    async def test_mouse_wheel_does_not_zoom_while_regular_key_is_held(self):
        # Build a real viewport so keyboard and wheel events go through the same delegate wiring as a user session.
        window, widgets = await self.__setup_widget()
        keyboard = omni.appwindow.get_default_app_window().get_keyboard()
        input_provider = carb.input.acquire_input_provider()
        input_interface = carb.input.acquire_input_interface()
        key = carb.input.KeyboardInput.B
        key_is_down = False
        try:
            viewports = ui_test.find_all(f"{window.title}//Frame/**/.identifier == 'viewport'")
            self.assertEqual(len(widgets), len(viewports))

            # Activate the viewport and snapshot the camera before sending the key-held wheel event.
            await self.__wait_widget_stage_loading(widgets[0])
            await viewports[0].click()
            await ui_test.human_delay(human_delay_speed=2)
            viewport_api = widgets[0].viewport_api
            stage = omni.usd.get_context(viewport_api.usd_context_name).get_stage()
            camera_prim = stage.GetPrimAtPath(viewport_api.camera_path)
            self.assertTrue(camera_prim.IsValid())

            def camera_matrix() -> tuple[float, ...]:
                return tuple(
                    component
                    for row in UsdGeom.Xformable(camera_prim).GetLocalTransformation(viewport_api.time)
                    for component in row
                )

            initial_camera_matrix = camera_matrix()

            # Hold a normal key while scrolling; the delegate should treat this as a tool shortcut and ignore zoom.
            input_provider.buffer_keyboard_key_event(keyboard, carb.input.KeyboardEventType.KEY_PRESS, key, 0)
            key_is_down = True
            await ui_test.wait_n_updates()
            self.assertTrue(input_interface.get_keyboard_value(keyboard, key))
            await ui_test.input.emulate_mouse_move(viewports[0].center)
            await ui_test.input.emulate_mouse_scroll(Vec2(0, -1200))
            await ui_test.human_delay(human_delay_speed=4)
            self.assertEqual(initial_camera_matrix, camera_matrix())

            # Release the key and scroll again; zoom should be active once no regular key is held down.
            input_provider.buffer_keyboard_key_event(keyboard, carb.input.KeyboardEventType.KEY_RELEASE, key, 0)
            key_is_down = False
            await ui_test.wait_n_updates()
            await ui_test.input.emulate_mouse_scroll(Vec2(0, -1200))
            for _ in range(60):
                if camera_matrix() != initial_camera_matrix:
                    break
                await ui_test.wait_n_updates()
            else:
                self.fail("Mouse-wheel zoom did not resume after the held key was released")
        finally:
            if key_is_down:
                input_provider.buffer_keyboard_key_event(keyboard, carb.input.KeyboardEventType.KEY_RELEASE, key, 0)
                await ui_test.wait_n_updates()
            await self.__destroy(window, widgets)

    async def test_ctrl_t_triggers_teleport_picker_in_active_viewport(self):
        window, widget = await self.__setup_single_widget()
        context_manager = _get_context_manager()
        context_manager.get_usd_context(_TrexContext.STAGE_CRAFT)
        original_context = context_manager.get_current_context()
        original_request_query = _teleport_tool.viewport_api_request_query_hdremix
        requested_queries = []
        picked_position = (13.0, 17.0, 19.0)
        selected_prim_path = "/RootNode/meshes/mesh_BAC90CAA733B0859"

        try:
            viewports = ui_test.find_all(f"{window.title}//Frame/**/.identifier == 'viewport'")
            self.assertEqual(1, len(viewports))

            await self.__wait_widget_stage_loading(widget)
            await viewports[0].click()
            await ui_test.input.emulate_mouse_move(viewports[0].center)
            await ui_test.human_delay(human_delay_speed=2)
            self.assertTrue(widget.is_active())

            viewport_api = widget.viewport_api
            stage = viewport_api.stage
            selected_prim = stage.GetPrimAtPath(selected_prim_path)
            self.assertTrue(selected_prim.IsValid())

            def fake_request_query_hdremix(_pixel, callback, request_query_type):
                requested_queries.append(request_query_type)
                callback(selected_prim_path, picked_position, (0, 0))

            viewport_api.usd_context.get_selection().set_selected_prim_paths([selected_prim_path], True)
            self.assertEqual([selected_prim_path], viewport_api.usd_context.get_selection().get_selected_prim_paths())

            # Ctrl+T belongs to the active viewport. The hotkey should keep working even if another Trex pane last
            # set the app-level context.
            context_manager.set_current_context(_TrexContext.TEXTURE_CRAFT)
            _teleport_tool.viewport_api_request_query_hdremix = fake_request_query_hdremix

            await ui_test.emulate_keyboard_press(carb.input.KeyboardInput.T, carb.input.KEYBOARD_MODIFIER_FLAG_CONTROL)
            await ui_test.human_delay(human_delay_speed=4)

            self.assertEqual(
                [_teleport_tool.RemixRequestQueryType.PATH_AND_WORLDPOS],
                requested_queries,
                "Ctrl+T did not trigger exactly the active viewport teleport picker",
            )
        finally:
            _teleport_tool.viewport_api_request_query_hdremix = original_request_query
            context_manager.set_current_context(original_context)
            await self.__destroy(window, [widget])

    async def test_snap_ui_available_by_default(self):
        _window, _widgets = await self.__setup_widget()  # Keep in memory during test
        settings = carb.settings.get_settings()
        try:
            self.assertFalse(settings.get("/exts/omni.kit.widget.toolbar/legacySnapButton/enabled"))
            self.assertFalse(settings.get("/exts/omni.kit.manipulator.prim.core/tools/enabled"))
            self.assertEqual(self.__count_snap_toolbar_groups(), 1)
        finally:
            await self.__destroy(_window, _widgets)
