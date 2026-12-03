"""
* SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import lightspeed.trex.viewports.shared.widget.extension as _extension
import lightspeed.trex.viewports.shared.widget.setup_ui as _setup_ui
import omni.kit.test
from lightspeed.common.constants import GlobalEventNames
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.hydra.remix.core import RemixSupport as _RemixSupport

_ENSURE_EDITABLE = "lightspeed.trex.viewports.shared.widget.setup_ui._ensure_editable_camera"
_FRAME_SELECTION = "lightspeed.trex.viewports.shared.widget.setup_ui._frame_viewport_selection"


class TestSetupUIGameCameraBoundary(omni.kit.test.AsyncTestCase):
    async def test_mouse_press_focuses_viewport_without_redirecting_game_camera(self):
        """Clicking into a viewport should not leave the game camera unless the camera is being moved."""
        setup_ui = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup_ui._viewport_layers = SimpleNamespace(viewport_api=MagicMock())
        setup_ui.set_active = MagicMock()

        with patch(_ENSURE_EDITABLE) as mock_ensure_editable:
            setup_ui._on_viewport_frame_mouse_pressed(0.0, 0.0, 0, 0)

        mock_ensure_editable.assert_not_called()
        setup_ui.set_active.assert_called_once_with(True)

    async def test_frame_selection_redirects_game_camera_before_framing(self):
        """Frame/focus commands still switch away from the game camera before mutating the view."""
        viewport_api = MagicMock()
        setup_ui = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup_ui._viewport_layers = SimpleNamespace(viewport_api=viewport_api)

        with (
            patch(_ENSURE_EDITABLE, return_value=True) as mock_ensure_editable,
            patch(_FRAME_SELECTION, return_value=True) as mock_frame_selection,
        ):
            framed = setup_ui.frame_viewport_selection()

        mock_ensure_editable.assert_called_once_with(viewport_api, "Frame/focus")
        mock_frame_selection.assert_called_once_with(viewport_api=viewport_api)
        self.assertIs(True, framed)

    async def test_frame_selection_cancels_when_game_camera_redirect_fails(self):
        """Frame/focus commands should not mutate the read-only game camera if redirect fails."""
        viewport_api = MagicMock()
        setup_ui = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup_ui._viewport_layers = SimpleNamespace(viewport_api=viewport_api)

        with (
            patch(_ENSURE_EDITABLE, return_value=False) as mock_ensure_editable,
            patch(_FRAME_SELECTION) as mock_frame_selection,
        ):
            framed = setup_ui.frame_viewport_selection()

        mock_ensure_editable.assert_called_once_with(viewport_api, "Frame/focus")
        mock_frame_selection.assert_not_called()
        self.assertIs(False, framed)


class _DestroyedViewport:
    destroyed = True


class _LiveViewport:
    destroyed = False

    def __init__(self, context_name: str = ""):
        self.context_name = context_name


def _create_renderer_readiness_fixture(stage):
    """Create independent viewport and settings fixtures for renderer readiness tests."""
    setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
    setup.viewport_id = "Viewport0"
    viewport_api = SimpleNamespace(
        id="Viewport0",
        usd_context_name="",
        hydra_engine="pxr",
        render_mode="HdRemixRendererPlugin",
        render_product_path="/Render/Product",
        camera_path="/OmniverseKit_Persp",
        frame_info={"viewport_handle": 1},
        stage=stage,
        set_hd_engine=MagicMock(return_value="pxr"),
    )
    setup._viewport_layers = SimpleNamespace(viewport_api=viewport_api)
    settings = MagicMock()
    settings.get_as_int.side_effect = {
        setup._REMIX_VIEWPORT_STABLE_FRAMES_SETTING: 10,
        setup._REMIX_VIEWPORT_STABLE_TIMEOUT_FRAMES_SETTING: 240,
        setup._REMIX_POST_STABLE_DWELL_FRAMES_SETTING: 1,
        setup._REMIX_TIMEOUT_FRAMES_SETTING: 500,
    }.get
    return setup, viewport_api, settings


class TestSetupUI(omni.kit.test.AsyncTestCase):
    """Unit coverage for renderer-startup helpers; full viewport/widget interaction stays in E2E tests."""

    async def test_type_visibility_preference_root_distinguishes_context_names(self):
        """Keep saved choices separate while preserving the existing StageCraft and IngestCraft keys."""
        # Arrange
        root = "/persistent/exts/lightspeed.trex.viewports.shared.widget/showByType"
        expected_paths = {
            "": f"{root}/default",
            "default": f"{root}/default/named",
            "default/named": f"{root}/default%2Fnamed",
            "ingestcraft": f"{root}/ingestcraft",
        }

        # Act
        paths = {context: _setup_ui._type_visibility_preference_root(context) for context in expected_paths}

        # Assert
        self.assertEqual(paths, expected_paths)

    async def setUp(self):
        super().setUp()
        self._original_viewport_manager = dict(_extension._VIEWPORT_MANAGER_INSTANCE)
        _extension._VIEWPORT_MANAGER_INSTANCE.clear()
        _setup_ui._REMIX_FAILURE_DIALOG_SHOWN = False

    async def tearDown(self):
        _setup_ui._REMIX_FAILURE_DIALOG_SHOWN = False
        _extension._VIEWPORT_MANAGER_INSTANCE.clear()
        _extension._VIEWPORT_MANAGER_INSTANCE.update(self._original_viewport_manager)
        super().tearDown()

    async def test_show_remix_failure_dialog_when_enabled_configures_exit_callbacks(self):
        """The enabled terminal dialog should configure every dismissal path to exit."""
        # Arrange
        settings = MagicMock()
        settings.get_as_bool.return_value = True

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(_setup_ui, "_TrexMessageDialog") as mock_dialog,
        ):
            # Act
            shown = _setup_ui._show_remix_failure_dialog("Driver unsupported")

        # Assert
        dialog_kwargs = mock_dialog.call_args.kwargs
        self.assertTrue(shown)
        self.assertEqual("RTX Remix Renderer failed to initialize", dialog_kwargs["title"])
        self.assertEqual("Driver unsupported", dialog_kwargs["message"])
        self.assertEqual("Exit", dialog_kwargs["ok_label"])
        self.assertEqual("", dialog_kwargs["cancel_label"])
        self.assertIs(dialog_kwargs["cancel_handler"], dialog_kwargs["ok_handler"])
        self.assertIs(dialog_kwargs["on_window_closed_fn"], dialog_kwargs["ok_handler"])

    async def test_show_remix_failure_dialog_is_suppressed_when_setting_is_disabled(self):
        # Arrange
        settings = MagicMock()
        settings.get_as_bool.return_value = False

        with (
            patch("lightspeed.trex.viewports.shared.widget.setup_ui.carb.settings.get_settings", return_value=settings),
            patch("lightspeed.trex.viewports.shared.widget.setup_ui._TrexMessageDialog") as mock_dialog,
        ):
            # Act
            shown = _setup_ui._show_remix_failure_dialog("Driver unsupported")

        # Assert
        self.assertFalse(shown)
        mock_dialog.assert_not_called()

    async def test_show_remix_failure_dialog_is_suppressed_when_dialog_was_already_shown(self):
        """Only one terminal startup dialog should be created per process."""
        # Arrange
        _setup_ui._REMIX_FAILURE_DIALOG_SHOWN = True

        with patch.object(_setup_ui, "_TrexMessageDialog") as mock_dialog:
            # Act
            shown = _setup_ui._show_remix_failure_dialog("Driver unsupported")

        # Assert
        self.assertFalse(shown)
        mock_dialog.assert_not_called()

    async def test_retry_remix_support_shows_dialog_when_retry_still_fails(self):
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"

        with (
            patch(
                "lightspeed.trex.viewports.shared.widget.setup_ui._is_remix_supported",
                side_effect=[
                    (_RemixSupport.NOT_SUPPORTED, "Remix initialization timeout"),
                    (_RemixSupport.NOT_SUPPORTED, "Driver unsupported"),
                ],
            ),
            patch(
                "lightspeed.trex.viewports.shared.widget.setup_ui._retry_remix_support_async",
                new=AsyncMock(return_value=15),
            ) as mock_retry,
            patch.object(_setup_ui, "is_remix_timeout", return_value=False),
            patch("lightspeed.trex.viewports.shared.widget.setup_ui._show_remix_failure_dialog") as mock_dialog,
        ):
            # Act
            await setup._retry_remix_support_after_renderer_activation("stage-opened")

        # Assert
        mock_retry.assert_awaited_once()
        mock_dialog.assert_called_once_with("Driver unsupported")

    async def test_activate_remix_viewport_renderer_when_request_is_accepted_returns_true(self):
        """An accepted renderer activation request should report success."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        viewport_api = MagicMock()
        viewport_api.set_hd_engine.return_value = "pxr"
        setup._viewport_layers = SimpleNamespace(viewport_api=viewport_api)

        with patch.object(_setup_ui.SetupUI, "_should_activate_remix_renderer", return_value=True):
            # Act
            request_accepted = setup._activate_remix_viewport_renderer("stage-opened-stable")

        # Assert
        self.assertTrue(request_accepted)
        viewport_api.set_hd_engine.assert_called_once_with("pxr", "HdRemixRendererPlugin")

    async def test_activate_remix_viewport_renderer_without_set_hd_engine_assigns_renderer_properties(self):
        """A legacy viewport API should accept activation through renderer property assignment."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        viewport_api = SimpleNamespace(hydra_engine="Storm", render_mode="StormRenderer")
        setup._viewport_layers = SimpleNamespace(viewport_api=viewport_api)

        with patch.object(_setup_ui.SetupUI, "_should_activate_remix_renderer", return_value=True):
            # Act
            request_accepted = setup._activate_remix_viewport_renderer("stage-opened-stable")

        # Assert
        self.assertTrue(request_accepted)
        self.assertEqual("pxr", viewport_api.hydra_engine)
        self.assertEqual("HdRemixRendererPlugin", viewport_api.render_mode)

    async def test_activate_remix_viewport_renderer_does_not_show_dialog_when_activation_fails(self):
        """The async activation flow should classify renderer activation failures."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        viewport_api = MagicMock()
        viewport_api.set_hd_engine.side_effect = RuntimeError("activation failed")
        setup._viewport_layers = MagicMock(viewport_api=viewport_api)

        with (
            patch.object(_setup_ui.SetupUI, "_should_activate_remix_renderer", return_value=True),
            patch("lightspeed.trex.viewports.shared.widget.setup_ui._show_remix_failure_dialog") as mock_dialog,
        ):
            # Act
            activated = setup._activate_remix_viewport_renderer("stage-opened-stable")

        # Assert
        self.assertFalse(activated)
        mock_dialog.assert_not_called()

    async def test_activate_remix_viewport_renderer_when_request_is_rejected_returns_false(self):
        """A rejected renderer activation request should report failure."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        viewport_api = MagicMock()
        viewport_api.set_hd_engine.return_value = "rtx"
        setup._viewport_layers = MagicMock(viewport_api=viewport_api)

        with patch.object(_setup_ui.SetupUI, "_should_activate_remix_renderer", return_value=True):
            # Act
            activated = setup._activate_remix_viewport_renderer("stage-opened-stable")

        # Assert
        self.assertFalse(activated)
        viewport_api.set_hd_engine.assert_called_once_with("pxr", "HdRemixRendererPlugin")

    async def test_wait_for_stable_viewport_when_ready_signature_keeps_changing_returns_none(self):
        """A ready viewport whose signature keeps changing should not report stability."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        settings = MagicMock()
        settings.get_as_int.side_effect = [2, 2]
        signatures = [
            ("viewport-a",) * 7 + (True, "stage-a"),
            ("viewport-b",) * 7 + (True, "stage-b"),
        ]

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
            patch.object(setup, "_viewport_signature", side_effect=signatures),
            patch.object(_setup_ui.carb, "log_warn") as mock_log_warn,
        ):
            mock_app.return_value.next_update_async = AsyncMock()

            # Act
            stable_signature = await setup._wait_for_stable_viewport()

        # Assert
        self.assertEqual(2, mock_app.return_value.next_update_async.await_count)
        self.assertIn("Viewport did not stabilize", mock_log_warn.call_args.args[0])
        self.assertIsNone(stable_signature)

    async def test_is_remix_viewport_renderer_selected_does_not_require_render_product(self):
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        viewport_api = MagicMock()
        viewport_api.hydra_engine = "pxr"
        viewport_api.render_mode = "HdRemixRendererPlugin"
        viewport_api.render_product_path = "/Render/Product"
        viewport_api.stage.GetPrimAtPath.return_value = None

        # Act
        renderer_selected = setup._is_remix_viewport_renderer_selected(viewport_api)

        # Assert
        self.assertTrue(renderer_selected)

    async def test_apply_remix_renderer_settings_skips_settings_that_are_already_current(self):
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        settings = MagicMock()
        settings.get.side_effect = {
            "/renderer/enabled": "pxr",
            "/renderer/active": "pxr",
            "/pxr/rendermode": "HdRemixRendererPlugin",
            "/pxr/renderers": "HdRemixRendererPlugin:Remix",
        }.get

        with patch(
            "lightspeed.trex.viewports.shared.widget.setup_ui.carb.settings.get_settings", return_value=settings
        ):
            # Act
            setup._apply_remix_renderer_settings()

        # Assert
        settings.set.assert_not_called()

    async def test_apply_remix_renderer_settings_sets_missing_values(self):
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        settings = MagicMock()
        settings.get.side_effect = {
            "/renderer/enabled": "Storm",
            "/renderer/active": "Storm",
            "/pxr/rendermode": "StormRenderer",
            "/pxr/renderers": "",
        }.get

        with patch(
            "lightspeed.trex.viewports.shared.widget.setup_ui.carb.settings.get_settings", return_value=settings
        ):
            # Act
            setup._apply_remix_renderer_settings()

        # Assert
        self.assertEqual(
            [
                call("/renderer/enabled", "pxr"),
                call("/renderer/active", "pxr"),
                call("/pxr/rendermode", "HdRemixRendererPlugin"),
                call("/pxr/renderers", "HdRemixRendererPlugin:Remix"),
            ],
            settings.set.call_args_list,
        )

    async def test_get_instance_discards_destroyed_viewport(self):
        # Arrange
        _extension._VIEWPORT_MANAGER_INSTANCE[""] = _DestroyedViewport()

        # Act
        viewport = _extension.get_instance("")

        # Assert
        self.assertIsNone(viewport)
        self.assertNotIn("", _extension._VIEWPORT_MANAGER_INSTANCE)

    async def test_create_instance_returns_existing_live_viewport_for_existing_context(self):
        # Arrange
        existing_viewport = _LiveViewport()
        _extension._VIEWPORT_MANAGER_INSTANCE[""] = existing_viewport

        with patch.object(_extension, "_ViewportSetupUI") as setup_ui_mock:
            # Act
            viewport = _extension.create_instance("")

        # Assert
        self.assertIs(existing_viewport, viewport)
        self.assertIs(existing_viewport, _extension.get_instance(""))
        setup_ui_mock.assert_not_called()

    async def test_frame_prims_request_routes_to_viewport_for_requested_context(self):
        # Arrange
        viewport = MagicMock(destroyed=False, window_visible=True)
        viewport.frame_viewport_selection.return_value = False
        _extension._VIEWPORT_MANAGER_INSTANCE["texturecraft"] = viewport
        paths = ["/World/A", "/World/B"]

        # Act
        framed = _get_event_manager_instance().call_global_custom_event(
            GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value,
            paths,
            "texturecraft",
        )

        # Assert
        viewport.frame_viewport_selection.assert_called_once_with(paths)
        self.assertEqual([False], framed)

    async def test_frame_prims_request_without_a_shown_viewport_answers_none(self):
        """Answer None, and leave the camera alone, when no viewport of the context is on screen."""
        hidden_viewport = MagicMock(window_visible=False)
        for title, viewport in (("no viewport", None), ("hidden viewport", hidden_viewport)):
            with self.subTest(title=title):
                # Arrange
                extension = _extension.TrexViewportSharedExtension()

                with patch.object(_extension, "get_instance", return_value=viewport) as mock_get_instance:
                    # Act
                    framed = extension._on_frame_prims_requested(["/World/A"], "texturecraft")

                # Assert
                mock_get_instance.assert_called_once_with("texturecraft")
                self.assertIsNone(framed)
                hidden_viewport.frame_viewport_selection.assert_not_called()

    async def test_activate_remix_renderer_async_uses_setting_not_test_mode(self):
        """Renderer activation should honor its setting outside the test-mode shortcut."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport1"
        setup._viewport_layers = SimpleNamespace(viewport_api=MagicMock())
        settings = MagicMock()
        settings.get.return_value = True
        settings.get_as_int.return_value = 1

        with (
            patch("lightspeed.trex.viewports.shared.widget.setup_ui.carb.settings.get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings"),
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock(return_value=("ready",) * 9)),
            patch.object(setup, "_viewport_signature_ready", return_value=True),
            patch.object(setup, "_activate_remix_viewport_renderer", return_value=True),
            patch.object(setup, "_is_remix_viewport_renderer_selected", return_value=True),
            patch.object(setup, "_viewport_signature", return_value=("ready",) * 9),
            patch.object(setup, "_retry_remix_support_after_renderer_activation", new=AsyncMock()) as mock_retry,
            patch("lightspeed.trex.viewports.shared.widget.setup_ui.omni.kit.app.get_app") as mock_app,
        ):
            mock_app.return_value.next_update_async = AsyncMock()
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        mock_app.return_value.next_update_async.assert_awaited_once()
        mock_retry.assert_awaited_once_with("stage-opened")

    async def test_activate_remix_renderer_async_retries_supported_unstable_viewport_once_and_recovers(self):
        """A supported viewport should get one automatic stabilization retry."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        setup._viewport_layers = SimpleNamespace(viewport_api=MagicMock())
        settings = MagicMock()
        settings.get_as_int.return_value = 1
        ready_signature = ("ready",) * 9

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings") as mock_apply_settings,
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(
                setup, "_wait_for_stable_viewport", new=AsyncMock(side_effect=[None, ready_signature])
            ) as mock_wait,
            patch.object(setup, "_viewport_signature_ready", side_effect=[False, True]),
            patch.object(setup, "_activate_remix_viewport_renderer", return_value=True) as mock_activate,
            patch.object(setup, "_is_remix_viewport_renderer_selected", return_value=True),
            patch.object(setup, "_viewport_signature", return_value=ready_signature),
            patch.object(
                setup, "_retry_remix_support_after_renderer_activation", new=AsyncMock()
            ) as mock_support_after_activation,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.SUPPORTED, "")),
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
            patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
        ):
            mock_app.return_value.next_update_async = AsyncMock()
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        self.assertEqual(2, mock_apply_settings.call_count)
        self.assertEqual(2, mock_wait.await_count)
        mock_activate.assert_called_once_with("stage-opened-automatic-retry-stable")
        mock_support_after_activation.assert_awaited_once_with("stage-opened-automatic-retry")
        mock_dialog.assert_not_called()

    async def test_activate_remix_renderer_async_retries_supported_activation_failure_once_and_recovers(self):
        """A supported renderer activation failure should receive one automatic retry."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        setup._viewport_layers = SimpleNamespace(viewport_api=MagicMock())
        settings = MagicMock()
        settings.get_as_int.return_value = 1
        ready_signature = ("ready",) * 9

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings"),
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock(return_value=ready_signature)) as mock_wait,
            patch.object(setup, "_viewport_signature_ready", return_value=True),
            patch.object(setup, "_activate_remix_viewport_renderer", side_effect=[False, True]) as mock_activate,
            patch.object(setup, "_is_remix_viewport_renderer_selected", return_value=True),
            patch.object(setup, "_viewport_signature", return_value=ready_signature),
            patch.object(
                setup, "_retry_remix_support_after_renderer_activation", new=AsyncMock()
            ) as mock_support_after_activation,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.SUPPORTED, "")),
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
            patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
        ):
            mock_app.return_value.next_update_async = AsyncMock()
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        self.assertEqual(2, mock_wait.await_count)
        self.assertEqual(
            [call("stage-opened-stable"), call("stage-opened-automatic-retry-stable")],
            mock_activate.call_args_list,
        )
        mock_support_after_activation.assert_awaited_once_with("stage-opened-automatic-retry")
        mock_dialog.assert_not_called()

    async def test_activate_remix_renderer_async_shows_generic_dialog_after_two_supported_failures(self):
        """Two accepted requests that remain unselected should end in one generic Exit-only dialog."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        setup._viewport_layers = SimpleNamespace(viewport_api=MagicMock())
        settings = MagicMock()
        settings.get_as_int.return_value = 1
        ready_signature = ("ready",) * 9
        activation_events = []
        expected_message = (
            "The RTX Remix viewport could not be initialized after two attempts. "
            "Exit and restart the RTX Remix Toolkit."
        )

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings"),
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock(return_value=ready_signature)) as mock_wait,
            patch.object(setup, "_viewport_signature_ready", return_value=True),
            patch.object(setup, "_activate_remix_viewport_renderer", return_value=True) as mock_activate,
            patch.object(
                setup,
                "_is_remix_viewport_renderer_selected",
                side_effect=lambda _viewport_api: activation_events.append("selected") or False,
            ),
            patch.object(setup, "_viewport_signature", return_value=ready_signature),
            patch.object(
                setup, "_retry_remix_support_after_renderer_activation", new=AsyncMock()
            ) as mock_support_retry,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.SUPPORTED, "")),
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
            patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
        ):
            mock_app.return_value.next_update_async = AsyncMock(side_effect=lambda: activation_events.append("dwell"))
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        self.assertEqual(2, mock_wait.await_count)
        self.assertEqual(2, mock_activate.call_count)
        self.assertEqual(["dwell", "selected", "dwell", "selected"], activation_events)
        mock_support_retry.assert_not_awaited()
        mock_dialog.assert_called_once_with(expected_message, title="RTX Remix viewport failed to initialize")

    async def test_activate_remix_renderer_async_shows_native_failure_without_viewport_retry(self):
        """A native unsupported result should show its specific message immediately."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        settings = MagicMock()
        error_message = "The installed NVIDIA driver does not support RTX Remix."

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings"),
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock(return_value=None)) as mock_wait,
            patch.object(setup, "_viewport_signature_ready", return_value=False),
            patch.object(setup, "_activate_remix_viewport_renderer") as mock_activate,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.NOT_SUPPORTED, error_message)),
            patch.object(_setup_ui, "is_remix_timeout", return_value=False),
            patch.object(_setup_ui, "_retry_remix_support_async", new=AsyncMock()) as mock_support_retry,
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
        ):
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        mock_wait.assert_awaited_once()
        mock_activate.assert_not_called()
        mock_support_retry.assert_not_awaited()
        mock_dialog.assert_called_once_with(error_message)

    async def test_activate_remix_renderer_async_unready_viewport_retries_without_support_polling(self):
        """An unready viewport should exhaust readiness attempts before reporting a viewport failure."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        settings = MagicMock()
        settings.get_as_int.return_value = 500
        error_message = (
            "The RTX Remix viewport could not be initialized after two attempts. "
            "Exit and restart the RTX Remix Toolkit."
        )

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(setup, "_apply_remix_renderer_settings"),
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock(return_value=None)) as mock_wait,
            patch.object(setup, "_viewport_signature_ready", return_value=False),
            patch.object(setup, "_activate_remix_viewport_renderer") as mock_activate,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.WAITING_FOR_INIT, "")),
            patch.object(_setup_ui, "_retry_remix_support_async", new=AsyncMock(return_value=12)) as mock_support_retry,
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
        ):
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        self.assertEqual(2, mock_wait.await_count)
        mock_activate.assert_not_called()
        mock_support_retry.assert_not_awaited()
        mock_dialog.assert_called_once_with(error_message, title="RTX Remix viewport failed to initialize")

    async def test_activate_remix_renderer_async_skips_wait_when_support_retry_is_disabled(self):
        """The settings-only path should preserve its existing early return."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"

        with (
            patch.object(_setup_ui.carb.settings, "get_settings"),
            patch.object(setup, "_apply_remix_renderer_settings") as mock_apply_settings,
            patch.object(setup, "_should_activate_remix_renderer", return_value=True),
            patch.object(setup, "_wait_for_stable_viewport", new=AsyncMock()) as mock_wait,
            patch.object(setup, "_activate_remix_viewport_renderer") as mock_activate,
        ):
            # Act
            await setup._activate_remix_renderer_async("settings-push", retry_support=False)

        # Assert
        mock_apply_settings.assert_called_once_with()
        mock_wait.assert_not_awaited()
        mock_activate.assert_not_called()

    async def test_activate_remix_renderer_async_skips_activation_when_disabled(self):
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"

        with (
            patch.object(setup, "_should_activate_remix_renderer", return_value=False),
            patch.object(setup, "_apply_remix_renderer_settings") as mock_apply_settings,
            patch.object(setup, "_activate_remix_viewport_renderer") as mock_activate_renderer,
        ):
            # Act
            await setup._activate_remix_renderer_async("stage-opened")

        # Assert
        mock_apply_settings.assert_not_called()
        mock_activate_renderer.assert_not_called()

    async def test_integrated_viewport_ui_settings_disable_embedded_kit_viewport_camera(self):
        # Arrange
        settings = MagicMock()

        with patch(
            "lightspeed.trex.viewports.shared.widget.extension.carb.settings.get_settings", return_value=settings
        ):
            # Act
            _extension._apply_integrated_viewport_ui_settings()

        # Assert
        settings.set.assert_any_call("/exts/omni.kit.viewport.window/startup/cameraManipulator/enabled", False)

    async def test_register_scenes_registers_opengl_scene_layers_by_default(self):
        # Arrange
        settings = MagicMock()
        settings.get_as_bool.return_value = True
        extension = _extension.TrexViewportSharedExtension()

        with (
            patch(
                "lightspeed.trex.viewports.shared.widget.extension.carb.settings.get_settings", return_value=settings
            ),
            patch("lightspeed.trex.viewports.shared.widget.extension.RegisterScene", side_effect=lambda *args: args[1]),
            patch(
                "lightspeed.trex.viewports.shared.widget.extension.RegisterViewportLayer",
                side_effect=lambda *args: args[1],
            ),
        ):
            # Act
            extension._TrexViewportSharedExtension__register_scenes()

        # Assert
        self.assertIn("omni.kit.viewport.LightGizmosLayer", extension._TrexViewportSharedExtension__registered)
        self.assertIn("omni.kit.viewport.ParticleGizmosLayer", extension._TrexViewportSharedExtension__registered)
        self.assertIn("omni.kit.viewport.LightManipulatorLayer", extension._TrexViewportSharedExtension__registered)

    async def test_register_scenes_can_skip_opengl_scene_layers_for_headless_tests(self):
        # Arrange
        settings = MagicMock()
        settings.get_as_bool.return_value = False
        extension = _extension.TrexViewportSharedExtension()

        with (
            patch(
                "lightspeed.trex.viewports.shared.widget.extension.carb.settings.get_settings", return_value=settings
            ),
            patch("lightspeed.trex.viewports.shared.widget.extension.RegisterScene", side_effect=lambda *args: args[1]),
            patch(
                "lightspeed.trex.viewports.shared.widget.extension.RegisterViewportLayer",
                side_effect=lambda *args: args[1],
            ),
        ):
            # Act
            extension._TrexViewportSharedExtension__register_scenes()

        # Assert
        self.assertNotIn("omni.kit.viewport.LightGizmosLayer", extension._TrexViewportSharedExtension__registered)
        self.assertNotIn("omni.kit.viewport.ParticleGizmosLayer", extension._TrexViewportSharedExtension__registered)
        self.assertNotIn("omni.kit.viewport.LightManipulatorLayer", extension._TrexViewportSharedExtension__registered)
        self.assertIn("omni.kit.viewport.SceneLayer", extension._TrexViewportSharedExtension__registered)
        self.assertIn("omni.kit.viewport.ViewportTools", extension._TrexViewportSharedExtension__registered)

    async def test_activate_remix_renderer_project_replaces_startup_stage_restarts_and_recovers(self):
        """OPENED must replace startup activation even when no OPENING notification cancelled it."""
        # Arrange
        startup_stage = MagicMock()
        startup_stage.GetRootLayer.return_value.identifier = "anon:World0.usd"
        project_stage = MagicMock()
        project_stage.GetRootLayer.return_value.identifier = "project.usda"
        setup, viewport_api, settings = _create_renderer_readiness_fixture(startup_stage)
        setup._window_visible = True
        setup._active = False
        setup._docked = False
        setup._remix_renderer_activation_task = None
        viewport_api.updates_enabled = False
        startup_update = asyncio.Event()
        hold_startup_update = asyncio.get_running_loop().create_future()
        self.addCleanup(hold_startup_update.cancel)

        async def next_update():
            """Hold startup activation until the stage transition cancels it."""
            if viewport_api.stage is startup_stage:
                startup_update.set()
                await hold_startup_update

        async def open_project():
            """Replace the startup stage while its activation is waiting."""
            setup.set_active(True)
            startup_task = setup._remix_renderer_activation_task
            try:
                await startup_update.wait()
                viewport_api.stage = None
                viewport_api.stage = project_stage
                viewport_api.frame_info = {"viewport_handle": 8}
                setup._on_stage_opened(SimpleNamespace())
                if setup._remix_renderer_activation_task is startup_task:
                    hold_startup_update.set_result(None)
                await setup._remix_renderer_activation_task
                await asyncio.gather(startup_task, return_exceptions=True)
                return startup_task
            finally:
                startup_task.cancel()
                setup._remix_renderer_activation_task.cancel()

        with (
            patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
            patch.object(_setup_ui, "_get_event_manager_instance"),
            patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
            patch.object(_setup_ui, "_is_remix_supported", return_value=(_RemixSupport.SUPPORTED, "Success")),
            patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
        ):
            mock_app.return_value.next_update_async = AsyncMock(side_effect=next_update)

            # Act
            startup_task = await open_project()

        # Assert
        self.assertTrue(startup_task.cancelled())
        self.assertIsNot(startup_task, setup._remix_renderer_activation_task)
        self.assertTrue(setup._remix_renderer_activation_task.done())
        viewport_api.set_hd_engine.assert_called_once_with("pxr", "HdRemixRendererPlugin")
        project_stage.GetPrimAtPath.assert_called_with("/Render/Product")
        mock_dialog.assert_not_called()

    async def test_activate_remix_renderer_delayed_render_product_recovers_without_premature_support_poll(self):
        """A render product arriving after the first readiness budget should still activate Remix."""
        for support_level in (_RemixSupport.WAITING_FOR_INIT, _RemixSupport.NOT_SUPPORTED):
            with self.subTest(support_level=support_level):
                # Arrange
                stage = MagicMock()
                stage.GetRootLayer.return_value.identifier = "project.usda"
                stage.GetPrimAtPath.return_value.IsValid.return_value = False
                setup, viewport_api, settings = _create_renderer_readiness_fixture(stage)
                updates = 0

                async def next_update(stage=stage):
                    """Expose the project render product just after the first stabilization timeout."""
                    nonlocal updates
                    updates += 1
                    if updates == 241:
                        stage.GetPrimAtPath.return_value.IsValid.return_value = True

                with (
                    patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
                    patch.object(_setup_ui.omni.kit.app, "get_app") as mock_app,
                    patch.object(_setup_ui, "_is_remix_supported", return_value=(support_level, "")),
                    patch.object(_setup_ui, "is_remix_timeout", return_value=True),
                    patch.object(_setup_ui, "_retry_remix_support_async", new=AsyncMock()) as mock_support_poll,
                    patch.object(
                        setup, "_retry_remix_support_after_renderer_activation", new=AsyncMock()
                    ) as mock_after,
                    patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
                ):
                    mock_app.return_value.next_update_async = AsyncMock(side_effect=next_update)

                    # Act
                    await setup._activate_remix_renderer_async("stage-opened")

                # Assert
                self.assertEqual(251, updates)
                viewport_api.set_hd_engine.assert_called_once_with("pxr", "HdRemixRendererPlugin")
                mock_support_poll.assert_not_awaited()
                mock_after.assert_awaited_once_with("stage-opened-automatic-retry")
                mock_dialog.assert_not_called()

    async def test_schedule_remix_renderer_pending_task_replaced_only_for_stage_opened(self):
        """OPENED must replace stale startup work while ordinary activation remains deduplicated."""
        for reason in ("stage-opened", "viewport-active"):
            with self.subTest(reason=reason):
                # Arrange
                setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
                setup.viewport_id = "Viewport0"
                setup._window_visible = True
                setup._viewport_layers = SimpleNamespace(
                    viewport_api=SimpleNamespace(stage=object(), updates_enabled=True)
                )
                pending = asyncio.get_running_loop().create_future()
                replacement = asyncio.get_running_loop().create_future()
                self.addCleanup(pending.cancel)
                self.addCleanup(replacement.cancel)
                setup._remix_renderer_activation_task = pending
                with patch.object(
                    setup, "_activate_remix_renderer_async", new=MagicMock(return_value=replacement)
                ) as mock_activate:
                    # Act
                    setup._schedule_remix_renderer_activation(reason)

                # Assert
                if reason == "stage-opened":
                    self.assertTrue(pending.cancelled())
                    self.assertIs(replacement, setup._remix_renderer_activation_task)
                    mock_activate.assert_called_once_with(reason, retry_support=True)
                else:
                    self.assertFalse(pending.done())
                    self.assertIs(pending, setup._remix_renderer_activation_task)
                    mock_activate.assert_not_called()

    async def test_retry_remix_support_fresh_check_reports_result_without_repeating_budget(self):
        """A completed support check reports success or failure without repeating its polling budget."""
        for final_support in (_RemixSupport.SUPPORTED, _RemixSupport.NOT_SUPPORTED):
            with self.subTest(final_support=final_support):
                # Arrange
                setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
                setup.viewport_id = "Viewport0"
                settings = MagicMock()
                settings.get_as_int.return_value = 500
                timeout_message = "Remix initialization timeout (async): Waiting for Remix to initialize..."
                with (
                    patch.object(_setup_ui.carb.settings, "get_settings", return_value=settings),
                    patch.object(
                        _setup_ui,
                        "_is_remix_supported",
                        side_effect=[
                            (_RemixSupport.WAITING_FOR_INIT, ""),
                            (final_support, timeout_message),
                        ],
                    ),
                    patch.object(
                        _setup_ui, "_retry_remix_support_async", new=AsyncMock(return_value=501)
                    ) as mock_retry,
                    patch.object(_setup_ui, "_show_remix_failure_dialog") as mock_dialog,
                ):
                    # Act
                    await setup._retry_remix_support_after_renderer_activation("stage-opened")

                # Assert
                mock_retry.assert_awaited_once_with(timeout_frames=500, reason="stage-opened for Viewport0")
                if final_support == _RemixSupport.SUPPORTED:
                    mock_dialog.assert_not_called()
                else:
                    mock_dialog.assert_called_once_with(timeout_message)

    async def test_stage_transition_pending_activation_cancels_and_clears_task(self):
        """Closing or opening a stage should discard activation owned by the previous stage."""
        for event_type in (_setup_ui.omni.usd.StageEventType.CLOSING, _setup_ui.omni.usd.StageEventType.OPENING):
            with self.subTest(title=event_type.name):
                # Arrange
                setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
                usd_context = MagicMock()
                usd_context.stage_event_name.side_effect = lambda stage_event_type: stage_event_type
                setup._viewport_layers = SimpleNamespace(viewport_api=SimpleNamespace(usd_context=usd_context))
                dispatcher = MagicMock()
                with patch.object(_setup_ui, "get_eventdispatcher", return_value=dispatcher):
                    setup._subscribe_stage_events()
                callbacks = {
                    call.kwargs["event_name"]: call.kwargs["on_event"]
                    for call in dispatcher.observe_event.call_args_list
                }
                activation = asyncio.get_running_loop().create_future()
                self.addCleanup(activation.cancel)
                setup._remix_renderer_activation_task = activation

                # Act
                callbacks[event_type](None)

                # Assert
                self.assertTrue(activation.cancelled())
                self.assertIsNone(setup._remix_renderer_activation_task)

    async def test_schedule_remix_renderer_activation_without_stage_defers_activation(self):
        """A visible viewport without a stage should not start renderer initialization."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup._window_visible = True
        setup._remix_renderer_activation_task = None
        setup._viewport_layers = SimpleNamespace(viewport_api=SimpleNamespace(stage=None, updates_enabled=True))
        activation = asyncio.get_running_loop().create_future()
        self.addCleanup(activation.cancel)

        with patch.object(
            setup, "_activate_remix_renderer_async", new=MagicMock(return_value=activation)
        ) as mock_activate:
            # Act
            setup._schedule_remix_renderer_activation("viewport-active")

        # Assert
        self.assertIsNone(setup._remix_renderer_activation_task)
        mock_activate.assert_not_called()

    async def test_stage_opened_visible_viewport_schedules_activation(self):
        """Opening the replacement stage should resume renderer initialization."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "Viewport0"
        setup._window_visible = True
        setup._active = False
        setup._docked = False
        setup._remix_renderer_activation_task = None
        viewport_api = SimpleNamespace(stage=object(), updates_enabled=False)
        setup._viewport_layers = SimpleNamespace(viewport_api=viewport_api)
        activation = asyncio.get_running_loop().create_future()
        self.addCleanup(activation.cancel)
        stage_opened = SimpleNamespace()
        initial_activation = asyncio.get_running_loop().create_future()
        self.addCleanup(initial_activation.cancel)

        with (
            patch.object(_setup_ui, "_get_event_manager_instance"),
            patch.object(setup, "_restore_type_visibility"),
            patch.object(
                setup, "_activate_remix_renderer_async", new=MagicMock(side_effect=[initial_activation, activation])
            ),
        ):
            # Act
            setup._on_stage_opened(stage_opened)

        # Assert
        self.assertTrue(initial_activation.cancelled())
        self.assertIs(activation, setup._remix_renderer_activation_task)
        self.assertFalse(activation.done())
        self.assertTrue(viewport_api.updates_enabled)
        self.assertTrue(setup.is_active())

    async def test_stage_opened_hidden_viewport_defers_activation(self):
        """Opening a stage in a hidden viewport leaves renderer initialization deferred."""
        # Arrange
        setup = _setup_ui.SetupUI.__new__(_setup_ui.SetupUI)
        setup.viewport_id = "ingestcraft/Viewport0"
        setup._window_visible = False
        setup._active = False
        setup._docked = False
        setup._remix_renderer_activation_task = None
        viewport_api = SimpleNamespace(stage=object(), updates_enabled=False)
        setup._viewport_layers = SimpleNamespace(viewport_api=viewport_api)
        setup._activate_remix_renderer_async = AsyncMock()
        stage_opened = SimpleNamespace()

        with (
            patch.object(_setup_ui, "_get_event_manager_instance"),
            patch.object(setup, "_restore_type_visibility"),
        ):
            # Act
            setup._on_stage_opened(stage_opened)

        # Assert
        self.assertIsNone(setup._remix_renderer_activation_task)
        setup._activate_remix_renderer_async.assert_not_called()
        self.assertFalse(viewport_api.updates_enabled)
        self.assertFalse(setup.is_active())
