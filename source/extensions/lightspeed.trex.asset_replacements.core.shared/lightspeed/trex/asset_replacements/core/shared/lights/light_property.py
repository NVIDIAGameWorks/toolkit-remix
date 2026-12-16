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

__all__ = ["LightProperty"]

import dataclasses
import math

from omni.flux.utils.common.lights import LightTypes
from pxr import Sdf

# The 32-bit float maximum: the game's bound for a property it does not bound closer.
_FLOAT_MAX = 3.4028234663852886e38
# UsdLux 21.05 added this prefix; older captures author the names without it.
_INPUTS_PREFIX = "inputs:"

LightPropertyValue = float | bool | tuple[float, float, float]


@dataclasses.dataclass(frozen=True)
class LightProperty:
    """How the game reads one light property (`rtx_lights_data.h` `LIST_LIGHT_CONSTANTS`)."""

    usd_name: str
    value_type: Sdf.ValueTypeName
    default: LightPropertyValue
    light_types: frozenset[LightTypes]
    minimum: float = -_FLOAT_MAX
    maximum: float = _FLOAT_MAX

    @property
    def legacy_name(self) -> str:
        """The name without `inputs:`, which the game reads when no layer authors the prefixed one."""
        return self.usd_name.removeprefix(_INPUTS_PREFIX)

    def read(self, stored: object, stored_type: Sdf.ValueTypeName) -> LightPropertyValue | None:
        """Get a stored value as the game reads it: None for a value block or a value of another USD type."""
        if isinstance(stored, Sdf.ValueBlock) or stored_type.type != self.value_type.type:
            return None
        if self.value_type == Sdf.ValueTypeNames.Color3f:
            return float(stored[0]), float(stored[1]), float(stored[2])
        return stored

    def clamp(self, value: LightPropertyValue) -> LightPropertyValue:
        """Clamp a value to the game's range; NaN reads as 0, as the game zeroes it."""
        if self.value_type == Sdf.ValueTypeNames.Bool:
            return value
        if self.value_type == Sdf.ValueTypeNames.Color3f:
            if any(math.isnan(component) for component in value):
                return 0.0, 0.0, 0.0
            return tuple(min(max(component, self.minimum), self.maximum) for component in value)
        return 0.0 if math.isnan(value) else min(max(value, self.minimum), self.maximum)

    def is_in_range(self, value: LightPropertyValue) -> bool:
        """Get whether the game uses a value unclamped; NaN and infinity never are."""
        if self.value_type == Sdf.ValueTypeNames.Bool:
            return True
        components = value if self.value_type == Sdf.ValueTypeNames.Color3f else (value,)
        return all(self.minimum <= component <= self.maximum for component in components)
