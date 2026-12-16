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

__all__ = ["ProjectInfoModel", "RecentProjectsResponseModel"]

from omni.flux.service.shared import BaseServiceModel
from pydantic import Field


class ProjectInfoModel(BaseServiceModel):
    """A project opened before, with the game and capture it was set up for."""

    path: str = Field(description="The project file.")
    game: str | None = Field(default=None, description="The game the project mods.")
    capture: str | None = Field(default=None, description="The capture the project was set up with.")


class RecentProjectsResponseModel(BaseServiceModel):
    """The projects opened most recently."""

    projects: list[ProjectInfoModel] = Field(description="The projects, newest first.")
