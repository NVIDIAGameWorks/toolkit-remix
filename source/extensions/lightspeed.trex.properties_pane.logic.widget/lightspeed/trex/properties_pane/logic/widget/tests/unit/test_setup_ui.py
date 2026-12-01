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

from unittest.mock import patch

from lightspeed.trex.properties_pane.logic.widget import setup_ui
from lightspeed.trex.properties_pane.logic.widget.setup_ui import LogicPropertyWidget
from omni.kit.test import AsyncTestCase
from pxr import Usd

__all__ = ["TestLogicPropertyWidget"]


class TestLogicPropertyWidget(AsyncTestCase):
    """Test the scope of the graph relationship picker."""

    def test_relationship_picker_for_nested_graph_limits_targets_to_its_anchor(self):
        """Scope the picker to the inner asset, not to the outer capture mesh."""
        # Arrange
        stage = Usd.Stage.CreateInMemory()
        anchor_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B/ref_1/mesh_BAC90CAA733B0859_1_2"
        node_prim = stage.DefinePrim(f"{anchor_path}/LogicGraph/mesh_0123456789ABCDEF")
        widget = object.__new__(LogicPropertyWidget)

        # Act
        with (
            patch.object(setup_ui.og, "get_node_by_path", return_value=None),
            patch.object(setup_ui, "_get_prim_type_icons", return_value={}),
        ):
            metadata = widget._build_relationship_ui_metadata(node_prim, "inputs:target")

        # Assert
        self.assertEqual(metadata["path_patterns"], [anchor_path, f"{anchor_path}/**"])
