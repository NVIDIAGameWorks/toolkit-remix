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
    "ApplyJobRequestModel",
    "DeleteJobGraphsRequestModel",
    "DeleteJobGraphsResponseModel",
    "JobApplyStateModel",
    "JobGraphResponseModel",
    "JobGraphsRequestModel",
    "JobOutputFileModel",
    "JobResponseModel",
    "JobSchedulerModel",
    "ListJobsResponseModel",
]

from uuid import UUID

from omni.flux.asset_importer.core.data_models import TextureTypeNames
from omni.flux.job_queue.core.actions import require_unique_graph_ids
from omni.flux.job_queue.core.enums import ApplyDisposition, ApplyOperation, JobState
from omni.flux.job_queue.core.job import JobProgress
from omni.flux.service.shared import BaseServiceModel
from pydantic import ConfigDict, Field, StrictBool, field_validator


class JobApplyStateModel(BaseServiceModel):
    """Describe the output decision and its latest Apply operation."""

    disposition: ApplyDisposition = Field(description="Whether output is ready, applied, declined, or not applicable.")
    operation: ApplyOperation = Field(description="The current or latest Apply operation.")
    reason: str | None = Field(default=None, description="Why the Apply operation failed.")
    error_message: str | None = Field(default=None, description="The latest Apply error, if any.")


class JobOutputFileModel(BaseServiceModel):
    """Describe a file that an asset job published."""

    path: str = Field(description="A file that the job published.")
    texture_type: TextureTypeNames | None = Field(
        default=None,
        description="The published texture semantic. Null for files that are not textures.",
    )
    validation_passed: bool = Field(
        description="Whether the file passed validation. For the primary model, this also checks its textures."
    )
    udim_tiles: list[str] = Field(
        default_factory=list,
        description="The published tile paths of a UDIM texture in sequence order. Empty for all other outputs.",
    )


class JobResponseModel(BaseServiceModel):
    """Describe one job in the shared queue."""

    job_id: UUID = Field(description="The job identifier for remix_get_job and the job tools.")
    graph_id: UUID = Field(description="The graph identifier for remix_delete_job_graphs and remix_reorder_job_graphs.")
    name: str = Field(description="The job name.")
    state: JobState = Field(description="The execution state.")
    progress: JobProgress | None = Field(default=None, description="The current progress, when known.")
    state_reason: str | None = Field(default=None, description="Why execution stopped, failed, or skipped work.")
    error_message: str | None = Field(default=None, description="The execution error, if any.")
    stop_requested: bool = Field(description="Whether a stop request waits for execution to finish.")
    apply_state: JobApplyStateModel = Field(description="The output decision and Apply operation.")
    output_files: list[JobOutputFileModel] | None = Field(
        default=None,
        description="Files from the terminal publication, with the primary model first. Null if unavailable.",
    )


class JobGraphResponseModel(BaseServiceModel):
    """Describe a graph and its jobs in queue order."""

    graph_id: UUID = Field(description="The graph identifier.")
    name: str = Field(description="The graph name.")
    position: int = Field(description="The zero-based position in the queue.")
    jobs: list[JobResponseModel] = Field(description="The jobs in queue order. This is not a dispatch guarantee.")


class ListJobsResponseModel(BaseServiceModel):
    """List the shared queue in graph order."""

    graphs: list[JobGraphResponseModel] = Field(description="The graphs in queue order.")


class JobSchedulerModel(BaseServiceModel):
    """Describe the shared job scheduler setting."""

    model_config = ConfigDict(extra="forbid")

    running: StrictBool = Field(description="Whether the queue starts queued jobs.")


class ApplyJobRequestModel(BaseServiceModel):
    """Choose whether to apply, decline, or revert a job output."""

    model_config = ConfigDict(extra="forbid")

    apply: StrictBool = Field(
        description="True applies output. False declines pending output or reverts applied output."
    )


class JobGraphsRequestModel(BaseServiceModel):
    """Set the complete queue order."""

    model_config = ConfigDict(extra="forbid")

    graph_ids: list[UUID] = Field(description="Every graph identifier in the requested order, once per graph.")

    @field_validator("graph_ids")
    @classmethod
    def validate_unique_graph_ids(cls, graph_ids: list[UUID]) -> list[UUID]:
        """Refuse duplicate graph identifiers."""
        require_unique_graph_ids(graph_ids)
        return graph_ids


class DeleteJobGraphsRequestModel(JobGraphsRequestModel):
    """Select one or more graphs for deletion."""

    graph_ids: list[UUID] = Field(min_length=1, description="Unique identifiers of the graphs to delete.")


class DeleteJobGraphsResponseModel(BaseServiceModel):
    """Report deleted graphs and any output folders that need later cleanup."""

    graph_ids: list[UUID] = Field(description="The deleted graph identifiers.")
    retained_output_folders: list[str] = Field(description="Folders that the queue tried but could not remove.")
