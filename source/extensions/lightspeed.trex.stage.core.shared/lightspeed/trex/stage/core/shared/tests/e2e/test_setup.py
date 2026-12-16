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

__all__ = ["TestStageCoreSetup"]

import asyncio
from unittest import mock

import omni.kit.commands
import omni.kit.undo
import omni.usd
from lightspeed.trex.stage.core.shared import Setup, UndoHistoryHeldError
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.kit.usd.layers import LayerUtils, get_layers
from pxr import Sdf

_TEST_PROJECT = "usd/project_example/combined.usda"
_SAVED_PRIM_PATH = "/SavedDuringCancelledSave"
_KEPT_PRIM_PATH = "/KeptWhileHeld"
_UNDONE_PRIM_PATH = "/UndoneBeforeTheHold"


def _prim_exists(prim_path: str) -> bool:
    """Whether the open stage has the prim."""
    return omni.usd.get_context().get_stage().GetPrimAtPath(prim_path).IsValid()


def _create_prims(*prim_paths: str) -> None:
    """Create each prim with its own command, so each is one undo step."""
    for prim_path in prim_paths:
        omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path=prim_path)


def _target_the_replacement_layer(project_url: OmniUrl) -> Sdf.Layer:
    """Make the test project's replacement layer the edit target, and return it."""
    layer = Sdf.Layer.FindOrOpen((OmniUrl(project_url.parent_url) / "replacements.usda").path)
    omni.usd.get_context().get_stage().SetEditTarget(layer)
    return layer


def _set_pending_edit_flag(_project_url: OmniUrl) -> None:
    """Flag the open stage as having a pending edit, without changing a layer."""
    omni.usd.get_context().set_pending_edit(True)


def _edit_the_session_layer(_project_url: OmniUrl) -> None:
    """Author a prim in the open stage's session layer only."""
    Sdf.CreatePrimInLayer(omni.usd.get_context().get_stage().GetSessionLayer(), "/SessionLayerOnly")


def _edit_and_mute_a_sublayer(project_url: OmniUrl) -> Sdf.Layer:
    """Author a prim in one of the project's sublayers, then mute that sublayer, and return it.

    A muted layer is no longer held by the stage, so the caller keeps it, or Sdf drops it with its unsaved edit.
    """
    sublayer = Sdf.Layer.FindOrOpen((OmniUrl(project_url.parent_url) / "transfer_workflow_target.usda").path)
    Sdf.CreatePrimInLayer(sublayer, "/MutedSublayerPrim")
    omni.usd.get_context().get_stage().MuteLayer(sublayer.identifier)
    return sublayer


