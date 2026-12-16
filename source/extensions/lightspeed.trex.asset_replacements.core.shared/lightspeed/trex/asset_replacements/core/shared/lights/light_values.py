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

__all__ = ["LightValues"]

import dataclasses


@dataclasses.dataclass(frozen=True)
class LightValues:
    """The light properties the game reads. None is a property the light's type does not have, or one a write keeps."""

    intensity: float | None = None
    exposure: float | None = None
    color: tuple[float, float, float] | None = None
    enable_color_temperature: bool | None = None
    color_temperature: float | None = None
    radius: float | None = None
    width: float | None = None
    height: float | None = None
    length: float | None = None
    angle: float | None = None
    shaping_cone_angle: float | None = None
    shaping_cone_softness: float | None = None
    shaping_focus: float | None = None
    volumetric_radiance_scale: float | None = None
