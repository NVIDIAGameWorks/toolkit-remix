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

from unittest.mock import AsyncMock, Mock, patch

from omni.flux.layer_tree.usd.widget import LayerTreeWidget
from omni.kit.test import AsyncTestCase


class TestLayerTreeWidget(AsyncTestCase):
    """Test framing control flow without constructing live UI."""

    async def test_frame_edit_target_stage_closes_during_loading_stops_polling(self):
        """Finish pending framing when the stage closes before publication completes."""
        # Arrange
        widget = Mock(
            spec=LayerTreeWidget, _visible=True, _model=Mock(stage=object()), _loading_frame=Mock(visible=True)
        )
        widget._layer_tree_widget = Mock(
            wait_for_model_change_sync=AsyncMock(side_effect=lambda: setattr(widget._model, "stage", None)),
            frame_items=AsyncMock(),
        )
        update = AsyncMock(side_effect=[None, AssertionError("Framing polled again after the stage closed")])
        with patch(
            "omni.flux.layer_tree.usd.widget.setup_ui.kit.app.get_app", return_value=Mock(next_update_async=update)
        ):
            # Act
            await LayerTreeWidget.frame_edit_target(widget)

        # Assert
        self.assertIsNone(widget._model.stage)
        update.assert_awaited_once()
        widget._layer_tree_widget.frame_items.assert_not_awaited()
