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

from functools import partial as _partial
from typing import TYPE_CHECKING
from urllib.parse import quote as _quote

import carb.settings
import omni.kit.app
from omni.kit.viewport.actions.actions import _k_setting_to_prim_type as _kit_stage_visibility_types
from omni.kit.viewport.actions.actions import toggle_viewport_visibility as _toggle_viewport_visibility

if TYPE_CHECKING:
    from omni.kit.widget.viewport.api import ViewportAPI

__all__ = ["ContextTypeVisibility"]

_PREFERENCE_ROOT = "/persistent/exts/lightspeed.trex.viewports.shared.widget/showByType"


def _scene_kinds() -> tuple[str, ...]:
    """Return the scene types that Kit's viewport actions can restore on stage open."""
    return tuple(key.removeprefix("scene/") for key in _kit_stage_visibility_types if key.startswith("scene/"))


def _preference_root(context: str) -> str:
    """Return the saved visibility namespace for a USD context."""
    # Keep StageCraft's existing default keys while reserving a child for the literal name.
    context_key = "default/named" if context == "default" else _quote(context, safe="") or "default"
    return f"{_PREFERENCE_ROOT}/{context_key}"


class ContextTypeVisibility:
    """Persist Kit's type filters once per USD context and mirror them to its menus."""

    def __init__(self, context_name: str):
        """Bind the context's live visibility settings and saved choices."""
        self._settings = carb.settings.get_settings()
        self._live_root = f"/app/viewport/usdcontext-{context_name}/scene"
        self._preference_root = _preference_root(context_name)
        self._kinds = _scene_kinds()
        self._viewport_ids: set[str] = set()
        self._restoring = False
        self._restored = False
        self._subscriptions = []
        for kind in self._kinds:
            live_path = f"{self._live_root}/{kind}/visible"
            saved = self._settings.get(f"{self._preference_root}/{kind.capitalize()}")
            # A stage without a type filter keeps its authored visibility.
            self._settings.set_default(live_path, True if saved is None else saved)
            self._subscriptions.append(
                omni.kit.app.SettingChangeSubscription(live_path, _partial(self._on_live_changed, kind, live_path))
            )

    def add_viewport(self, viewport_id: str) -> None:
        """Initialize the stock menu checkmarks for a viewport in this context."""
        self._viewport_ids.add(viewport_id)
        for kind in self._kinds:
            visible = self._settings.get_as_bool(f"{self._live_root}/{kind}/visible")
            self._settings.set(f"/persistent/app/viewport/{viewport_id}/scene/{kind}/visible", visible)

    def remove_viewport(self, viewport_id: str) -> None:
        """Stop updating checkmarks for a retired viewport."""
        self._viewport_ids.discard(viewport_id)

    def restore(self, viewport: ViewportAPI) -> None:
        """Apply saved hidden filters to the first stage and hand later opens to Kit."""
        if self._restored or viewport.stage is None:
            return

        hidden_kinds = [
            kind
            for kind in self._kinds
            if self._settings.get(f"{self._preference_root}/{kind.capitalize()}") is False
            and not self._settings.get_as_bool(f"{self._live_root}/{kind}/visible")
        ]
        if not hidden_kinds:
            return

        self._restoring = True
        try:
            # Kit installs its stage-open watcher only after a visibility transition on an open stage.
            for kind in hidden_kinds:
                self._settings.set(f"{self._live_root}/{kind}/visible", True)
            _toggle_viewport_visibility([f"scene/{kind}" for kind in hidden_kinds], viewport, visible=False)
            self._restored = True
        finally:
            self._restoring = False

    def destroy(self) -> None:
        """Release the context's setting subscriptions."""
        self._subscriptions.clear()
        self._viewport_ids.clear()

    def _on_live_changed(self, kind: str, live_path: str, _item, event_type: carb.settings.ChangeEventType) -> None:
        """Persist a Kit visibility change and update the context's viewport checkmarks."""
        if self._restoring or event_type == carb.settings.ChangeEventType.DESTROYED:
            return
        visible = self._settings.get_as_bool(live_path)
        self._settings.set(f"{self._preference_root}/{kind.capitalize()}", visible)
        for viewport_id in tuple(self._viewport_ids):
            self._settings.set(f"/persistent/app/viewport/{viewport_id}/scene/{kind}/visible", visible)
