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

from types import SimpleNamespace
from unittest.mock import patch

from omni.flux.utils.widget.opengl_scene_view import OpenGLSceneViewRefresher
from omni.kit.app import get_app
from omni.kit.test import AsyncTestCase

__all__ = ["TestOpenGLSceneViewRefresher"]

_WATCH_FRAMES = 6
_MAX_WAIT_FRAMES = 100
_FIRST_TARGET = SimpleNamespace(texture=1, width=1983, height=356)
_RECREATED_TARGET = SimpleNamespace(texture=2, width=1983, height=731)


def _update_clock():
    """Return Kit's update count, so one second of the refresher's clock lasts one frame in these tests."""
    return float(get_app().get_update_number())


class _FakeSceneView:
    """Scene view stand-in whose color render target the test recreates by assigning `render_target`."""

    def __init__(self, render_target=_FIRST_TARGET, visible=True):
        """Create a fake scene view with an initial color render target.

        Args:
            render_target: Color texture returned by `get_current_textures`, or None for no target.
            visible: Initial visibility.
        """
        self.render_target = render_target
        self._visible = visible
        self.visibility_changes = []
        self.render_target_reads = 0
        self.size_changed_fn = None
        self.hidden_fn = None

    @property
    def visible(self):
        """Whether the scene view is visible; each assignment is recorded and a hide calls `hidden_fn`."""
        return self._visible

    @visible.setter
    def visible(self, value):
        self._visible = value
        self.visibility_changes.append(value)
        if not value and self.hidden_fn:
            self.hidden_fn()

    def set_computed_content_size_changed_fn(self, fn):
        """Store the size-change callback so the test can call it.

        Args:
            fn: Callback the refresher registers, or None to clear it.
        """
        self.size_changed_fn = fn

    def get_current_textures(self, color=True, depth=True):
        """Count the read and return the current color render target.

        Args:
            color: Unused; kept for signature parity with `OpenGLSceneView`.
            depth: Unused; kept for signature parity with `OpenGLSceneView`.

        Returns:
            A dict with the "color" target, or an empty dict when there is no target.
        """
        self.render_target_reads += 1
        return {"color": self.render_target} if self.render_target else {}


