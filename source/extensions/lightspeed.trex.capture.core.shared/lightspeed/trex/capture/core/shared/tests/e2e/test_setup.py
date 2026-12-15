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

import tempfile
from pathlib import Path

import omni.client
import omni.kit.app
import omni.kit.test
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common.constants import GlobalEventNames
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.capture.core.shared import Setup as _CaptureCoreSetup
from pxr import Usd


class TestOnLoadEvent(omni.kit.test.AsyncTestCase):
    async def setUp(self):
        pass

    async def tearDown(self):
        pass

    async def test_on_load_event_sets_directory_from_capture_layer(self):
        """Load a named-context capture and opt temporary helpers out of global notifications."""
        context_name = "capture_core_notifications"
        omni.usd.create_context(context_name)
        context = omni.usd.get_context(context_name)
        layer_manager = _LayerManagerCore(context_name)
        core = _CaptureCoreSetup(context_name)
        notifications = []
        _subscription = _get_event_manager_instance().subscribe_global_custom_event(
            GlobalEventNames.CAPTURE_LAYER_IMPORTED.value, lambda: notifications.append(True)
        )
        try:
            # Open a project through the real context so its capture publishes the normal named-context event.
            stage = Usd.Stage.CreateInMemory("test_dir.usd")
            stage_capture = Usd.Stage.CreateInMemory("capture_dir.usd")
            layer_capture = stage_capture.GetRootLayer()
            layer_manager.set_custom_data_layer_type(layer_capture, _LayerType.capture)
            stage.GetRootLayer().subLayerPaths.append(layer_capture.identifier)
            await context.attach_stage_async(stage)

            expected_dir = omni.client.normalize_url(layer_capture.identifier).rsplit("/", 1)[0]
            self.assertEqual(core.get_directory(), expected_dir)
            self.assertEqual(notifications, [True])

            # Temporary wizard helpers reconcile the same stage without publishing another global event.
            core.destroy()
            core = _CaptureCoreSetup(context_name, notify_capture_imported=False)
            core.refresh_capture()
            self.assertEqual(notifications, [True])
        finally:
            _subscription = None
            core.destroy()
            layer_manager.destroy()
            await context.close_stage_async()
            omni.usd.destroy_context(context_name)

    async def test_on_load_event_sets_directory_from_project_structure_when_no_capture(self):
        """When there is no capture layer on OPENED, __directory falls back to project_dir/deps/captures."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Build a minimal on-disk project structure: project.usda + deps/captures/
            project_dir = Path(tmpdir) / "my_project"
            project_dir.mkdir()
            captures_dir = project_dir / "deps" / "captures"
            captures_dir.mkdir(parents=True)
            project_file = project_dir / "project.usda"

            stage = Usd.Stage.CreateNew(str(project_file))
            layer_manager = _LayerManagerCore()
            layer_manager.set_custom_data_layer_type(stage.GetRootLayer(), _LayerType.workfile)
            stage.Save()

            context = omni.usd.get_context()
            await context.open_stage_async(str(project_file))
            await omni.kit.app.get_app().next_update_async()

            core = _CaptureCoreSetup("")
            get_eventdispatcher().dispatch_event(context.stage_event_name(omni.usd.StageEventType.OPENED), payload={})
            await omni.kit.app.get_app().next_update_async()

            self.assertIsNotNone(core.get_directory())
            self.assertIn("captures", core.get_directory())
