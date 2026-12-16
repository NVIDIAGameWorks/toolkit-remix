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

import uuid
from collections.abc import Sequence

from .enums import JobState
from .errors import JobError

__all__ = ["can_retry_job", "can_stop_job", "require_unique_graph_ids"]


def can_retry_job(state: JobState, error: JobError | None) -> bool:
    """Return whether a failed job stopped or exceeded its time limit."""
    return state is JobState.FAILED and error is not None and (error.timed_out or error.cancelled)


def can_stop_job(state: JobState, stop_requested: bool) -> bool:
    """Return whether a job runs and has no stop request."""
    return state is JobState.IN_PROGRESS and not stop_requested


def require_unique_graph_ids(graph_ids: Sequence[uuid.UUID]) -> tuple[uuid.UUID, ...]:
    """Return the graph identifiers in order, or reject duplicates."""
    graph_ids = tuple(graph_ids)
    if len(set(graph_ids)) != len(graph_ids):
        raise ValueError("Graph identifiers must be unique")
    return graph_ids
