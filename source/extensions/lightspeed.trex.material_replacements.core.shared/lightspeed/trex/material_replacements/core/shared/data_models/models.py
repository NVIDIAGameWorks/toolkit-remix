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

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Annotated

from omni.flux.asset_importer.core.data_models import TextureTypeNames
from omni.flux.service.shared import BaseServiceModel
from pxr import Gf, Sdf
from pydantic import ConfigDict, Field, model_validator
from pydantic_core.core_schema import ValidationInfo

from .validators import TextureReplacementsValidators

__all__ = [
    "GetTexturesQueryModel",
    "MaterialInputModel",
    "MaterialInputsResponseModel",
    "MaterialSource",
    "MaterialTypeRequestModel",
    "MaterialValue",
    "PrimMaterialModel",
    "PrimMaterialsResponseModel",
    "PrimPathsResponseModel",
    "ReplaceTexturesRequestModel",
    "TextureMaterialPathParamModel",
    "TextureReplacement",
    "TextureTypesResponseModel",
    "TexturesResponseModel",
]

# Strict: a boolean or a numeric string inside a vector is refused, not read as a number
_Finite = Annotated[float, Field(allow_inf_nan=False, strict=True)]
MaterialValue = bool | int | _Finite | str | Annotated[list[_Finite], Field(max_length=4)]


@dataclass(slots=True)
class TextureReplacement:
    """Describe one strongly typed USD shader-input mutation."""

    property_path: Sdf.Path
    value: str | bool | int | float | Gf.Vec2f | Gf.Vec3f | Gf.Vec4f | None
    value_type: Sdf.ValueTypeName | None


# PATH PARAM MODELS


class TextureMaterialPathParamModel(BaseServiceModel):
    """
    Path parameter model for getting the textures of a given material prim.
    """

    texture_prim_path: str = Field(description="The shader input path where the texture is set")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model, info: ValidationInfo):
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        TextureReplacementsValidators.is_valid_texture_prim((instance_model.texture_prim_path, None), context_name)
        return instance_model


# QUERY MODELS


class GetTexturesQueryModel(BaseServiceModel):
    """
    Query parameters model for modifying the behavior when getting the textures of a given material prim.
    """

    prim_hashes: set[str] | None = Field(default=None, description="A set of prim hashes to filter the results by")
    texture_types: set[TextureTypeNames] | None = Field(
        default=None, description="A set of texture types to filter the results by"
    )
    return_selection: bool = Field(
        default=False, description="Whether to return only prims selected in the viewport or all prims"
    )
    filter_session_prims: bool = Field(
        default=False, description="Whether to filter out the prims that exist on the session layer or not"
    )
    layer_identifier: Path | None = Field(
        default=None, description="The layer identifier to filter the results by. Use in conjunction with `exists`"
    )
    exists: bool = Field(
        default=True, description="Whether to filter out the prims that exist or not on `layer_identifier`"
    )

    context_name: str = ""  # This is only used to validate the layer_identifier

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        TextureReplacementsValidators.layer_is_in_project(instance_model.layer_identifier, instance_model.context_name)
        return instance_model


# RESPONSE MODELS


class MaterialInputModel(BaseServiceModel):
    """A shader input, as the material panel shows it."""

    property_path: str = Field(description="The input, as <shader>.inputs:<name>.")
    type: str = Field(description="The USD type, such as float, color3f or asset (a texture).")
    value: MaterialValue | None = Field(
        description=(
            "The input value: a color as a list; a texture as its resolved file path, or its authored path "
            "relative to the authoring layer if unresolved."
        )
    )
    default: MaterialValue | None = Field(
        description="The MDL default; textures name the resolved file when available, otherwise the declared path."
    )
    label: str | None = Field(description="The name the material panel shows for the input.")
    description: str | None = Field(
        description="What the input does, from the MDL; it can say the input is used only if no texture is set."
    )
    group: str | None = Field(description="The material panel group of the input, such as Base Material.")
    enable_if: str | None = Field(
        description="The MDL condition on other inputs that must be true for this input to have an effect."
    )
    overridden_by: str | None = Field(
        default=None,
        description=(
            "The texture input whose DDS file the game uses instead of this value once it loads the file: a changed "
            "value does not show in the game until that texture is cleared."
        ),
    )


class MaterialInputsResponseModel(BaseServiceModel):
    """The shader inputs of a material."""

    inputs: list[MaterialInputModel] = Field(
        description="The material's inputs except hidden ones, in order; only the matching ones when filtered."
    )


