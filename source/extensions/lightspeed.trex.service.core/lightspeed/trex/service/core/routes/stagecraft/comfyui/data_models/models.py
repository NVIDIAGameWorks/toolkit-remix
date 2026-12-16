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
    "ComfyUIInputModel",
    "ComfyUIInputValueModel",
    "ComfyUIOutputModel",
    "ComfyUIResolverOptionModel",
    "ComfyUIResolverParameterModel",
    "ComfyUIRunRequestModel",
    "ComfyUIRunResponseModel",
    "ComfyUIWorkflowModel",
    "ComfyUIWorkflowsResponseModel",
]

from enum import Enum
from pathlib import Path
from typing import Literal

from lightspeed.trex.comfyui.core.core import ComfyUICore, ComfyUISkippedPrim
from lightspeed.trex.comfyui.core.enums import WorkflowSourceType
from lightspeed.trex.comfyui.core.models import Workflow
from lightspeed.trex.comfyui.core.resolvers import StageExpandingResolver, create_resolver
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from ...validators import StageCraftValidators


def _parameter_json(value: JsonValue | Enum | Path) -> JsonValue:
    """Convert a resolver parameter value to its REST form."""
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, Path):
        return str(value)
    return value


class ComfyUIInputValueModel(BaseModel):
    """Select a resolver and set its parameters."""

    model_config = ConfigDict(extra="forbid")

    resolver: str = Field(min_length=1, description="An accepted resolver label from remix_comfyui_list_workflows.")
    parameters: dict[str, JsonValue] = Field(
        default_factory=dict, description="Values by parameter name. Use enum member names and absolute file paths."
    )


class ComfyUIRunRequestModel(BaseModel):
    """Select a fresh server workflow, its prim targets, and input overrides."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, description="The exact name from remix_comfyui_list_workflows.")
    source_type: WorkflowSourceType | None = Field(None, description="Required when both sources contain this name.")
    prim_paths: list[str] = Field(
        default_factory=list,
        description="Explicit prim paths for inputs that need a selection. Does not use the viewport selection.",
    )
    inputs: dict[str, ComfyUIInputValueModel] = Field(
        default_factory=dict,
        description="Overrides by port_id or unique input name. Omitted inputs use the workflow's active preset.",
    )

    @field_validator("prim_paths")
    @classmethod
    def validate_prim_paths(cls, paths: list[str]) -> list[str]:
        """Require each supplied target to be an absolute prim path."""
        for path in paths:
            StageCraftValidators.is_prim_path(path)
        return paths


class ComfyUIResolverParameterModel(BaseModel):
    """Describe a parameter and its default on a new resolver."""

    name: str
    type: str
    choices: list[JsonValue] | None = None
    default: JsonValue
    description: str


class ComfyUIResolverOptionModel(BaseModel):
    """Describe a resolver choice and its rules for other inputs."""

    label: str
    description: str
    parameters: list[ComfyUIResolverParameterModel]
    requires: dict[str, list[str]] = Field(default_factory=dict)
    stage_wide: bool = Field(
        description="True processes every matching prim in the stage and ignores prim_paths for the whole run."
    )
    unavailable_reason: str | None = None


class ComfyUIInputModel(BaseModel):
    """Describe one workflow input and its active preset default."""

    port_id: str
    name: str
    description: str | None = None
    type: str
    remix_type: str | None = None
    default: ComfyUIInputValueModel
    resolvers: list[ComfyUIResolverOptionModel]


class ComfyUIOutputModel(BaseModel):
    """Describe one tagged workflow output."""

    node_id: str
    name: str
    remix_type: str
    texture_type: str | None = None
    apply_behavior: str


class ComfyUIWorkflowModel(BaseModel):
    """Describe a server workflow and any reason the queue cannot run it."""

    name: str
    source_type: WorkflowSourceType
    display_name: str
    description: str
    usable: bool
    reason: str | None = None
    active_preset: str | None = None
    inputs: list[ComfyUIInputModel] = Field(default_factory=list)
    outputs: list[ComfyUIOutputModel] = Field(default_factory=list)

    @classmethod
    def from_workflow(cls, workflow: Workflow, reason: str | None) -> "ComfyUIWorkflowModel":
        """Describe fresh workflow inputs without changing their resolvers."""
        input_options = ComfyUICore.get_input_options(workflow)
        inputs = []
        for item in workflow.inputs:
            resolvers = []
            for option in input_options[item.port_id]:
                resolver = create_resolver(option.resolver_type, item.native_type, item.default_value, None)
                parameters = []
                for parameter in resolver.parameters:
                    value_type = parameter.value_type
                    if issubclass(value_type, Enum):
                        parameter_type = "string"
                    elif value_type is Path:
                        parameter_type = "file"
                    else:
                        parameter_type = value_type.__name__
                    parameters.append(
                        ComfyUIResolverParameterModel(
                            name=parameter.name,
                            type=parameter_type,
                            choices=[_parameter_json(choice) for choice in parameter.choices]
                            if parameter.choices is not None
                            else None,
                            default=_parameter_json(parameter.get_value()),
                            description=parameter.tooltip,
                        )
                    )
                resolvers.append(
                    ComfyUIResolverOptionModel(
                        label=option.resolver_type.label,
                        description=option.resolver_type.description,
                        parameters=parameters,
                        requires={port_id: list(labels) for port_id, labels in option.requires.items()},
                        stage_wide=issubclass(option.resolver_type, StageExpandingResolver),
                        unavailable_reason=option.unavailable_reason,
                    )
                )
            inputs.append(
                ComfyUIInputModel(
                    port_id=item.port_id,
                    name=item.label,
                    description=item.tooltip or None,
                    type="file" if item.native_type is Path else item.native_type.__name__,
                    remix_type=item.remix_type.value if item.remix_type is not None else None,
                    default=ComfyUIInputValueModel(
                        resolver=item.value.label,
                        parameters={
                            parameter.name: _parameter_json(parameter.get_value())
                            for parameter in item.value.parameters
                        },
                    ),
                    resolvers=resolvers,
                )
            )
        return cls(
            name=workflow.name,
            source_type=workflow.source_type,
            display_name=workflow.display_name,
            description=workflow.description,
            usable=reason is None,
            reason=reason,
            active_preset=workflow.active_preset,
            inputs=inputs,
            outputs=[
                ComfyUIOutputModel(
                    node_id=item.node_id,
                    name=item.name,
                    remix_type=item.remix_type.value,
                    texture_type=item.texture_type,
                    apply_behavior=item.apply_behavior.value,
                )
                for item in workflow.output_specs
            ],
        )


class ComfyUIWorkflowsResponseModel(BaseModel):
    """Return fresh workflows or guidance for an unavailable server."""

    status: Literal["available", "unavailable"]
    hint: str | None = None
    workflows: list[ComfyUIWorkflowModel] = Field(default_factory=list)


class ComfyUIRunResponseModel(BaseModel):
    """Identify queued graphs, all jobs, Apply jobs, and excluded prims."""

    graph_ids: list[str]
    job_ids: list[str] = Field(
        description="All jobs in the order from the queue. Follow ComfyUI generation with remix_get_job."
    )
    apply_job_ids: list[str] = Field(description="Jobs with an apply binding. Use these ids with remix_apply_job.")
    skipped_prims: tuple[ComfyUISkippedPrim, ...]
