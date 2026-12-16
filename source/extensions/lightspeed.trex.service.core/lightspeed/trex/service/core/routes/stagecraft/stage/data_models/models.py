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

__all__ = ["StageUnitsModel", "UndoRedoResponseModel"]

from omni.flux.service.shared import BaseServiceModel
from pydantic import Field


class UndoRedoResponseModel(BaseServiceModel):
    """What an undo or redo did, and what it left."""

    steps_applied: int = Field(description="How many steps were taken back or put back.")
    can_undo: bool = Field(description="Whether a step is left to take back.")
    can_redo: bool = Field(description="Whether a step is left to put back.")
    saved: bool = Field(
        description="Whether the project is saved. When false, the game shows the saved version until it is saved."
    )


class StageUnitsModel(BaseServiceModel):
    """The units of the stage, as the game draws the project."""

    meters_per_unit: float = Field(description="The meters in one stage unit.")
    up_axis: str = Field(description="The axis that points up: Y or Z.")