class TestStageCoreSetup(AsyncTestCase):
    """The undo history, unsaved-changes state and saving of a real project."""

    async def setUp(self):
        """Start from an empty undo history."""
        omni.kit.undo.clear_stack()
        self.setup = Setup("")

    async def tearDown(self):
        """Leave an empty undo history."""
        omni.kit.undo.clear_stack()
        self.setup = None

    async def test_undo_and_redo_while_the_undo_history_is_held_are_refused_until_the_hold_ends(self):
        """`Setup.undo` and `Setup.redo` take back and put back nothing while a multi-step edit holds the undo history,
        and work again once the hold ends."""
        async with open_test_project(_TEST_PROJECT):
            # Arrange
            _create_prims(_KEPT_PRIM_PATH, _UNDONE_PRIM_PATH)
            self.setup.undo()
            with Setup.holding_undo_history():
                # Act
                with self.assertRaises(UndoHistoryHeldError):
                    self.setup.undo()
                with self.assertRaises(UndoHistoryHeldError):
                    self.setup.redo()
                kept_while_held = _prim_exists(_KEPT_PRIM_PATH)
                undone_while_held = _prim_exists(_UNDONE_PRIM_PATH)
            redone_after = self.setup.redo()

            # Assert
            self.assertTrue(kept_while_held)
            self.assertFalse(undone_while_held)
            self.assertEqual(redone_after, 1)
            self.assertTrue(_prim_exists(_UNDONE_PRIM_PATH))

    async def test_a_failing_hold_subscriber_leaves_the_held_edit_result_and_error_unchanged(self):
        """A failing subscriber is logged. The edit inside the hold keeps its own result or error, and the start and end
        of nested holds each notify once."""
        # Arrange
        events = []

        def _failing(name: str) -> None:
            events.append(name)
            raise RuntimeError(f"{name} subscriber failed")

        held = Setup.subscribe_undo_history_held(lambda: _failing("held"))
        released = Setup.subscribe_undo_history_released(lambda: _failing("released"))

        # Act
        with mock.patch("lightspeed.trex.stage.core.shared.setup.carb.log_error") as log_error:
            with Setup.holding_undo_history(), Setup.holding_undo_history():
                pass  # A subscriber failure must not escape a hold whose edit succeeded.
            with self.assertRaises(ValueError) as raised, Setup.holding_undo_history():
                raise ValueError("edit failed")

        # Assert
        self.assertEqual(str(raised.exception), "edit failed")
        self.assertEqual(events, ["held", "released", "held", "released"])
        self.assertEqual(log_error.call_count, 4)
        self.assertFalse(Setup.is_undo_history_held())
        del held, released

    async def test_save_async_cancelled_finishes_the_save_before_raising(self):
        """A cancelled save reaches its caller only once the save is done, so a caller waiting on it outlasts the save."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange
            layer = _target_the_replacement_layer(project_url)
            _create_prims(_SAVED_PRIM_PATH)
            save = asyncio.ensure_future(self.setup.save_async())
            await asyncio.sleep(0)

            # Act
            save.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await save

            # Assert
            self.assertFalse(self.setup.has_dirty_layers())
            self.assertIsNotNone(Sdf.Layer.OpenAsAnonymous(layer.realPath).GetPrimAtPath(_SAVED_PRIM_PATH))

    async def test_save_async_without_an_open_project_raises(self):
        """Saving with no project open is refused."""
        # Arrange
        context = omni.usd.get_context()
        if context.can_close_stage():
            await context.close_stage_async()

        # Act
        with self.assertRaises(ValueError):
            await self.setup.save_async()

    async def test_wait_for_mute_records_after_a_mute_returns_once_the_root_layer_records_it(self):
        """Kit writes a mute into the root layer an update after the mute: the wait ends only once it has, so a save
        made after the wait keeps the mute."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange
            # The apps keep layer muteness in the root layer: lightspeed.event.save_global_muteness turns it on.
            get_layers().get_layers_state().set_muteness_scope(True)
            stage = omni.usd.get_context().get_stage()
            layer = Sdf.Layer.FindOrOpen((OmniUrl(project_url.parent_url) / "replacements.usda").path)
            # Muted as the mute route does it; Kit records the mute in the root layer on a later update.
            omni.kit.commands.execute("SetLayerMuteness", layer_identifier=layer.identifier, muted=True)

            # Act
            # The wait ends once Kit has written the record.
            await self.setup.wait_for_mute_records()

            # Assert
            # The root layer holds the mute, so a save made now keeps it.
            self.assertTrue(LayerUtils.get_layer_global_muteness(stage.GetRootLayer(), layer.identifier))

    async def test_has_dirty_layers_each_kind_of_change_counts_project_layer_changes_only(self):
        """Unsaved changes are those in the project's layers, muted ones included, not flags or the session layer."""
        cases = (
            ("pending-edit flag", _set_pending_edit_flag, False),
            ("session layer edit", _edit_the_session_layer, False),
            ("muted sublayer edit", _edit_and_mute_a_sublayer, True),
        )
        # A change function may return a layer the stage no longer holds, which must outlive the check.
        held_layers = []
        for title, make_change, expected in cases:
            with self.subTest(title=title):
                async with open_test_project(_TEST_PROJECT) as project_url:
                    # Arrange
                    held_layers.append(make_change(project_url))

                    # Act
                    dirty = self.setup.has_dirty_layers()

                    # Assert
                    self.assertEqual(dirty, expected)

    async def test_has_unsaved_changes_counts_kit_s_pending_edit_flag_that_has_dirty_layers_leaves_out(self):
        """A project switch counts Kit's pending-edit flag as unsaved changes, as it stands for changes such as render
        settings that no layer holds yet; auto-save's check, which writes only layers, does not."""
        async with open_test_project(_TEST_PROJECT) as project_url:
            # Arrange
            _set_pending_edit_flag(project_url)

            # Act
            unsaved, dirty = self.setup.has_unsaved_changes(), self.setup.has_dirty_layers()

            # Assert
            self.assertTrue(unsaved)
            self.assertFalse(dirty)
