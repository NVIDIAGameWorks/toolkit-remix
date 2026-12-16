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
import contextlib
import math
from collections.abc import Callable, Iterator

import carb
import omni.kit.undo
import omni.kit.window.file
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.layer_manager.core.data_models import LayerType
from omni.flux.utils.common import Event, EventSubscription
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.kit.usd.layers import LayerEventType, LayerUtils, get_layers, layer_event_name
from pxr import UsdGeom

from .cancellation import outlast_cancellation

# A capture's meters per unit is the runtime's scene scale, game units per centimeter.
_METERS_PER_CENTIMETER = 0.01


def _isolated(callback: Callable[[], None]) -> Callable[[], None]:
    """Log a hold subscriber failure, so it cannot replace the result or the error of the edit that holds the history."""

    def isolated_callback() -> None:
        try:
            callback()
        except Exception as error:  # noqa: BLE001 - arbitrary subscribers must not fail the held edit.
            carb.log_error(f"Undo history hold subscriber failed: {error}")

    return isolated_callback


class UndoHistoryHeldError(RuntimeError):
    """Undo or Redo was refused: an edit of several steps, such as a code-mode block, holds the undo history."""


class Setup:
    """The undo history, unsaved changes, saving and units of the project open in one USD context."""

    # Kit has one undo history for the whole app, so a hold covers every context.
    _undo_holds = 0
    _undo_history_held = Event(copy=True)
    _undo_history_released = Event(copy=True)

    def __init__(self, context_name: str):
        """Work on one USD context.

        Args:
            context_name: The USD context the project is open in.
        """
        self._default_attr = {}
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)
        self._context_name = context_name

    @classmethod
    @contextlib.contextmanager
    def holding_undo_history(cls) -> Iterator[None]:
        """Refuse Undo and Redo while the caller builds one undo step out of several edits, such as a code-mode block.

        Kit has one undo group for the whole app, so an Undo or Redo then would split that step.
        """
        cls._undo_holds += 1
        try:
            if cls._undo_holds == 1:
                cls._undo_history_held()
            yield
        finally:
            cls._undo_holds -= 1
            if not cls._undo_holds:
                cls._undo_history_released()

    @classmethod
    def is_undo_history_held(cls) -> bool:
        """Return whether a multi-step edit holds the shared undo history."""
        return cls._undo_holds > 0

    @classmethod
    def subscribe_undo_history_held(cls, callback: Callable[[], None]) -> EventSubscription:
        """Subscribe when the first undo history hold starts. Retain the returned subscription."""
        return EventSubscription(cls._undo_history_held, _isolated(callback))

    @classmethod
    def subscribe_undo_history_released(cls, callback: Callable[[], None]) -> EventSubscription:
        """Subscribe after the last undo history hold ends. Retain the returned subscription."""
        return EventSubscription(cls._undo_history_released, _isolated(callback))

    def undo(self, steps: int = 1) -> int:
        """Take back up to `steps` steps of the undo history, newest first, as the Remix window's Undo does.

        Args:
            steps: How many steps to take back.

        Returns:
            How many steps were taken back, fewer than asked when the history ran out.

        Raises:
            UndoHistoryHeldError: An edit of several steps holds the undo history; nothing was taken back.
        """
        self._refuse_while_held()
        applied = 0
        while applied < steps and omni.kit.undo.undo():
            applied += 1
        return applied

    def redo(self, steps: int = 1) -> int:
        """Put back up to `steps` steps that undo took, newest first, as the Remix window's Redo does.

        Args:
            steps: How many steps to put back.

        Returns:
            How many steps were put back, fewer than asked when the redo history ran out.

        Raises:
            UndoHistoryHeldError: An edit of several steps holds the undo history; nothing was put back.
        """
        self._refuse_while_held()
        applied = 0
        while applied < steps and omni.kit.undo.redo():
            applied += 1
        return applied

    def save(self, on_save_done: Callable[[bool, str], None] = None):
        omni.kit.window.file.save(on_save_done=on_save_done)

    def save_as(self, on_save_done: Callable[[bool, str], None] = None):
        omni.kit.window.file.save_as(False, on_save_done=on_save_done)

    @classmethod
    def _refuse_while_held(cls) -> None:
        if cls._undo_holds:
            raise UndoHistoryHeldError("A multi-step edit is running. Undo and Redo work again when it finishes.")

    def has_dirty_layers(self) -> bool:
        """Whether a layer of the open project has changes that a save would write."""
        context = omni.usd.get_context(self._context_name)
        stage = context.get_stage() if context else None
        if not stage:
            return False
        # The layers a save writes, not the context's pending-edit flag: other code raises that flag directly with
        # `set_pending_edit`, whether or not a layer changed. Kit walks the sublayer tree, so a muted layer counts too.
        return bool(omni.usd.get_dirty_layers(stage))

    def has_unsaved_changes(self) -> bool:
        """Whether the open project has changes a project switch would lose: a layer with unsaved edits, or Kit's
        pending-edit flag, which also stands for changes Kit writes into the root layer only when it saves, such as
        render settings.

        Saving layers one by one leaves the flag up, so only a project save clears this. Auto-save, which writes layers,
        asks `has_dirty_layers` instead.
        """
        context = omni.usd.get_context(self._context_name)
        stage = context.get_stage() if context else None
        return bool(stage) and (bool(omni.usd.get_dirty_layers(stage)) or context.has_pending_edit())

    def get_stage_units(self) -> tuple[float, str]:
        """Get the meters in one stage unit, as the game draws the project, and the up axis.

        A capture stores the runtime's scene scale, game units per centimeter, as its meters per unit, and a project
        copies it. While the stage carries that value, one unit is `0.01 / value` meters. Any other value is as authored.

        Raises:
            ValueError: No project is open.
        """
        context = omni.usd.get_context(self._context_name)
        stage = context.get_stage() if context else None
        if not stage:
            raise ValueError("No project is open.")
        meters_per_unit = UsdGeom.GetStageMetersPerUnit(stage)
        capture = LayerManagerCore(context_name=self._context_name).get_layer_of_type(LayerType.capture)
        if capture and capture.pseudoRoot.HasInfo(UsdGeom.Tokens.metersPerUnit):
            scene_scale = capture.pseudoRoot.GetInfo(UsdGeom.Tokens.metersPerUnit)
            if scene_scale > 0 and math.isclose(meters_per_unit, scene_scale):
                meters_per_unit = _METERS_PER_CENTIMETER / scene_scale
        return meters_per_unit, UsdGeom.GetStageUpAxis(stage)

    async def wait_for_mute_records(self) -> None:
        """Wait until Kit writes each layer's mute into the root layer, which it does an update after the mute.

        Raises:
            RuntimeError: Kit did not write the mute records in time.
        """
        stage = omni.usd.get_context(self._context_name).get_stage()
        layers = get_layers(self._context_name)
        if not stage or not layers or not layers.get_layers_state().is_muteness_global():
            return
        root = stage.GetRootLayer()

        def pending() -> bool:
            return any(
                LayerUtils.get_layer_global_muteness(root, layer) != stage.IsLayerMuted(layer)
                for layer in LayerUtils.get_all_sublayers(stage)
            )

        try:
            async with asyncio.timeout(5):
                while pending():
                    await get_eventdispatcher().next_event(
                        layer_event_name(LayerEventType.MUTENESS_STATE_CHANGED), filter=layers.get_event_key()
                    )
        except TimeoutError as error:
            raise RuntimeError("Kit did not write the layer mute state into the project in time.") from error

    async def save_async(self) -> None:
        """Save every layer of the open project that has unsaved changes.

        A cancelled save still finishes before the cancellation reaches the caller, so the caller does not move on while
        Kit still writes the files.

        Raises:
            ValueError: No project is open.
            RuntimeError: Kit could not save the project. The message is Kit's.
        """
        context = omni.usd.get_context(self._context_name)
        if not context or not context.get_stage():
            raise ValueError("No project is open.")
        # Cancelling the await does not stop Kit's save, which goes on writing the stage.
        save = asyncio.ensure_future(context.save_stage_async())
        try:
            saved, error, *_ = await asyncio.shield(save)
        except asyncio.CancelledError:
            await outlast_cancellation(save)
            raise
        if not saved:
            raise RuntimeError(error or "The project could not be saved.")

    def destroy(self):
        _reset_default_attrs(self)
