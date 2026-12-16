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

__all__ = ["ComfyUIService"]

from http import HTTPStatus

from lightspeed.trex.comfyui.core import get_comfyui_core_instance
from lightspeed.trex.comfyui.core.api import ComfyUIConnectionError, ComfyUIResponseError
from lightspeed.trex.comfyui.core.core import (
    ComfyUIBusyError,
    ComfyUICoreDestroyedError,
    ComfyUIWorkflowError,
)
from omni.flux.service.factory import ServiceBase

from ..validators import StageCraftValidators
from .data_models import (
    ComfyUIRunRequestModel,
    ComfyUIRunResponseModel,
    ComfyUIWorkflowModel,
    ComfyUIWorkflowsResponseModel,
)

_CONNECTION_HINT = "Check the AI Tools server settings and start ComfyUI with the RTX Remix nodes."


class ComfyUIService(ServiceBase):
    """Expose ComfyUI discovery and shared queue submission without stage changes."""

    def __init__(self, context_name: str):
        """Build the service for the supplied USD context."""
        self.__context_name = context_name
        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for ComfyUI workflows."""
        return "/comfyui"

    def register_endpoints(self):
        """Register fresh workflow discovery and shared queue submission."""
        context_name = self.__context_name

        @self.router.get(
            path="/workflows",
            operation_id="comfyui_list_workflows",
            description=(
                "Read fresh ComfyUI workflows. For each input, read resolvers for labels and parameter options, "
                "and default for the active preset. Check requires for rules on other inputs. "
                "A stage_wide option, as default or override, makes the run ignore prim_paths. "
                "Use remix_comfyui_run_workflow to queue jobs."
            ),
            response_model=ComfyUIWorkflowsResponseModel,
            response_model_exclude_none=True,
        )
        async def comfyui_list_workflows() -> ComfyUIWorkflowsResponseModel:
            """List workflows or return guidance when the configured server is unavailable."""
            try:
                workflows = await get_comfyui_core_instance(context_name).list_workflows()
            except ComfyUIBusyError as error:
                ServiceBase.raise_error(HTTPStatus.CONFLICT, error)
            except ComfyUIConnectionError as error:
                return ComfyUIWorkflowsResponseModel(
                    status="unavailable",
                    hint=f"{error}. {_CONNECTION_HINT}",
                )
            except ComfyUICoreDestroyedError as error:
                ServiceBase.raise_error(HTTPStatus.SERVICE_UNAVAILABLE, error)
            except ComfyUIResponseError as error:
                ServiceBase.raise_error(HTTPStatus.BAD_GATEWAY, f"{error}. Check the RTX Remix node pack in ComfyUI.")
            return ComfyUIWorkflowsResponseModel(
                status="available",
                workflows=[ComfyUIWorkflowModel.from_workflow(workflow, reason) for workflow, reason in workflows],
            )

        @self.router.post(
            path="/workflows/run",
            operation_id="comfyui_run_workflow",
            description=(
                "Read remix_comfyui_list_workflows first. Omit an input to use its default. "
                "For a Constant file, supply its absolute path to authorize the upload unless another input uses "
                "the same authorized file. "
                "For an override, choose a label from resolvers. Follow its requires rules. "
                "Do not select an option with unavailable_reason. Send overrides with resolver and parameters. "
                "If a selected or default option is stage_wide, the run processes every matching prim in the stage "
                "and ignores prim_paths. "
                "Follow job_ids with remix_get_job (generation first). Use remix_stop_job to stop jobs. "
                "Use remix_apply_job with apply_job_ids to apply outputs."
            ),
            response_model=ComfyUIRunResponseModel,
        )
        async def comfyui_run_workflow(body: ComfyUIRunRequestModel) -> ComfyUIRunResponseModel:
            """Queue the same graphs as AI Tools without changing its workflow, preset, inputs, or the stage.

            Raises:
                KitServicesBaseException: 422 for refused inputs, 409 for a stale target or an overlap,
                    502 for an invalid server response, or 503 if the server or Toolkit service is unavailable.
            """
            try:
                StageCraftValidators.project_is_open(context_name)
                core = get_comfyui_core_instance(context_name)
                submission = await core.queue_workflow(
                    body.name,
                    body.prim_paths,
                    {key: (value.resolver, value.parameters) for key, value in body.inputs.items()},
                    source_type=body.source_type,
                )
            except ComfyUIBusyError as error:
                ServiceBase.raise_error(HTTPStatus.CONFLICT, error)
            except ComfyUIConnectionError as error:
                ServiceBase.raise_error(HTTPStatus.SERVICE_UNAVAILABLE, f"{error}. {_CONNECTION_HINT}")
            except ComfyUICoreDestroyedError as error:
                ServiceBase.raise_error(HTTPStatus.SERVICE_UNAVAILABLE, error)
            except ComfyUIResponseError as error:
                ServiceBase.raise_error(HTTPStatus.BAD_GATEWAY, f"{error}. Check the export and node pack in ComfyUI.")
            except (ComfyUIWorkflowError, TypeError, ValueError) as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
            apply_ids = {
                job.job_id for graph in submission.graphs for job in graph.jobs if job.apply_binding is not None
            }
            return ComfyUIRunResponseModel(
                graph_ids=list(dict.fromkeys(str(job.graph_id) for job in submission.queued_jobs)),
                job_ids=[str(job.job_id) for job in submission.queued_jobs],
                apply_job_ids=[str(job.job_id) for job in submission.queued_jobs if job.job_id in apply_ids],
                skipped_prims=submission.skipped_prims,
            )