class TestOpenGLSceneViewRefresher(AsyncTestCase):
    """Tests for `OpenGLSceneViewRefresher` against a fake scene view."""

    async def setUp(self):
        """Make the watch last `_WATCH_FRAMES` frames by driving its clock from Kit updates, and track refreshers."""
        self._patches = [
            patch.object(OpenGLSceneViewRefresher, "_STABLE_SECONDS", _WATCH_FRAMES),
            patch("omni.flux.utils.widget.opengl_scene_view.monotonic", new=_update_clock),
        ]
        for active_patch in self._patches:
            active_patch.start()
        self._refreshers = []

    async def tearDown(self):
        """Destroy every refresher the test created and restore the patched clock and watch length."""
        for refresher in self._refreshers:
            refresher.destroy()
        for active_patch in self._patches:
            active_patch.stop()

    def _create_refresher(self, scene_view):
        """Create a refresher that `tearDown` destroys.

        Args:
            scene_view: Fake scene view to refresh.

        Returns:
            The new refresher.
        """
        refresher = OpenGLSceneViewRefresher(scene_view)
        self._refreshers.append(refresher)
        return refresher

    async def _wait_until(self, condition, description):
        """Advance frames until `condition` is true, failing the test if it is still false after `_MAX_WAIT_FRAMES`.

        Args:
            condition: Callable checked now and after each frame.
            description: What the test waits for, used in the failure message.
        """
        if condition():
            return
        for _ in range(_MAX_WAIT_FRAMES):
            await get_app().next_update_async()
            if condition():
                return
        self.fail(f"Timed out waiting until {description}")

    async def _wait_for_watch_to_end(self, watch_task):
        """Advance frames until the refresher's watch task finishes, re-raising any error it raised.

        Args:
            watch_task: The refresher's watch task, which the test does not cancel.
        """
        await self._wait_until(watch_task.done, "the render-target watch ends")
        watch_task.result()

    async def test_render_target_recreated_during_watch_hides_then_shows_view(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()

        # Act
        scene_view.render_target = _RECREATED_TARGET
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [False, True])

    async def test_size_change_after_render_target_recreated_hides_then_shows_view(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.render_target = _RECREATED_TARGET

        # Act
        scene_view.size_changed_fn()
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [False, True])

    async def test_size_change_when_render_target_unchanged_keeps_view_visible(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)

        # Act
        scene_view.size_changed_fn()
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [])

    async def test_render_target_recreated_when_view_hidden_keeps_view_hidden(self):
        # Arrange
        scene_view = _FakeSceneView(visible=False)
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()

        # Act
        scene_view.render_target = _RECREATED_TARGET
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual((scene_view.visible, scene_view.visibility_changes), (False, []))

    async def test_render_target_appears_during_watch_hides_then_shows_view(self):
        # Arrange
        scene_view = _FakeSceneView(render_target=None)
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()

        # Act
        scene_view.render_target = _FIRST_TARGET
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [False, True])

    async def test_render_target_removed_during_watch_keeps_view_visible(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()

        # Act
        scene_view.render_target = None
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [])

    async def test_render_target_recreated_on_last_watch_frame_hides_then_shows_view(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()
        await self._wait_until(
            lambda: scene_view.render_target_reads >= _WATCH_FRAMES + 1, "the watch reaches its last frame"
        )

        # Act
        scene_view.render_target = _RECREATED_TARGET
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [False, True])

    async def test_size_change_during_watch_extends_watch_for_late_recreation(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()
        await self._wait_until(
            lambda: scene_view.render_target_reads >= _WATCH_FRAMES, "the watch nears its idle limit"
        )
        scene_view.size_changed_fn()
        await self._wait_until(
            lambda: scene_view.render_target_reads >= _WATCH_FRAMES + 3, "the watch runs past its first idle limit"
        )

        # Act
        scene_view.render_target = _RECREATED_TARGET
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.visibility_changes, [False, True])

    async def test_size_changes_in_same_frame_start_single_watch(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)

        # Act
        scene_view.size_changed_fn()
        scene_view.size_changed_fn()
        await self._wait_for_watch_to_end(refresher._watch_task)

        # Assert
        self.assertEqual(scene_view.render_target_reads, _WATCH_FRAMES + 2)

    async def test_destroy_during_watch_stops_reading_render_target(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        scene_view.size_changed_fn()
        watch_task = refresher._watch_task
        await get_app().next_update_async()
        reads_before_destroy = scene_view.render_target_reads

        # Act
        refresher.destroy()
        await self._wait_until(watch_task.done, "the cancelled watch ends")

        # Assert
        self.assertEqual((watch_task.cancelled(), scene_view.render_target_reads), (True, reads_before_destroy))

    async def test_destroy_during_refresh_frame_shows_view_before_returning(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)
        visible_after_destroy = []

        def destroy_while_hidden():
            refresher.destroy()
            visible_after_destroy.append(scene_view.visible)

        scene_view.hidden_fn = destroy_while_hidden
        scene_view.size_changed_fn()
        watch_task = refresher._watch_task

        # Act
        scene_view.render_target = _RECREATED_TARGET
        await self._wait_until(watch_task.done, "the cancelled watch ends")

        # Assert
        self.assertEqual(
            (watch_task.cancelled(), visible_after_destroy, scene_view.visibility_changes),
            (True, [True], [False, True]),
        )

    async def test_destroy_clears_size_changed_callback(self):
        # Arrange
        scene_view = _FakeSceneView()
        refresher = self._create_refresher(scene_view)

        # Act
        refresher.destroy()

        # Assert
        self.assertIsNone(scene_view.size_changed_fn)
