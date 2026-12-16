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

__all__ = ["JOB_REQUEST_TIMEOUT", "refusal_reasons", "wait_for_job"]

import asyncio
from collections.abc import Callable
from uuid import UUID

from omni.flux.utils.common.api import send_request
from requests import Response

JOB_REQUEST_TIMEOUT = 5


def refusal_reasons(response: Response) -> str:
    """Read a FastAPI refusal without including the echoed request body.

    Args:
        response: Raw HTTP response with a string or list of validation errors in its JSON ``detail`` field.

    Returns:
        The refusal message or a list of field locations and messages as text.
    """
    detail = response.json()["detail"]
    if isinstance(detail, str):
        return detail
    return "; ".join(f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in detail)


async def wait_for_job(
    jobs_endpoint: str, job_id: str | UUID, predicate: Callable[[dict], bool], *, timeout: float = 60
) -> dict:
    """Wait for a job to report the required state.

    Args:
        jobs_endpoint: REST path to the queue.
        job_id: Job identifier.
        predicate: Condition to check against each job response.
        timeout: Maximum time in seconds to wait for the condition.

    Returns:
        First job response that meets the condition.

    Raises:
        TimeoutError: If the job does not meet the condition in time.
        RuntimeError: If the job request fails.
    """
    endpoint = f"{jobs_endpoint}/{job_id}"
    details = None
    try:
        async with asyncio.timeout(timeout):
            details = await send_request("GET", endpoint, timeout=JOB_REQUEST_TIMEOUT)
            while not predicate(details):
                details = await send_request("GET", f"{endpoint}?wait_seconds=1", timeout=JOB_REQUEST_TIMEOUT)
    except TimeoutError as error:
        raise TimeoutError(f"Job {job_id} did not reach the required state: {details}") from error
    except RuntimeError as error:
        raise RuntimeError(f"Could not read job {job_id}. Last response: {details}") from error
    return details
