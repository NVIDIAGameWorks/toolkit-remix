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

__all__ = ["TestEditCustomTagsCommand"]

from unittest.mock import patch

import carb
import omni.kit.commands
import omni.usd
from omni.flux.custom_tags.core.commands import EDIT_CUSTOM_TAGS_COMMAND
from omni.flux.custom_tags.core.tag_command_spec import TagCommandSpec
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import wait_stage_loading
from pxr import Sdf, Usd

_TAGS_SCOPE_PATH = "/CustomTags"


class TestEditCustomTagsCommand(AsyncTestCase):
    """Exercise root-layer rollback while a sublayer remains the active edit target."""

    async def setUp(self):
        """Open a stage with an anonymous sublayer as its active edit target."""
        self.context = omni.usd.get_context("")
        await self.context.new_stage_async()

        self.stage = self.context.get_stage()
        self.root_layer = self.stage.GetRootLayer()
        self.sublayer = Sdf.Layer.CreateAnonymous()
        self.root_layer.subLayerPaths.append(self.sublayer.identifier)
        self.stage.SetEditTarget(Usd.EditTarget(self.sublayer))

    async def tearDown(self):
        """Close the fixture stage and release its layer and context references."""
        await wait_stage_loading()
        if self.context.can_close_stage():
            await self.context.close_stage_async()

        self.sublayer = None
        self.root_layer = None
        self.stage = None
        self.context = None

    async def test_failed_tag_edit_undoes_the_scope_when_a_collection_undo_raises(self):
        """A failed collection undo does not leave an earlier scope creation authored."""
        # Arrange
        tag_commands = [
            TagCommandSpec(
                "CreatePrimCommand",
                {
                    "prim_path": _TAGS_SCOPE_PATH,
                    "prim_type": "Scope",
                    "select_new_prim": False,
                    "context_name": "",
                },
            ),
            TagCommandSpec(
                "CreateCollection",
                {"prim_path": _TAGS_SCOPE_PATH, "collection_name": "includes", "usd_context_name": ""},
            ),
        ]
        omni.kit.commands.set_logging_enabled(False)

        try:
            # Kit's failed command and the failed inner undo both report expected errors.
            with patch.object(carb, "log_error") as log_error:
                # Act
                success, result = omni.kit.commands.execute(
                    EDIT_CUSTOM_TAGS_COMMAND, commands=tag_commands, context_name=""
                )
        finally:
            omni.kit.commands.set_logging_enabled(True)

        # Assert
        self.assertFalse(success)
        self.assertIsNone(result)
        self.assertIsNone(self.root_layer.GetPrimAtPath(_TAGS_SCOPE_PATH))
        self.assertFalse(self.stage.GetPrimAtPath(_TAGS_SCOPE_PATH).IsValid())
        self.assertIsNone(self.sublayer.GetPrimAtPath(_TAGS_SCOPE_PATH))
        self.assertTrue(
            any(
                call.args[0].startswith("Failed to undo tag command CreateCollection:")
                for call in log_error.call_args_list
            )
        )
