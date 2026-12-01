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

from lightspeed.common.constants import COMPILED_REGEX_MESH_TO_INSTANCE_SUB
from omni.kit.test import AsyncTestCase

__all__ = ["TestConstants"]


class TestConstants(AsyncTestCase):
    """Test the patterns for Remix prim paths."""

    def test_capture_root_match_stops_at_first_complete_component(self):
        """Match one capture root and preserve the rest of the path."""
        cases = (
            ("/World/mesh_0AB745B8BEE1F16B", "/ref_1/mesh_BAC90CAA733B0859/Cube", "0AB745B8BEE1F16B"),
            ("/World/mesh_0AB745B8BEE1F16B", "/ref_1/mesh_0AB745B8BEE1F16B/Cube", "0AB745B8BEE1F16B"),
            ("/World/light_0AB745B8BEE1F16B_1_2", "/light_BAC90CAA733B0859", "0AB745B8BEE1F16B"),
            ("/World/inst_0AB745B8BEE1F16B_1_2", "", "0AB745B8BEE1F16B"),
            ("/World/mesh_0AB745B8BEE1F16B_backup/mesh_BAC90CAA733B0859", "/LogicGraph/Node", "BAC90CAA733B0859"),
            ("/World/mesh_0AB745B8BEE1F16B_1_2_backup/mesh_BAC90CAA733B0859_3_4", "/Cube", "BAC90CAA733B0859"),
            ("/World/copied_mesh_0AB745B8BEE1F16B/mesh_BAC90CAA733B0859", "/Cube", "BAC90CAA733B0859"),
            ("mesh_0AB745B8BEE1F16B", "/Cube", "0AB745B8BEE1F16B"),
            ("mesh_0AB745B8BEE1F16B", "/ref_1/mesh_BAC90CAA733B0859/Cube", "0AB745B8BEE1F16B"),
        )
        for prefix, suffix, capture_hash in cases:
            with self.subTest(path=prefix + suffix):
                # Arrange
                path = prefix + suffix

                # Act
                match = COMPILED_REGEX_MESH_TO_INSTANCE_SUB.match(path)

                # Assert
                result = (match[0], match[4], path[match.end() :]) if match else None
                self.assertEqual(result, (prefix, capture_hash, suffix))

    def test_capture_root_match_rejects_partial_component(self):
        """Reject a path with no complete capture component."""
        # Arrange
        path = "/World/mesh_0AB745B8BEE1F16B_1_2_backup/Cube"

        # Act
        match = COMPILED_REGEX_MESH_TO_INSTANCE_SUB.match(path)

        # Assert
        self.assertIsNone(match)
