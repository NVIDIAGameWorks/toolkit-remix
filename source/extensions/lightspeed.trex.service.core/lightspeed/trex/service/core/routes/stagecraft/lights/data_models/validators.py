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

__all__ = ["LightsValidators"]

from collections import Counter

from lightspeed.trex.asset_replacements.core.shared.lights import LightsCore
from pydantic import Field
from pydantic.fields import FieldInfo

from ...validators import StageCraftValidators


class LightsValidators:
    """Validate the shape of light requests; the lights core checks what the game would use."""

    @staticmethod
    def ranged_field(name: str, description: str) -> FieldInfo:
        """Build an optional light property field, bounded to the range the game uses."""
        light_property = LightsCore.get_property(name)
        return Field(
            None, ge=light_property.minimum, le=light_property.maximum, allow_inf_nan=False, description=description
        )

    @staticmethod
    def are_light_paths(light_paths: list[str], context_name: str) -> list[str]:
        """
        Require an open project and absolute prim paths, each given once.

        Raises:
            ValueError: No project is open, or a path is not absolute or is repeated; the first ten repeats are named.
        """
        StageCraftValidators.project_is_open(context_name)
        for light_path in light_paths:
            StageCraftValidators.is_prim_path(light_path)
        repeated = sorted(light_path for light_path, count in Counter(light_paths).items() if count > 1)
        if repeated:
            raise ValueError(f"Each light can be listed once: {LightsCore.join_problems(repeated)}.")
        return light_paths
