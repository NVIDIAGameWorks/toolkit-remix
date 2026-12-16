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
    "ImportAssetsRequestModel",
    "ImportModelItemModel",
    "ImportTextureItemModel",
    "ImportedAssetJobModel",
]

from typing import Annotated, Literal
from uuid import UUID

from lightspeed.trex.asset_pipeline.core.pipeline import MetaStepOperation
from omni.flux.asset_importer.core.data_models import TextureTypeNames
from omni.flux.service.shared import BaseServiceModel
from pydantic import ConfigDict, Field, StrictBool


class ImportModelItemModel(BaseServiceModel):
    """Select one model file to import."""

    model_config = ConfigDict(extra="forbid")

    asset_type: Literal["model"]
    path: str = Field(min_length=1, description="An absolute file path on this computer.")
    skip_operations: list[MetaStepOperation] = Field(
        default_factory=list,
        description=(
            "Skip root_wrapping only if the model has a valid default prim. "
            "Skip scale_normalization to keep the geometry scale."
        ),
    )
    replace_udim_textures_by_empty: StrictBool = Field(
        default=True,
        description=(
            "True writes an empty shader input for each UDIM texture. "
            "False points the model to the published tiles with a <UDIM> pattern."
        ),
    )


class ImportTextureItemModel(BaseServiceModel):
    """Select one texture file and its type."""

    model_config = ConfigDict(extra="forbid")

    asset_type: Literal["texture"]
    path: str = Field(min_length=1, description="An absolute path to a file or a numeric <UDIM> tile pattern.")
    texture_type: TextureTypeNames = Field(description="What the texture is, such as DIFFUSE or NORMAL_DX.")


class ImportAssetsRequestModel(BaseServiceModel):
    """Select model and texture files to import."""

    model_config = ConfigDict(extra="forbid")

    items: list[Annotated[ImportModelItemModel | ImportTextureItemModel, Field(discriminator="asset_type")]] = Field(
        min_length=1, description="The files to import."
    )
    output_directory: str | None = Field(
        default=None,
        description="An absolute directory path in the local Remix project, outside deps. Null uses assets/ingested.",
    )


class ImportedAssetJobModel(BaseServiceModel):
    """Identify the graph that converts one file."""

    input_path: str = Field(description="The file that the service queued for conversion.")
    graph_id: UUID = Field(description="The graph ID for remix_delete_job_graphs and remix_reorder_job_graphs.")
    job_ids: list[UUID] = Field(description="The job IDs in graph order.")
    output_job_id: UUID = Field(description="The terminal job ID. Follow this job with remix_get_job.")