class MaterialSource(Enum):
    """Where a material comes from."""

    ASSET = "asset"
    GAME = "game"
    PROJECT = "project"


class PrimMaterialModel(BaseServiceModel):
    """A material, where it comes from and its type."""

    prim_path: str = Field(description="The material.")
    source: MaterialSource = Field(
        description=(
            "game: captured, shared by every object the game drew with that texture; asset: from an asset's file; "
            "project: made in this project."
        )
    )
    translucent: bool | None = Field(
        description="True for a translucent (glass) material, false for an opaque one, null for another type."
    )


class PrimMaterialsResponseModel(BaseServiceModel):
    """The materials a prim draws with, the material of its own, and the parent that covers it."""

    materials: list[PrimMaterialModel] = Field(
        description=(
            "The materials the prim draws with, as the material panel finds them, in the order its meshes use them."
        )
    )
    own_material: PrimMaterialModel | None = Field(
        description=(
            "The prim's own material: the one assigned directly to it that sits directly under it, made in the "
            "project, as the material panel and create_prim_material give it. Null when there is none, for a captured "
            "prim too. A material assigned to the prim from elsewhere is not its own."
        )
    )
    covered_by: str | None = Field(
        description=(
            "The parent whose direct material binding, stronger than its descendants, the prim draws with, so a "
            "material of the prim's own does not show; null when no parent's direct binding covers the prim, which "
            "does not rule out another binding, such as a collection binding, deciding what it draws with."
        )
    )


class TexturesResponseModel(BaseServiceModel):
    """
    Response model received when fetching the textures of a given material prim.
    """

    textures: list[tuple[str, str]] = Field(
        description=(
            "Shader input paths and their textures: each the resolved file or, unresolved, the path or URL the layer "
            "that sets it names, anchored to that layer"
        )
    )


class PrimPathsResponseModel(BaseServiceModel):
    """
    Response model received when fetching prim paths in the current stage.
    """

    prim_paths: list[str] = Field(description="A list of prim paths")


class TextureTypesResponseModel(BaseServiceModel):
    """
    Response model received when fetching the available texture types.
    """

    texture_types: list[str] = Field(description="A list of texture types")


# REQUEST MODELS


class ReplaceTexturesRequestModel(BaseServiceModel):
    """
    Request body model for replacing the textures of a given material prim.
    """

    force: bool = Field(
        default=False,
        description="Whether to bypass source checks after confirming the exact current target-layer values",
    )
    textures: list[tuple[str, Path]] = Field(
        description="A list of prim paths (shader input paths) and their corresponding texture paths"
    )
    expected_current_textures: list[tuple[str, str | None]] | None = Field(
        default=None,
        description="Exact current target-layer values required when force is true",
    )

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Validate one texture replacement request as an atomic batch.

        Args:
            instance_model: Parsed request whose target paths and values are validated.

        Returns:
            The unchanged request after every target and asset passes validation.

        Raises:
            ValueError: If force confirmation, target uniqueness, target sets, USD inputs, or assets are invalid.
            RuntimeError: If the current stage or shader registry cannot be read.
        """
        if instance_model.force and instance_model.expected_current_textures is None:
            raise ValueError("Forced texture replacement requires expected current values")
        if not instance_model.force and instance_model.expected_current_textures is not None:
            raise ValueError("Expected current values are only valid for forced texture replacement")

        texture_paths = [path for path, _ in instance_model.textures]
        expected_paths = [path for path, _ in instance_model.expected_current_textures or []]
        if len(texture_paths) != len(set(texture_paths)):
            raise ValueError("Texture replacement target paths must be unique")
        if len(expected_paths) != len(set(expected_paths)):
            raise ValueError("Expected texture target paths must be unique")
        if instance_model.expected_current_textures is not None and set(expected_paths) != set(texture_paths):
            raise ValueError("Expected texture target paths must match the replacement batch")

        TextureReplacementsValidators.get_texture_input_types(texture_paths, instance_model.context_name)
        for texture_batch, force in (
            (instance_model.textures, instance_model.force),
            (instance_model.expected_current_textures or [], True),
        ):
            for texture_entry in texture_batch:
                TextureReplacementsValidators.is_valid_texture_asset(texture_entry, force)
        return instance_model


class MaterialTypeRequestModel(BaseServiceModel):
    """
    Request body model for the type of material an action creates or converts to.
    """

    model_config = ConfigDict(extra="forbid")

    # Required: an MCP client sends no body for an omitted optional field, and the route needs one
    translucent: bool = Field(description="True for a translucent (glass) material, false for an opaque one.")
