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

__all__ = ["JobsService"]

import asyncio
import contextlib
from http import HTTPStatus
from uuid import UUID

import carb
from fastapi import Query
from lightspeed.trex.asset_pipeline.core import get_usage_snapshot
from lightspeed.trex.asset_pipeline.core.worker import run_in_worker_thread
from lightspeed.trex.asset_pipeline.core.jobs import MeshOptimizationJob, TextureOptimizationJob
from lightspeed.trex.asset_pipeline.core.jobs.models import MeshOptimizationResult, TextureOptimizationResult
from lightspeed.trex.service.core.saving import JobSaveError
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.asset_importer.core.data_models import TextureTypeNames
from omni.flux.job_queue.core import get_job_queue
from omni.flux.job_queue.core.enums import ApplyDisposition, JobState
from omni.flux.job_queue.core.errors import (
    ApplyConflictError,
    ApplyExecutionError,
    GraphOrderConflictError,
    JobNotFoundError,
)
from omni.flux.job_queue.core.handlers import get_apply_executor
from omni.flux.job_queue.core.models import QueueJobSnapshot
from omni.flux.job_queue.core.persistence import get_registry
from omni.flux.job_queue.core.settings import JobQueueSettings
from omni.flux.service.factory import ServiceBase

from .data_models import (
    ApplyJobRequestModel,
    DeleteJobGraphsRequestModel,
    DeleteJobGraphsResponseModel,
    JobApplyStateModel,
    JobGraphResponseModel,
    JobGraphsRequestModel,
    JobOutputFileModel,
    JobResponseModel,
    JobSchedulerModel,
    ListJobsResponseModel,
)


