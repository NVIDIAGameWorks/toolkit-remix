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

__all__ = ["TestUndoWhileEditing"]

from unittest.mock import patch

import omni.kit.commands
import omni.kit.undo
import omni.usd
from carb.input import KEYBOARD_MODIFIER_FLAG_CONTROL, KeyboardInput
from lightspeed.trex.contexts.extension import get_instance as _get_context_manager
from lightspeed.trex.contexts.setup import Contexts as _Contexts
from lightspeed.trex.control.stagecraft import setup as _setup_module
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit import ui_test
from omni.kit.notification_manager import NotificationStatus, post_notification
from omni.kit.test import AsyncTestCase

_KEPT = "/UndoWhileEditingKept"
_UNDONE = "/UndoWhileEditingUndone"


class TestUndoWhileEditing(AsyncTestCase):
    """The window's Undo and Redo while a multi-step edit holds the undo history."""

    async def tearDown(self):
        """Leave no undo history behind for the next test."""
        omni.kit.undo.clear_stack()
        omni.kit.undo.clear_history()

    async def test_ctrl_z_and_ctrl_y_while_a_multi_step_edit_runs_change_nothing_and_warn(self):
        """Ctrl+Z and Ctrl+Y pressed in the window while a multi-step edit holds the undo history take back and put
        back nothing, so that edit's undo step stays whole, and each posts a warning saying why."""
        _get_context_manager().set_current_context(_Contexts.STAGE_CRAFT)
        async with open_test_project("usd/project_example/combined.usda", "lightspeed.trex.app.resources"):
            # Arrange
            stage = omni.usd.get_context().get_stage()
            omni.kit.undo.clear_stack()
            for prim_path in (_KEPT, _UNDONE):
                omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path=prim_path)
            # One step Ctrl+Z could take back, and one Ctrl+Y could put back.
            omni.kit.undo.undo()
            with (
                Setup.holding_undo_history(),
                patch.object(_setup_module, "_post_notification", wraps=post_notification) as posted,
            ):
                # Act
                await ui_test.emulate_keyboard_press(KeyboardInput.Z, KEYBOARD_MODIFIER_FLAG_CONTROL)
                await ui_test.emulate_keyboard_press(KeyboardInput.Y, KEYBOARD_MODIFIER_FLAG_CONTROL)
                await ui_test.human_delay(human_delay_speed=5)

            # Assert
            self.assertTrue(stage.GetPrimAtPath(_KEPT).IsValid())
            self.assertFalse(stage.GetPrimAtPath(_UNDONE).IsValid())
            self.assertEqual(
                [call.kwargs["status"] for call in posted.call_args_list], [NotificationStatus.WARNING] * 2
            )
