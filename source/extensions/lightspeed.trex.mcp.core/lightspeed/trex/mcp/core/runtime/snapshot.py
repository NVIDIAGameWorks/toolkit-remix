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

# The members of the runtime's snapshot that the tool reads, as dxvk-remix `documentation/AgenticRemix.md` describes
# them. Validating an answer against these models once is what lets the code that reads it trust every value. The
# runtime omits an optional member rather than writing null, and writes a float that is NaN or infinite as null.

__all__ = ["InstanceModel", "SnapshotEntryModel", "SnapshotModel"]

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

# A hash, which the runtime writes in lowercase hex and capture prim names hold in uppercase.
_Hash = Annotated[str, StringConstraints(to_upper=True)]
# A 4 by 4 matrix in column-major order.
_Matrix = Annotated[list[float | None], Field(min_length=16, max_length=16)]
# A rect on screen as [left, bottom, right, top], from -1 to 1 with +y up.
_Rect = Annotated[list[float], Field(min_length=4, max_length=4)]


class _RuntimeModel(BaseModel):
    """A part of the snapshot, read by the camelCase names the runtime writes. Members not named here are ignored."""

    model_config = ConfigDict(alias_generator=to_camel)


class _HashInfoModel(_RuntimeModel):
    """The original draw call's identity, which holds even for a replaced draw, as capture prim names spell it."""

    mesh_hash: _Hash
    material_hash: _Hash


class _ReplacementModel(_RuntimeModel):
    """The prim of the mod's replacement the runtime draws, when it draws one."""

    prim_path: str | None = None


class _TransformModel(_RuntimeModel):
    """Where the instance is in the game world."""

    world: _Matrix | None = None


class _FlagsModel(_RuntimeModel):
    """Whether the instance is part of the player's third-person model."""

    is_player_model: bool = False


class _ViewModelModel(_RuntimeModel):
    """Whether the instance is the player's first-person view model."""

    is_view_model: bool = False


class InstanceModel(_RuntimeModel):
    """One renderer instance."""

    instance_id: int | None = None
    hash_info: _HashInfoModel
    age_frames: int
    category_flags: int
    flags: _FlagsModel = Field(default_factory=_FlagsModel)
    replacement: _ReplacementModel = Field(default_factory=_ReplacementModel)
    transform: _TransformModel = Field(default_factory=_TransformModel)
    view_model: _ViewModelModel = Field(default_factory=_ViewModelModel)


class _DrawnModel(_RuntimeModel):
    """The rect that holds the pixels the frame drew the instance in. Absent when it drew none."""

    rect_ndc: _Rect | None = None


class _ScreenModel(_RuntimeModel):
    """Where the instance is on screen. `surfaces` are its values in the surface-index image."""

    distance: float | None = None
    drawn: _DrawnModel = Field(default_factory=_DrawnModel)
    surfaces: list[int] = Field(default_factory=list)


class SnapshotEntryModel(_RuntimeModel):
    """An instance and where it is on screen."""

    instance: InstanceModel
    screen: _ScreenModel = Field(default_factory=_ScreenModel)


class _CenterModel(_RuntimeModel):
    """What the center of the screen shows. `hit` is absent when it shows no geometry."""

    hit: SnapshotEntryModel | None = None


class SnapshotModel(_RuntimeModel):
    """The runtime's answer. `center` is absent, with the frame's image, when it could not read the frame back."""

    total_instances: int
    instances: list[SnapshotEntryModel]
    center: _CenterModel = Field(default_factory=_CenterModel)
