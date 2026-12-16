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

__all__ = ["coerce", "require_declared", "to_value"]

import math
import struct

from pxr import Gf, Sdf, UsdShade

from .data_models.models import MaterialValue

_INTEGER_RANGES = {"int": (-(2**31), 2**31 - 1)}
_VECTORS = (Gf.Vec2f, Gf.Vec3f, Gf.Vec4f)


def coerce(
    property_path: Sdf.Path, value_type: Sdf.ValueTypeName, value: MaterialValue
) -> bool | int | float | Gf.Vec2f | Gf.Vec3f | Gf.Vec4f:
    """Convert a material value to its input's USD type, rounding finite numbers to float32.

    Raises:
        ValueError: The input's type is unsupported, or the value has the wrong kind, length or range.
    """
    kind = str(value_type)
    native = value_type.defaultValue if value_type else None
    if kind == "bool" and type(value) is bool:
        return value
    if kind in _INTEGER_RANGES and type(value) is int:
        minimum, maximum = _INTEGER_RANGES[kind]
        if minimum <= value <= maximum:
            return value
    if kind == "float" and type(value) in (int, float) and _is_finite(value):
        # The command verifies exact equality against USD's float32 storage.
        return struct.unpack("f", struct.pack("f", float(value)))[0]
    if (
        isinstance(native, _VECTORS)
        and type(value) is list
        and len(value) == len(native)
        and all(type(component) in (int, float) and _is_finite(component) for component in value)
    ):
        return type(native)(*(float(component) for component in value))
    if kind in ("bool", "float", *_INTEGER_RANGES) or isinstance(native, _VECTORS):
        raise ValueError(f"{property_path} takes {kind} values, not {value!r}")
    raise ValueError(f"{property_path} holds a {kind or 'type'} these tools do not write: use the Remix window")


def require_declared(property_path: Sdf.Path, value: MaterialValue, metadata: dict) -> None:
    """Refuse a number or vector component outside the input's MDL hard range, or a number not one of its choices.

    The material panel lists only the declared choices and clamps single numbers and color channels to the hard range,
    but does not clamp other vectors, such as texture_scale; the API refuses every value outside the declared range.
    Soft ranges are not checked.

    Args:
        property_path: The shader input.
        value: The value as sent.
        metadata: The input's shader metadata, as ShaderInfoAPI gives it.

    Raises:
        ValueError: The value is outside the input's hard range or is not one of its choices.
    """
    if type(value) not in (int, float, list):
        return
    sdr_metadata = metadata.get(UsdShade.Tokens.sdrMetadata) or {}
    options = sdr_metadata.get("options")
    if options and type(value) is not list:
        # The panel's list writes the position of the chosen name
        if isinstance(options, str):
            names = [option.split(":")[0] for option in options.split("|")]
        else:
            names = [name for name, _ in options]
        if value not in range(len(names)):
            choices = ", ".join(f"{index} ({name})" for index, name in enumerate(names))
            raise ValueError(f"{property_path} takes one of {choices}, not {value!r}")
        return
    hard_range = sdr_metadata.get("hard_range") or (metadata.get(Sdf.AttributeSpec.CustomDataKey) or {}).get("range")
    if not isinstance(hard_range, dict):
        return
    minimum, maximum = hard_range.get("min"), hard_range.get("max")
    # A vector's range holds one bound per component
    components = value if type(value) is list else [value]
    minimums = minimum if isinstance(minimum, (list, tuple)) else [minimum] * len(components)
    maximums = maximum if isinstance(maximum, (list, tuple)) else [maximum] * len(components)
    if any(
        (_is_number(low) and component < low) or (_is_number(high) and component > high)
        for component, low, high in zip(components, minimums, maximums)
    ):
        raise ValueError(f"{property_path} takes values from {minimum} to {maximum}, not {value!r}")


def to_value(value: object) -> MaterialValue | None:
    """Convert a USD value to its JSON form, or None for unsupported or nonfinite values."""
    if isinstance(value, Sdf.AssetPath):
        return value.resolvedPath or value.path
    if isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    try:
        components = [float(component) for component in value]
    except (TypeError, ValueError):
        return None
    return components if len(components) <= 4 and all(math.isfinite(component) for component in components) else None


def _is_finite(number: int | float) -> bool:
    """Return whether a number is finite at the float32 precision the game reads."""
    try:
        return math.isfinite(struct.unpack("f", struct.pack("f", float(number)))[0])
    except OverflowError:
        return False


def _is_number(bound: object) -> bool:
    """Return whether a range bound is a number, as the panel clamps only to numeric bounds."""
    return type(bound) in (int, float)
