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

__all__ = ("TestTransport",)

import itertools
import os
import tempfile
from pathlib import Path
from unittest import mock

from lightspeed.trex.mcp.core.runtime import transport
from omni.kit.test import AsyncTestCase

_LOG_PREFIX = "[12:00:00.000] info:  "
# The name the runtime gives its log.
_LOG_FILE_NAME = "remix-dxvk.log"


class TestTransport(AsyncTestCase):
    """The log lookup, tailing and matching that the tool's tests, whose game answers at once, do not reach."""

    async def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_path = Path(self.temp_dir.name) / _LOG_FILE_NAME
        self.log_path.write_text("", encoding="utf-8")

    async def tearDown(self):
        self.temp_dir.cleanup()

    def _append(self, text: str):
        """Append raw text to the fake runtime log."""
        with open(self.log_path, "a", encoding="utf-8", newline="") as handle:
            handle.write(text)

    async def test_extract_payload_matches_only_the_exact_request_id(self):
        # Arrange
        line = f'{_LOG_PREFIX}RemixVisibleSet id=42 {{"file":"a.json"}}'

        # Act
        exact = transport.extract_payload(line, 42)
        shared_prefix = transport.extract_payload(line, 4)

        # Assert
        self.assertEqual(exact, '{"file":"a.json"}')
        self.assertIsNone(shared_prefix)

    async def test_read_new_lines_partial_last_line_waits_for_newline(self):
        # Arrange
        self._append("first\nsecond-without-newline")

        # Act
        lines, offset = transport.read_new_lines(str(self.log_path), 0)

        # Assert
        self.assertEqual(lines, ["first"])
        self.assertEqual(offset, len("first\n"))

    async def test_read_new_lines_truncated_log_restarts_from_start(self):
        # Arrange
        self._append("after-relaunch\n")

        # Act
        lines, offset = transport.read_new_lines(str(self.log_path), 10_000)

        # Assert
        self.assertEqual(lines, ["after-relaunch"])
        self.assertEqual(offset, len("after-relaunch\n"))

    async def test_request_snapshot_answer_written_before_request_is_not_reused(self):
        # Arrange
        # The log already answers the id this request will use, as an earlier session would leave it.
        self._append(f'{_LOG_PREFIX}RemixVisibleSet id=6 {{"file":"a.json"}}\n')

        # Act
        with mock.patch.multiple(
            transport,
            _request_ids=itertools.count(5),
            _find_trigger_window=mock.Mock(return_value=1),
            _find_log_path=mock.Mock(return_value=str(self.log_path)),
            _post_request=mock.Mock(return_value=True),
        ):
            body, reason = transport.request_snapshot(timeout_s=0.05)

        # Assert
        self.assertIsNone(body)
        self.assertIn("did not answer", reason)

    async def test_find_log_path_searches_above_the_game_unless_the_override_holds_a_log(self):
        # Arrange
        game = Path(self.temp_dir.name) / "game"
        game_log = game / "rtx-remix" / "logs" / _LOG_FILE_NAME
        game_log.parent.mkdir(parents=True)
        game_log.write_text("", encoding="utf-8")
        empty = Path(self.temp_dir.name) / "empty"
        empty.mkdir()
        bridge = str(game / "bin" / ".trex" / "NvRemixBridge.exe")
        # For each case: the game's executable, `DXVK_LOG_PATH` in the Toolkit's environment, and the log found.
        cases = {
            "bridged game": (bridge, None, str(game_log)),
            "override with a log": (bridge, self.temp_dir.name, str(self.log_path)),
            "override without a log": (bridge, str(empty), str(game_log)),
            "log too far above the game": (str(game / "1" / "2" / "3" / "4" / "5" / "game.exe"), None, None),
        }

        for name, (image, override, expected) in cases.items():
            with self.subTest(name):
                environment = {"DXVK_LOG_PATH": override} if override else {}

                # Act
                with (
                    mock.patch.object(transport, "_game_image_path", return_value=image),
                    mock.patch.dict(os.environ, environment),
                ):
                    if not override:
                        os.environ.pop("DXVK_LOG_PATH", None)
                    found = transport._find_log_path(1)

                # Assert
                self.assertEqual(found, expected)
