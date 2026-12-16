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

import omni.kit.test
from omni.flux.utils.common import lights as _lights


class TestLights(omni.kit.test.AsyncTestCase):
    async def test_default_light_attributes_scale_sizes_with_the_stage_units(self):
        """Sizes scale with the stage's units, while the intensity and angle stay the same."""
        cases = [
            ("CylinderLight", 1.0, {"inputs:length": 10.0, "inputs:radius": 5.0, "inputs:intensity": 140}),
            ("DiskLight", 1.0, {"inputs:radius": 5.0, "inputs:intensity": 500}),
            ("DistantLight", 1.0, {"inputs:angle": 1.0, "inputs:intensity": 25}),
            ("RectLight", 1.0, {"inputs:width": 10.0, "inputs:height": 10.0, "inputs:intensity": 400}),
            ("SphereLight", 1.0, {"inputs:radius": 5.0, "inputs:intensity": 100}),
            ("CylinderLight", 0.01, {"inputs:length": 1000.0, "inputs:radius": 500.0, "inputs:intensity": 140}),
            ("DiskLight", 0.01, {"inputs:radius": 500.0, "inputs:intensity": 500}),
            ("DistantLight", 0.01, {"inputs:angle": 1.0, "inputs:intensity": 25}),
            ("RectLight", 0.01, {"inputs:width": 1000.0, "inputs:height": 1000.0, "inputs:intensity": 400}),
            ("SphereLight", 0.01, {"inputs:radius": 500.0, "inputs:intensity": 100}),
        ]

        for light_type, meters_per_unit, expected in cases:
            with self.subTest(title=f"{light_type} at {meters_per_unit} m per unit"):
                # Arrange

                # Act
                attributes = _lights.default_light_attributes(light_type, meters_per_unit)

                # Assert: sizes follow the stage's units; the angle and intensity do not.
                self.assertEqual(expected.keys(), attributes.keys())
                for name, value in expected.items():
                    self.assertAlmostEqual(value, attributes[name])
