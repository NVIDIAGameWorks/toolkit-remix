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

from asyncio import CancelledError, Event, get_running_loop, wait_for
from contextlib import suppress
from unittest.mock import AsyncMock, Mock, patch

from omni.flux.layer_tree.usd.widget import LayerTreeWidget
from omni.flux.layer_tree.usd.widget import setup_ui as _setup_ui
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

    async def test_refresh_started_keeps_selection_when_earlier_restore_is_pending(self):
        """Keep the saved row selection when a refresh starts while the previous refresh's restore is waiting."""
        # Arrange
        root_identifier = "root"
        root_item = Mock(data={"layer": Mock(identifier=root_identifier)})
        widget = LayerTreeWidget.__new__(LayerTreeWidget)
        widget._loading_frame = Mock()
        widget._layer_tree_widget = Mock(selection=[root_item])
        widget._model = Mock(edit_target_layer=None, get_item_children=Mock(return_value=[root_item]))
        widget._delegate = Mock()
        widget._hide_create_insert_buttons = True
        widget._selection = {root_identifier}
        widget._tree_expanded = {}
        widget._expansion_default = True
        widget._select_edit_target_on_refresh = False
        widget._ignore_selection_updates = False
        widget._refresh_selection_pending = False
        widget._refresh_task = None

        # Each frame wait blocks until the test releases it, so the restore can be held at a chosen wait.
        frames = []
        frame_requested = Event()

        async def next_update_async():
            frame = get_running_loop().create_future()
            frames.append(frame)
            frame_requested.set()
            await frame

        async def wait_for_frame_request(count: int):
            while len(frames) < count:
                frame_requested.clear()
                await wait_for(frame_requested.wait(), timeout=1)

        fake_kit = Mock(app=Mock(get_app=Mock(return_value=Mock(next_update_async=next_update_async))))
        with patch.object(_setup_ui, "kit", fake_kit):
            # Act
            widget._on_model_refresh(True)
            widget._on_model_refresh(False)
            earlier_restore = widget._refresh_task
            await wait_for_frame_request(1)
            frames[0].set_result(None)
            # Hold the restore at the wait just before it applies the selection, as in the CI failure.
            await wait_for_frame_request(2)
            widget._on_model_refresh(True)
            if not frames[1].done():
                frames[1].set_result(None)
            with suppress(CancelledError):
                await earlier_restore
            widget._layer_tree_widget.selection = []
            widget.on_selection_changed([])

        # Assert
        self.assertTrue(widget._refresh_selection_pending)
        self.assertEqual({root_identifier}, widget._selection)
