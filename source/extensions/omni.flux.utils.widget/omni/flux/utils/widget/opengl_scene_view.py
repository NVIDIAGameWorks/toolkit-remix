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

from __future__ import annotations

__all__ = ["OpenGLSceneViewRefresher"]

import asyncio
from time import monotonic
from typing import TYPE_CHECKING

from omni.kit.app import get_app

if TYPE_CHECKING:
    from omni.kit.scene_view.opengl import OpenGLSceneView


class OpenGLSceneViewRefresher:
    """Redraws an OpenGL scene view after Kit recreates its render target.

    `omni.kit.widget.opengl` 1.0.9 defers render-target recreation until a resize settles. After that deferred
    recreation the scene view draws nothing until its GPU resources are rebuilt. After each size change, the refresher
    checks the color target every frame until it has been stable for `_STABLE_SECONDS`, and hides a visible view for one
    frame when it has a target that differs from the last one the refresher saw, which rebuilds those resources. A
    target that disappears is recorded without a refresh. Kit can recreate the target before the size-change callback
    runs, so the last seen target is kept between watches.

    The caller owns the scene view and must call `destroy()` before releasing it. The refresher replaces the scene
    view's computed-content-size callback. If the owner hides the view during the refresh frame, the refresher shows it
    again because it cannot tell that hide from its own.
    """

    # Kit recreated the target about 14 frames (0.2 s at 70 fps) after the last size change. Stopping after 2 s of
    # stability keeps that margin at any high frame rate, whether Kit counts the delay in frames or in time.
    # ponytail: Kit's viewport resize delay counts frames (`waitForMousePaused`, `textureFrameDelay`), so below about
    # 7 fps it can outlast 2 s and the watch misses the recreation; add a minimum frame count if that happens.
    _STABLE_SECONDS = 2.0

    def __init__(self, scene_view: OpenGLSceneView):
        """Start refreshing the scene view after its size changes.

        Args:
            scene_view: OpenGL scene view whose render target Kit recreates on resize.
        """
        self._scene_view = scene_view
        self._render_target = self._get_render_target()
        self._hidden_for_refresh = False
        self._stable_since = 0.0
        self._watch_task: asyncio.Task | None = None
        scene_view.set_computed_content_size_changed_fn(self._on_size_changed)

    def destroy(self):
        """Stop watching the render target, show a view hidden for a refresh, and release the scene view."""
        if self._watch_task:
            self._watch_task.cancel()
            self._watch_task = None
        if self._scene_view:
            if self._hidden_for_refresh:
                self._hidden_for_refresh = False
                self._scene_view.visible = True
            self._scene_view.set_computed_content_size_changed_fn(None)
            self._scene_view = None

    def _on_size_changed(self):
        """Watch the render target until the resize settles."""
        self._stable_since = monotonic()
        if self._watch_task is None or self._watch_task.done():
            self._watch_task = asyncio.ensure_future(self._watch_render_target())

    async def _watch_render_target(self):
        """Refresh the scene view each time its render target changes, until the target stays unchanged."""
        app = get_app()
        while True:
            render_target = self._get_render_target()
            if render_target != self._render_target:
                if render_target is not None and self._scene_view.visible:
                    self._hidden_for_refresh = True
                    self._scene_view.visible = False
                    await app.next_update_async()
                    self._scene_view.visible = True
                    self._hidden_for_refresh = False
                    render_target = self._get_render_target()
                self._render_target = render_target
                self._stable_since = monotonic()
            if monotonic() - self._stable_since >= self._STABLE_SECONDS:
                return
            await app.next_update_async()

    def _get_render_target(self) -> tuple[int, int, int] | None:
        """Get the identity and size of the scene view's color render target.

        Returns:
            The texture name, width, and height, or None when the scene view has no color target.
        """
        color_texture = self._scene_view.get_current_textures(depth=False).get("color")
        if color_texture is None:
            return None
        return color_texture.texture, color_texture.width, color_texture.height