class JobsService(ServiceBase):
    """Expose the shared job queue and its Apply executor."""

    def __init__(self, context_name: str = ""):
        """Use the shared application queue.

        Args:
            context_name: USD context supplied by the parent service.
        """
        del context_name
        self.__queue = get_job_queue()
        self.__executor = get_apply_executor()
        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for queue operations."""
        return "/jobs"

    def register_endpoints(self) -> None:
        """Register shared queue reads and actions."""

        @self.router.get(
            path="/",
            operation_id="list_jobs",
            description=(
                "List job graphs in queue order with their jobs. Follow a job with remix_get_job and apply or revert "
                "its output with remix_apply_job."
            ),
            response_model=ListJobsResponseModel,
        )
        async def list_jobs() -> ListJobsResponseModel:
            """Read the queue in graph and job order."""
            return await asyncio.to_thread(self.__list_jobs)

        @self.router.post(
            path="/delete",
            operation_id="delete_job_graphs",
            description=(
                "Delete idle job graphs and remove unused output folders where possible. Read graph IDs with "
                "remix_list_jobs. Stop running jobs with remix_stop_job first. Open stages keep folders they use."
            ),
            response_model=DeleteJobGraphsResponseModel,
            responses={
                HTTPStatus.NOT_FOUND: {"description": "An unknown graph ID."},
                HTTPStatus.CONFLICT: {"description": "A graph has active work."},
            },
        )
        async def delete_job_graphs(body: DeleteJobGraphsRequestModel) -> DeleteJobGraphsResponseModel:
            """Delete complete idle graphs and their output folders, and keep the folders that open stages use."""
            try:
                # The product scan, the folder moves and stage edits use this loop. Do not yield between them.
                snapshot = await get_usage_snapshot()
                detached, retained = self.__queue.detach_graphs(body.graph_ids, snapshot)
            except KeyError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)
            except RuntimeError as error:
                self.raise_error(HTTPStatus.CONFLICT, error)
            except ValueError as error:
                self.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            # Finish the removal even if the request is cancelled, so that no detached folder stays.
            retained += await run_in_worker_thread(self.__queue.remove_detached_directories, detached)
            return DeleteJobGraphsResponseModel(
                graph_ids=body.graph_ids, retained_output_folders=[str(path) for path in retained]
            )

        @self.router.post(
            path="/reorder",
            operation_id="reorder_job_graphs",
            description="Set the queue order. Give every graph ID from remix_list_jobs once. Running jobs continue.",
            response_model=ListJobsResponseModel,
            responses={
                HTTPStatus.NOT_FOUND: {"description": "An unknown graph ID."},
                HTTPStatus.CONFLICT: {"description": "The request does not include every graph."},
            },
        )
        async def reorder_job_graphs(body: JobGraphsRequestModel) -> ListJobsResponseModel:
            """Replace graph order without interrupting active jobs."""
            try:
                await asyncio.to_thread(self.__queue.update_graph_positions, body.graph_ids)
            except KeyError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)
            except GraphOrderConflictError as error:
                self.raise_error(HTTPStatus.CONFLICT, f"{error} Read remix_list_jobs for the current order.")
            except ValueError as error:
                self.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            return await asyncio.to_thread(self.__list_jobs)

        @self.router.get(
            path="/scheduler",
            operation_id="get_job_scheduler",
            description=(
                "Read whether the job queue starts queued jobs. While the queue is stopped, new jobs do not start "
                "and jobs in progress continue to run."
            ),
            response_model=JobSchedulerModel,
        )
        async def get_job_scheduler() -> JobSchedulerModel:
            """Read the shared scheduler setting."""
            return JobSchedulerModel(running=JobQueueSettings().scheduler_enabled)

        @self.router.put(
            path="/scheduler",
            operation_id="set_job_scheduler",
            description=(
                "Start or stop the job queue. While the queue is stopped, new jobs do not start and jobs in progress "
                "continue to run."
            ),
            response_model=JobSchedulerModel,
        )
        async def set_job_scheduler(body: JobSchedulerModel) -> JobSchedulerModel:
            """Set and return the shared scheduler setting."""
            settings = JobQueueSettings()
            settings.set_scheduler_enabled(body.running)
            return JobSchedulerModel(running=settings.scheduler_enabled)

        @self.router.get(
            path="/{job_id}",
            operation_id="get_job",
            description=(
                "Read a job's state, progress, error, apply state, and published files. "
                "Set wait_seconds to wait for a change instead of fast polling."
            ),
            response_model=JobResponseModel,
            responses={HTTPStatus.NOT_FOUND: {"description": "An unknown job ID."}},
        )
        async def get_job(
            job_id: UUID,
            wait_seconds: float = Query(0, ge=0, le=60, description="Wait at most this many seconds for a job change."),
        ) -> JobResponseModel:
            """Read one job, with an optional bounded wait for a change."""
            try:
                if wait_seconds:
                    await self.__wait_for_change(job_id, wait_seconds)
                return await asyncio.to_thread(
                    lambda: self.__job_response(
                        self.__queue.get_job_snapshot(job_id), include_outputs=True, include_wait_reason=True
                    )
                )
            except JobNotFoundError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)

        @self.router.post(
            path="/{job_id}/stop",
            operation_id="stop_job",
            description="Ask a running job to stop. Use remix_get_job to check when it stops.",
            response_model=JobResponseModel,
            responses={
                HTTPStatus.NOT_FOUND: {"description": "An unknown job ID."},
                HTTPStatus.CONFLICT: {"description": "The job is not running or already has a stop request."},
            },
        )
        async def stop_job(job_id: UUID) -> JobResponseModel:
            """Request cancellation of one running job."""
            try:
                if not await asyncio.to_thread(self.__queue.cancel_job, job_id):
                    self.raise_error(HTTPStatus.CONFLICT, "The job is not running or already has a stop request.")
                return self.__job_response(await asyncio.to_thread(self.__queue.get_job_snapshot, job_id))
            except JobNotFoundError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)

        @self.router.post(
            path="/{job_id}/retry",
            operation_id="retry_job",
            description="Queue a new attempt for a stopped or timed-out job. Use remix_get_job to check its state.",
            response_model=JobResponseModel,
            responses={
                HTTPStatus.NOT_FOUND: {"description": "An unknown job ID."},
                HTTPStatus.CONFLICT: {
                    "description": "The job is not eligible to retry, or the saved job is unavailable."
                },
            },
        )
        async def retry_job(job_id: UUID) -> JobResponseModel:
            """Queue another attempt for a stopped or timed-out job."""
            try:
                if not await asyncio.to_thread(self.__queue.retry_job, job_id, only_interrupted=True):
                    self.raise_error(HTTPStatus.CONFLICT, "Only a stopped or timed-out job can retry.")
                return self.__job_response(await asyncio.to_thread(self.__queue.get_job_snapshot, job_id))
            except JobNotFoundError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)
            except (TypeError, ValueError) as error:
                self.raise_error(HTTPStatus.CONFLICT, f"This saved job is unavailable: {error}")

        @self.router.post(
            path="/{job_id}/apply",
            operation_id="apply_job",
            description=(
                "Use apply=true to apply output. Use apply=false to decline pending output or revert applied output. "
                "Call it outside execute. An open edit session answers 409."
            ),
            response_model=JobResponseModel,
            responses={
                HTTPStatus.NOT_FOUND: {"description": "An unknown job ID."},
                HTTPStatus.CONFLICT: {"description": "The job state or a prerequisite prevents the action."},
                HTTPStatus.INTERNAL_SERVER_ERROR: {
                    "description": "The action or project save failed. The stage change can remain after a save failure."
                },
            },
        )
        async def apply_job(job_id: UUID, body: ApplyJobRequestModel) -> JobResponseModel:
            """Apply, decline, or revert one job output."""
            try:
                job = await asyncio.to_thread(self.__queue.get_job_snapshot, job_id)
                if Setup.is_undo_history_held():
                    raise ApplyConflictError(
                        "A multi-step edit holds the undo history. Apply works after the edit ends."
                    )
                if body.apply:
                    await self.__executor.apply(job_id)
                elif job.apply_disposition is ApplyDisposition.APPLIED:
                    await self.__executor.revert(job_id)
                else:
                    await self.__executor.decline(job_id)
                return self.__job_response(await asyncio.to_thread(self.__queue.get_job_snapshot, job_id))
            except JobNotFoundError as error:
                self.raise_error(HTTPStatus.NOT_FOUND, error)
            except ApplyConflictError as error:
                self.raise_error(HTTPStatus.CONFLICT, error.reason)
            except (ApplyExecutionError, JobSaveError) as error:
                self.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
            except Exception as error:  # noqa: BLE001 - product handlers can raise untyped failures.
                carb.log_warn(f"Job {job_id} Apply action failed: {error}")
                self.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, "The job action failed. Read remix_get_job.")

    def __list_jobs(self) -> ListJobsResponseModel:
        return ListJobsResponseModel(
            graphs=[
                JobGraphResponseModel(
                    graph_id=graph.graph_id,
                    name=graph.name,
                    position=graph.position,
                    jobs=[self.__job_response(job) for job in graph.jobs],
                )
                for graph in self.__queue.get_graph_snapshots()
            ]
        )

    def __job_response(
        self, job: QueueJobSnapshot, include_outputs: bool = False, include_wait_reason: bool = False
    ) -> JobResponseModel:
        state_reason = job.state_reason
        if include_wait_reason and job.state is JobState.QUEUED and state_reason is None:
            state_reason = self.__schedule_block_reason(job.job_id)
        return JobResponseModel(
            job_id=job.job_id,
            graph_id=job.graph_id,
            name=job.job_name,
            state=job.state,
            progress=job.progress,
            state_reason=state_reason,
            error_message=job.error.message if job.error is not None else None,
            stop_requested=self.__queue.is_cancel_requested(job.job_id),
            apply_state=JobApplyStateModel(
                disposition=job.apply_disposition,
                operation=job.apply_operation,
                reason=job.apply_reason,
                error_message=job.apply_error.message if job.apply_error is not None else None,
            ),
            output_files=self.__output_files(job) if include_outputs else None,
        )

    def __schedule_block_reason(self, job_id: UUID) -> str | None:
        """Read why a queued job cannot start. The scheduler does not store this reason."""
        try:
            return self.__queue.get_job(job_id).get_schedule_block_reason()
        except Exception as error:  # noqa: BLE001 - a product readiness hook must not break a status read.
            carb.log_warn(f"Could not read the schedule state of job {job_id}: {error}")
            return None

    def __output_files(self, job: QueueJobSnapshot) -> list[JobOutputFileModel] | None:
        if not job.has_outputs:
            return None
        registry = get_registry()
        try:
            if job.job_type == registry.get_name(MeshOptimizationJob):
                outputs = self.__queue.get_job_outputs(job.job_id)
                return self.__model_files(outputs[MeshOptimizationJob.OPTIMIZED_MESH])
            if job.job_type == registry.get_name(TextureOptimizationJob) and job.apply_handler_id is not None:
                # A model graph's texture result is input for the mesh job, not a publication.
                outputs = self.__queue.get_job_outputs(job.job_id)
                return self.__texture_files(outputs[TextureOptimizationJob.PROCESSED_TEXTURES]) or None
        except (TypeError, ValueError) as error:
            carb.log_warn(f"Could not read the publication for job {job.job_id}: {error}")
        return None

    def __model_files(self, publication: MeshOptimizationResult) -> list[JobOutputFileModel]:
        texture_files = self.__texture_files(publication.texture_result)
        model_files = [
            JobOutputFileModel(
                path=publication.asset_url,
                validation_passed=publication.validation_passed and publication.texture_result.validation_passed,
            )
        ]
        known_paths = {publication.asset_url}
        for texture in texture_files:
            known_paths.add(texture.path)
            known_paths.update(texture.udim_tiles)
        for _source, path, _source_hash in publication.lineage:
            if path not in known_paths:
                model_files.append(JobOutputFileModel(path=path, validation_passed=publication.validation_passed))
                known_paths.add(path)
        return [*model_files, *texture_files]

    @staticmethod
    def __texture_files(value: TextureOptimizationResult) -> list[JobOutputFileModel]:
        return [
            JobOutputFileModel(
                path=item.asset_url,
                texture_type=TextureTypeNames[item.texture_type.name],
                validation_passed=value.validation_passed,
                udim_tiles=list(item.udim_tiles),
            )
            for item in value.items
        ]

    async def __wait_for_change(self, job_id: UUID, wait_seconds: float) -> None:
        changed = asyncio.Event()
        loop = asyncio.get_running_loop()

        def wake() -> None:
            """Wake the request when a prerequisite or graph changes."""
            if not loop.is_closed():
                loop.call_soon_threadsafe(changed.set)

        def on_job_changed(changed_id: UUID, *_args) -> None:
            """Wake the request only for its job."""
            if changed_id == job_id:
                wake()

        subscriptions = [self.__queue.subscribe_job_changed(on_job_changed)]
        try:
            subscriptions.append(self.__queue.subscribe_job_progress_changed(on_job_changed))
            subscriptions.append(self.__queue.subscribe_schedule_conditions_changed(wake))

            def read() -> JobResponseModel:
                """Read the compared state, with the wait reason and without output files."""
                return self.__job_response(self.__queue.get_job_snapshot(job_id), include_wait_reason=True)

            initial = await asyncio.to_thread(read)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(wait_seconds):
                    while True:
                        changed.clear()
                        if await asyncio.to_thread(read) != initial:
                            return
                        await changed.wait()
        finally:
            subscriptions.clear()
