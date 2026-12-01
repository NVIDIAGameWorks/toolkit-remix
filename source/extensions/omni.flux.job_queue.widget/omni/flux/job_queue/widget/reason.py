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

from collections.abc import Callable
from re import Match
from uuid import UUID

from .constants import UUID_TEXT_PATTERN

__all__ = ("format_reason",)


def format_reason(reason: str, is_job_id: Callable[[UUID], bool]) -> str:
    """Replace known job IDs and keep unrelated identifiers in a stored reason.

    Args:
        reason: Text for a tooltip or result notification.
        is_job_id: Test whether the queue contains a job with the candidate ID.

    Returns:
        Reason with known job IDs replaced by readable text.
    """

    def replace_job_id(match: Match[str]) -> str:
        """Replace the matched UUID only if it identifies a job."""
        identifier = match.group()
        return "another job" if is_job_id(UUID(identifier)) else identifier

    return UUID_TEXT_PATTERN.sub(replace_job_id, reason)
