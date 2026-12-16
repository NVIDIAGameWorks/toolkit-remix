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

__all__ = ["NewLight"]

import dataclasses

from omni.flux.utils.common.lights import LightTypes

from .light_values import LightValues


@dataclasses.dataclass(frozen=True)
class NewLight:
    """A light to add under a prim; no name means the type's name, and values override the window's defaults."""

    parent_path: str
    light_type: LightTypes
    name: str | None = None
    values: LightValues = dataclasses.field(default_factory=LightValues)
