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

__all__ = ["outlast_cancellation"]

import asyncio
import contextlib

import carb


async def outlast_cancellation(task: asyncio.Future) -> None:
    """Wait until `task` is done, however often the waiting is cancelled.

    For a caller that must not move on while work it started still runs, such as a save Kit goes on writing. A
    request's cancel scope keeps cancelling until the request ends, so suppressing one cancellation is not enough. A
    cancelled caller cannot report a failure of the task, so the failure goes to the log.

    Args:
        task: The work to wait for.
    """
    while not task.done():
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait({task})
    if not task.cancelled() and (error := task.exception()) is not None:
        carb.log_warn(f"Work that outlived its caller's cancellation failed: {error!r}")
