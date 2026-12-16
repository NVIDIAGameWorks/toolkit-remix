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

__all__ = ["StageService"]

from http import HTTPStatus

import omni.kit.undo
from fastapi import Query
from lightspeed.trex.stage.core.shared import Setup, UndoHistoryHeldError
from omni.flux.service.factory import ServiceBase

from ....saving import auto_save_after, auto_saves
from .data_models import StageUnitsModel, UndoRedoResponseModel


class StageService(ServiceBase):
    """Expose the current stage's undo and redo history, and its units, through REST endpoints."""

    def __init__(self, context_name: str = ""):
        """
        A service class that provides the undo history of the current stage in a RestAPI.

        Args:
            context_name: The USD context name
        """

        self.__context_name = context_name
        self.__stage_core = Setup(context_name)

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for stage undo and redo operations."""
        return "/stage"

    def register_endpoints(self):
        """Register the stage undo, redo and units endpoints on this service's router."""
        context_name = self.__context_name

        @self.router.get(
            path="/units",
            operation_id="get_stage_units",
            description=(
                "Get the meters in one stage unit, as the game draws the project, and the up axis. Positions, moves "
                "and sizes in the Remix tools use these units."
            ),
            response_model=StageUnitsModel,
        )
        async def get_stage_units() -> StageUnitsModel:
            try:
                meters_per_unit, up_axis = self.__stage_core.get_stage_units()
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            return StageUnitsModel(meters_per_unit=meters_per_unit, up_axis=up_axis)

        @self.router.post(
            path="/undo",
            operation_id="undo_stage",
            description=(
                "Take back the newest steps of the Toolkit's undo history. A code-mode block is one step, and the "
                "user's edits in the Remix window are steps too: read back what it took."
            ),
            response_model=UndoRedoResponseModel,
        )
        @auto_save_after(context_name)
        async def undo_stage(
            steps: int = Query(1, ge=1, description="How many steps to take back."),
        ) -> UndoRedoResponseModel:
            try:
                return self.__undo_redo_response(self.__stage_core.undo(steps))
            except UndoHistoryHeldError as error:
                ServiceBase.raise_error(409, error)

        @self.router.post(
            path="/redo",
            operation_id="redo_stage",
            description=(
                "Put back the newest steps an undo took back. Any change to the project clears them, and so does any "
                "code-mode block."
            ),
            response_model=UndoRedoResponseModel,
        )
        @auto_save_after(context_name)
        async def redo_stage(
            steps: int = Query(1, ge=1, description="How many steps to put back."),
        ) -> UndoRedoResponseModel:
            try:
                return self.__undo_redo_response(self.__stage_core.redo(steps))
            except UndoHistoryHeldError as error:
                ServiceBase.raise_error(409, error)

    def __undo_redo_response(self, steps_applied: int) -> UndoRedoResponseModel:
        # With auto-save on, `auto_save_after` saves once the route returns.
        return UndoRedoResponseModel(
            steps_applied=steps_applied,
            can_undo=omni.kit.undo.can_undo(),
            can_redo=omni.kit.undo.can_redo(),
            saved=auto_saves() or not self.__stage_core.has_dirty_layers(),
        )
