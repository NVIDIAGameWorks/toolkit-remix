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

from unittest.mock import MagicMock, call, patch

import carb.settings
import omni.kit.test
from lightspeed.trex.viewports.shared.widget import type_visibility as _type_visibility
from omni.kit.viewport.actions.actions import _k_setting_to_prim_type as _kit_stage_visibility_types


class TestContextTypeVisibility(omni.kit.test.AsyncTestCase):
    """Verify saved preference routing independently of the viewport UI."""

    async def test_bind_without_preferences_uses_kit_scene_types(self):
        """Bind a Kit scene type even when the user has no saved choice for it."""
        # Arrange
        settings = MagicMock()
        settings.get.return_value = None
        with (
            patch.dict(_kit_stage_visibility_types, {"scene/volumes": {"Volume"}}, clear=True),
            patch.object(_type_visibility.carb.settings, "get_settings", return_value=settings),
            patch.object(_type_visibility.omni.kit.app, "SettingChangeSubscription") as subscribe,
        ):
            # Act
            visibility = _type_visibility.ContextTypeVisibility("ingestcraft")
        self.addCleanup(visibility.destroy)

        # Assert
        live_path = "/app/viewport/usdcontext-ingestcraft/scene/volumes/visible"
        settings.set_default.assert_called_once_with(live_path, True)
        self.assertEqual(subscribe.call_args.args[0], live_path)

    async def test_preference_root_with_named_context_preserves_legacy_paths(self):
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
        paths = {context: _type_visibility._preference_root(context) for context in expected_paths}

        # Assert
        self.assertEqual(paths, expected_paths)

    async def test_live_visibility_change_with_two_viewports_persists_once(self):
        """Write one context preference and mirror the change to both viewport menus."""
        # Arrange
        settings = MagicMock()
        settings.get.return_value = None
        settings.get_as_bool.return_value = False
        with (
            patch.object(_type_visibility.carb.settings, "get_settings", return_value=settings),
            patch.object(_type_visibility.omni.kit.app, "SettingChangeSubscription") as subscribe,
        ):
            visibility = _type_visibility.ContextTypeVisibility("ingestcraft")
        self.addCleanup(visibility.destroy)
        visibility.add_viewport("PreviewA")
        visibility.add_viewport("PreviewB")
        settings.set.reset_mock()
        live_path = "/app/viewport/usdcontext-ingestcraft/scene/meshes/visible"
        [callback] = [callback for (path, callback), _ in subscribe.call_args_list if path == live_path]

        # Act
        callback(None, carb.settings.ChangeEventType.CHANGED)

        # Assert
        self.assertCountEqual(
            settings.set.call_args_list,
            [
                call("/persistent/exts/lightspeed.trex.viewports.shared.widget/showByType/ingestcraft/Meshes", False),
                call("/persistent/app/viewport/PreviewA/scene/meshes/visible", False),
                call("/persistent/app/viewport/PreviewB/scene/meshes/visible", False),
            ],
        )
