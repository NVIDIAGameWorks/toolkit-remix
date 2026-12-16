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

__all__ = [
    "AUTO_SAVE_SETTING",
    "JobSaveError",
    "auto_save_after",
    "auto_saves",
    "save_project",
    "save_stagecraft_project",
    "subscribe_job_auto_save",
]

import asyncio
import functools
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any

from carb.settings import get_settings
from lightspeed.trex.asset_pipeline.core.jobs.apply_stage_target import ApplyStageTarget
from lightspeed.trex.stage.core.shared import Setup, outlast_cancellation
from omni.flux.job_queue.core.handlers import get_apply_executor
from omni.flux.job_queue.core.job import ApplyBinding
from omni.flux.service.factory import ServiceBase
from omni.flux.utils.common import EventSubscription
from omni.usd import get_context, get_dirty_layers

AUTO_SAVE_SETTING = "/exts/lightspeed.trex.service.core/service_auto_save"
_SERVICES_SETTING = "/exts/lightspeed.trex.service.core/services"
_SAVE_ERROR = "The change was applied, but saving the project failed: {error}"


class JobSaveError(RuntimeError):
    """Report a save failure after a successful queue Apply operation."""


def subscribe_job_auto_save() -> EventSubscription:
    """Save the project after a stage-backed queue Apply or Revert if auto-save is on.

    Returns:
        Subscription that the service extension must retain.
    """

    async def save_after_job(binding: ApplyBinding) -> None:
        """Save the job target after its Apply state commits."""
        target = binding.target
        if not isinstance(target, ApplyStageTarget) or not auto_saves():
            return
        try:
            await save_project(target.context_name, expected_project=target.project_path)
        except (RuntimeError, ValueError, OSError) as error:
            raise JobSaveError(_SAVE_ERROR.format(error=error)) from error

    return get_apply_executor().subscribe_operation_completed(save_after_job)


def auto_saves() -> bool:
    """Whether a change made through the routes saves the project on its own."""
    return get_settings().get_as_bool(AUTO_SAVE_SETTING)


def auto_save_after(context_name: str) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    """With auto-save on, save the project once a route that changes the stage succeeds, a call from a code-mode block
    included.

    A decorator rather than a dependency: it runs after the route's own work and reports a failed save in the route's
    answer.

    Args:
        context_name: The USD context the route changes.

    Returns:
        A decorator for the route's function, placed under the router's.
    """

    def decorate(route: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        @functools.wraps(route)
        async def save_after(*args, **kwargs) -> Any:
            result = await route(*args, **kwargs)
            if auto_saves():
                try:
                    await save_project(context_name)
                except (RuntimeError, ValueError) as error:
                    ServiceBase.raise_error(
                        HTTPStatus.INTERNAL_SERVER_ERROR, RuntimeError(_SAVE_ERROR.format(error=error))
                    )
            return result

        return save_after

    return decorate


async def save_project(context_name: str, *, expected_project: str | None = None) -> None:
    """Save dirty layers in a project after Kit records each layer's mute state.

    A cancelled save still waits and saves before the cancellation reaches the caller.

    Args:
        context_name: The USD context that holds the project.
        expected_project: The root layer identifier for a bound save. If None, return normally if no project is open.

    Raises:
        RuntimeError: The bound project closed or changed, Kit did not record the mute state, or the save failed.
    """

    async def wait_then_save() -> None:
        context = get_context(context_name)
        original_stage = context.get_stage() if context and expected_project is not None else None
        if context:
            await Setup(context_name).wait_for_mute_records()
        context = get_context(context_name)
        stage = context.get_stage() if context else None
        if expected_project is not None and (
            stage is None or stage is not original_stage or stage.GetRootLayer().identifier != expected_project
        ):
            raise RuntimeError("The job project is no longer open in its USD context.")
        if stage and get_dirty_layers(stage):
            # Start the save in this task so the stage cannot change between the check and the Kit call.
            saved, error, *_ = await context.save_stage_async()
            if not saved:
                raise RuntimeError(error or "The project could not be saved.")

    save = asyncio.ensure_future(wait_then_save())
    try:
        await asyncio.shield(save)
    except asyncio.CancelledError:
        await outlast_cancellation(save)
        raise


async def save_stagecraft_project() -> None:
    """Save the project the stage routes change, if a layer of it has unsaved changes, such as once a failed code-mode
    block was undone after its calls saved.

    Raises:
        RuntimeError: Kit could not save the project.
    """
    services = get_settings().get(_SERVICES_SETTING) or []
    contexts = [service.get("context") or "" for service in services if service.get("name") == "StageCraftService"]
    await save_project(contexts[0] if contexts else "")
