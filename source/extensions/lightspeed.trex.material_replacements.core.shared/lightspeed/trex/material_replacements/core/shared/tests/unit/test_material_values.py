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

__all__ = ["TestMaterialValues"]

import math

from lightspeed.trex.material_replacements.core.shared.material_values import coerce, to_value
from omni.kit.test import AsyncTestCase
from pxr import Gf, Sdf

_PROPERTY = Sdf.Path("/RootNode/Looks/Material/Shader.inputs:value")
_ACCEPTED = (
    (Sdf.ValueTypeNames.Bool, True, True),
    (Sdf.ValueTypeNames.Float, 2, 2.0),
    (Sdf.ValueTypeNames.Int, -7, -7),
    (Sdf.ValueTypeNames.Color3f, [1, 0.5, 0], Gf.Vec3f(1, 0.5, 0)),
)
_REFUSED = (
    (Sdf.ValueTypeNames.Bool, 1, "takes bool values"),
    (Sdf.ValueTypeNames.Float, True, "takes float values"),
    (Sdf.ValueTypeNames.Float, "1", "takes float values"),
    (Sdf.ValueTypeNames.Float, math.nan, "takes float values"),
    (Sdf.ValueTypeNames.Float, 10**309, "takes float values"),
    (Sdf.ValueTypeNames.Float, 1e39, "takes float values"),
    (Sdf.ValueTypeNames.Int, 1.0, "takes int values"),
    (Sdf.ValueTypeNames.Int, 2**31, "takes int values"),
    (Sdf.ValueTypeNames.UChar, 1, "do not write"),
    (Sdf.ValueTypeNames.Double3, [1.0, 0.0, 0.0], "do not write"),
    (Sdf.ValueTypeNames.Color3f, [1.0, 0.0], "takes color3f values"),
    (Sdf.ValueTypeNames.Color3f, [1.0, 0.0, math.inf], "takes color3f values"),
    (Sdf.ValueTypeNames.Color3f, [1e39, 0, 0], "takes color3f values"),
    (Sdf.ValueTypeNames.Int2, [1.0, 2.0], "do not write"),
    (Sdf.ValueTypeNames.Matrix4d, [1.0], "do not write"),
    (Sdf.ValueTypeNames.FloatArray, [1.0], "do not write"),
    (Sdf.ValueTypeName(), 1.0, "do not write"),
)


class TestMaterialValues(AsyncTestCase):
    """Check isolated JSON and USD material value conversions."""

    async def test_coerce_matching_value_returns_input_usd_type(self):
        """Numbers round to float32 and lists become the input's float vector type."""
        for value_type, value, expected in _ACCEPTED:
            with self.subTest(value_type=str(value_type), value=value):
                # Arrange
                property_path = _PROPERTY

                # Act
                coerced = coerce(property_path, value_type, value)

                # Assert
                self.assertEqual((expected, type(expected)), (coerced, type(coerced)))

    async def test_coerce_wrong_kind_range_or_unsupported_type_refuses(self):
        """Wrong kinds, float32 overflow and unsupported USD types identify the refused property."""
        for value_type, value, reason in _REFUSED:
            with self.subTest(value_type=str(value_type), value=repr(value)[:30]):
                # Arrange
                property_path = _PROPERTY

                # Act
                with self.assertRaisesRegex(ValueError, reason) as refusal:
                    coerce(property_path, value_type, value)

                # Assert
                self.assertTrue(str(refusal.exception).startswith(str(property_path)))

    async def test_to_value_unsupported_or_nonfinite_value_returns_none(self):
        """Unsupported values and nonfinite scalar or vector components have no JSON form."""
        for value in (None, object(), math.nan, math.inf, Gf.Vec3f(1, math.inf, 0), list(range(5))):
            with self.subTest(value=value):
                # Arrange
                usd_value = value

                # Act
                result = to_value(usd_value)

                # Assert
                self.assertIsNone(result)
