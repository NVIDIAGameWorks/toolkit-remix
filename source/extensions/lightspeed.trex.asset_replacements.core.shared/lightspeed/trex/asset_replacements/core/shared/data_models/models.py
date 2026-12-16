"""
* SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

from pathlib import Path

from lightspeed.trex.utils.common.prim_utils import PrimTypes
from omni.flux.asset_importer.core.data_models import TextureTypeNames
from omni.flux.service.shared import BaseServiceModel
from pydantic import FiniteFloat, Field, model_validator
from pydantic_core.core_schema import ValidationInfo

from .enums import AssetType
from .validators import AssetReplacementsValidators

# PATH PARAM MODELS


class SetSelectionPathParamModel(BaseServiceModel):
    """
    Path parameter model for setting the selection in the viewport.
    """

    prim_paths: list[str] = Field(description="A list of prim paths to select in the viewport")

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_paths_are_valid(cls, instance_model, info: ValidationInfo):
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        for prim_path in instance_model.prim_paths:
            AssetReplacementsValidators.is_valid_prim(prim_path, context_name)
        return instance_model


class PrimInstancesPathParamModel(BaseServiceModel):
    """
    Path parameter model for getting the instances of a given prim.
    """

    prim_path: str = Field(
        description="The prim path to get instances for: a model, a prim in it, or a prim in an instance"
    )

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_path_is_valid(cls, instance_model, info: ValidationInfo):
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        AssetReplacementsValidators.is_valid_prim(instance_model.prim_path, context_name)
        AssetReplacementsValidators.is_valid_mesh(instance_model.prim_path, context_name)
        return instance_model


class PrimTexturesPathParamModel(BaseServiceModel):
    """
    Path parameter model for getting the textures of a given material prim.
    """

    prim_path: str = Field(description="The prim path to get textures for")

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_path_is_valid(cls, instance_model, info: ValidationInfo):
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        AssetReplacementsValidators.is_valid_prim(instance_model.prim_path, context_name)
        AssetReplacementsValidators.is_valid_material(instance_model.prim_path, context_name)
        return instance_model


class ExistingPrimPathParamModel(BaseServiceModel):
    """
    Path parameter model for a given prim, such as one to get the references or the transform of.
    """

    prim_path: str = Field(description="The prim path")

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_path_is_valid(cls, instance_model, info: ValidationInfo):
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        AssetReplacementsValidators.is_valid_prim(instance_model.prim_path, context_name)
        return instance_model


# QUERY MODELS


class GetPrimsQueryModel(BaseServiceModel):
    """
    Query parameters model for modifying the behavior when getting the prims in the current stage.
    """

    prim_hashes: set[str] | None = Field(default=None, description="A set of prim hashes to filter the results by")
    prim_types: set[PrimTypes] | None = Field(default=None, description="A set of prim types to filter the results by")
    return_selection: bool = Field(
        default=False, description="Whether to return only prims selected in the viewport or all prims"
    )
    extended_selection: bool = Field(
        default=True,
        description=(
            "Used only with `return_selection`. Whether to also return the related prims of each selected prim, or "
            "only the selected paths"
        ),
    )
    filter_session_prims: bool = Field(default=False, description="Whether to filter out session prims or keep them")
    exists: bool = Field(default=True, description="Whether to look for prims that exists or not on `layer_identifier`")
    layer_identifier: Path | None = Field(
        default=None, description="The layer to filter the results by. Use in conjunction with `exists`"
    )

    context_name: str = ""  # This is only used to validate the layer_identifier

    @model_validator(mode="after")
    @classmethod
    def ensure_layer_is_in_project(cls, instance_model):
        AssetReplacementsValidators.layer_is_in_project(instance_model.layer_identifier, instance_model.context_name)
        return instance_model


class GetTexturesQueryModel(BaseServiceModel):
    """
    Query parameters model for modifying the behavior when getting the textures of a given material prim.
    """

    texture_types: set[TextureTypeNames] | None = Field(
        default=None, description="A set of texture types to filter the results by"
    )


class GetReferencesQueryModel(BaseServiceModel):
    """
    Query parameters model for modifying the behavior when getting the references of a given prim.
    """

    include_children: bool = Field(
        default=False,
        description=(
            "Also list the references the children of the prim's model hold, as children of the prim, such as an "
            "instance's replaced parts"
        ),
    )
    absolute_paths: bool = Field(
        default=False, description="Give each reference's file on disk instead of the path its layer authors"
    )


class GetAvailableAssetsQueryModel(BaseServiceModel):
    """
    Query parameters model for modifying the behavior when getting the available assets.
    """

    asset_type: AssetType | None = Field(default=None, description="A type of asset to filter the results by")


# RESPONSE MODELS


class DirectoryResponseModel(BaseServiceModel):
    """
    Response model received when fetching the default output directories for ingestion tasks.
    """

    directory_path: str = Field(description="Path pointing to a directory")


class FilePathsResponseModel(BaseServiceModel):
    """
    Response model received when fetching available files for ingestion tasks.
    """

    file_paths: list[str] = Field(description="List of paths pointing to files")


class PrimPathsResponseModel(BaseServiceModel):
    """
    Response model received when fetching prim paths in the current stage.
    """

    prim_paths: list[str] = Field(description="A list of prim paths")


class TexturesResponseModel(BaseServiceModel):
    """
    Response model received when fetching the textures of a given material prim.
    """

    # Format: [(prim_path, texture identity)]
    textures: list[tuple[str, str]] = Field(
        ...,
        description=(
            "Shader input paths and their textures: each the resolved file or, unresolved, the path or URL the layer "
            "that sets it names, anchored to that layer"
        ),
    )


class ReferenceResponseModel(BaseServiceModel):
    """
    Response model received when fetching the reference paths of a given model prim.
    """

    # Format: [(prim_path, (ref_path, layer_identifier))]
    reference_paths: list[tuple[str, tuple[Path, Path]]] = Field(
        ...,
        description=(
            "A list of prim paths and their corresponding reference relative paths and layer identifiers. "
            "Combine the reference path's relative path with the layer identifier to get the absolute reference path."
        ),
    )


class PrimBoundsModel(BaseServiceModel):
    """
    A box aligned with the world axes.
    """

    minimum: list[float] = Field(description="The lowest X, Y and Z of the box")
    maximum: list[float] = Field(description="The highest X, Y and Z of the box")


class PrimXformResponseModel(BaseServiceModel):
    """
    Response model received when reading the transform of a given prim.
    """

    translate: list[float] = Field(description="The local translation")
    rotate: list[float] = Field(description="The local rotation, Euler degrees in the rotation order of the prim")
    scale: list[float] = Field(description="The local scale")
    world_position: list[float] = Field(description="The origin of the prim in world space")
    world_bounds: PrimBoundsModel | None = Field(
        description="The world box around what the prim draws, or None when it draws nothing"
    )
    instance_path: str | None = Field(
        description="The instance the prim is in, /RootNode/instances/inst_<HASH>_<n>, or None"
    )
    model_path: str | None = Field(
        description="The model of the prim or of its instance, /RootNode/meshes/mesh_<HASH>, or None"
    )


# REQUEST MODELS


class AppendReferenceRequestModel(BaseServiceModel):
    """
    Request body model for appending a reference to a given model prim.
    """

    asset_file_path: Path = Field(description="The path to the asset to use as a reference")
    force: bool = Field(
        default=False, description="Whether to force use the reference or validate the ingestion status"
    )

    @model_validator(mode="after")
    @classmethod
    def ensure_reference_asset_is_valid(cls, instance_model):
        AssetReplacementsValidators.is_valid_file_path(instance_model.asset_file_path)

        if not instance_model.force:
            AssetReplacementsValidators.is_asset_ingested(instance_model.asset_file_path)

        return instance_model


class ReplaceReferenceRequestModel(AppendReferenceRequestModel):
    """
    Request body model for replacing a reference of a given model prim.

    If the existing reference is not provided, the first reference found will be replaced
    """

    # Extra validation is done in the endpoint since it requires both the path parameter & the body
    existing_asset_file_path: Path | None = Field(
        default=None, description="The relative path of the asset reference to replace"
    )
    existing_asset_layer_id: Path | None = Field(
        default=None, description="The layer identifier where the existing reference is located"
    )


class SetPrimXformRequestModel(BaseServiceModel):
    """
    Request body model for setting the transform of a given prim. Values not set are kept.
    """

    translate: list[FiniteFloat] | None = Field(
        default=None, min_length=3, max_length=3, description="The new translation, local unless `world_space`"
    )
    rotate: list[FiniteFloat] | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="The new local rotation, Euler degrees in the rotation order of the prim",
    )
    scale: list[FiniteFloat] | None = Field(default=None, min_length=3, max_length=3, description="The new local scale")
    world_space: bool = Field(
        default=False, description="Whether `translate` is the world position of the prim's origin"
    )

    @model_validator(mode="after")
    @classmethod
    def ensure_a_value_is_set(cls, instance_model):
        if instance_model.translate is None and instance_model.rotate is None and instance_model.scale is None:
            raise ValueError("Set at least one of translate, rotate or scale")
        return instance_model


class SetSelectionRequestModel(BaseServiceModel):
    """
    Request body model for setting the selection in the viewport.
    """

    prim_paths: list[str] = Field(description="A list of prim paths to select in the viewport")

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_paths_are_valid(cls, instance_model):
        for prim_path in instance_model.prim_paths:
            AssetReplacementsValidators.is_valid_prim(prim_path, instance_model.context_name)
        return instance_model


class FramePrimsRequestModel(BaseServiceModel):
    """
    Request body model for framing prims in the viewport.
    """

    prim_paths: list[str] = Field(min_length=1, description="A list of prim paths to frame in the viewport")

    @model_validator(mode="after")
    @classmethod
    def ensure_prim_paths_can_be_framed(cls, instance_model):
        """Refuse a path that is not in the stage or that the viewport cannot frame."""
        for prim_path in instance_model.prim_paths:
            AssetReplacementsValidators.is_valid_prim(prim_path, instance_model.context_name)
            AssetReplacementsValidators.is_imageable_prim(prim_path, instance_model.context_name)
        return instance_model
