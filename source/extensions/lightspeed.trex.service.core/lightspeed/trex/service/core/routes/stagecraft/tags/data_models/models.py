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
    "AddTagPrimsRequestModel",
    "CreateTagRequestModel",
    "PrimPathParamModel",
    "RemoveTagPrimsRequestModel",
    "RenameTagRequestModel",
    "TagNameResponseModel",
    "TagNamesResponseModel",
    "TagPathParamModel",
]

from omni.flux.custom_tags.core import CustomTagsCore
from omni.flux.service.shared import BaseServiceModel
from pydantic import Field, field_validator, model_validator
from pydantic_core.core_schema import ValidationInfo

from .validators import TagsValidators


class TagPathParamModel(BaseServiceModel):
    """An existing tag addressed by its name."""

    tag_name: str = Field(description="The tag's name.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model, info: ValidationInfo):
        """Resolve the tag against the path dependency's USD context."""
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        TagsValidators.tag_exists(instance_model.tag_name, context_name)
        return instance_model


class PrimPathParamModel(BaseServiceModel):
    """An existing prim whose tags can be queried."""

    prim_path: str = Field(description="The prim's absolute path.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model, info: ValidationInfo):
        """Resolve the prim against the path dependency's USD context."""
        if not info.context:
            raise ValueError("Context name is required")
        context_name = info.context.get("context_name")
        TagsValidators.prims_exist([instance_model.prim_path], context_name)
        return instance_model


class CreateTagRequestModel(BaseServiceModel):
    """A valid unused name for an empty tag."""

    tag_name: str = Field(description="The tag's name: letters, digits and underscores, not starting with a digit.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Refuse invalid or occupied names in the injected USD context."""
        CustomTagsCore.validate_tag_name(instance_model.tag_name)
        TagsValidators.tag_is_free(instance_model.tag_name, instance_model.context_name)
        return instance_model


class RenameTagRequestModel(BaseServiceModel):
    """A valid unused replacement name for a tag."""

    new_name: str = Field(description="The tag's name: letters, digits and underscores, not starting with a digit.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Refuse invalid or occupied names in the injected USD context."""
        CustomTagsCore.validate_tag_name(instance_model.new_name)
        TagsValidators.tag_is_free(instance_model.new_name, instance_model.context_name)
        return instance_model


class AddTagPrimsRequestModel(BaseServiceModel):
    """A nonempty batch of existing prims to add to a tag."""

    prim_paths: list[str] = Field(
        min_length=1, description="Absolute paths of the prims, such as /RootNode/meshes/mesh_0AB745B8BEE1F16B."
    )

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Refuse the entire batch if any prim is missing from the injected USD context."""
        TagsValidators.prims_exist(instance_model.prim_paths, instance_model.context_name)
        return instance_model


class RemoveTagPrimsRequestModel(BaseServiceModel):
    """A nonempty batch of prim paths to remove, including stale targets."""

    prim_paths: list[str] = Field(
        min_length=1, description="Absolute paths of the prims, such as /RootNode/meshes/mesh_0AB745B8BEE1F16B."
    )

    @field_validator("prim_paths")
    @classmethod
    def paths_are_prim_paths(cls, prim_paths: list[str]) -> list[str]:
        """Validate path syntax without refusing targets whose prims are gone."""
        return TagsValidators.are_prim_paths(prim_paths)


class TagNameResponseModel(BaseServiceModel):
    """The name actually created or assigned by a rename."""

    tag_name: str = Field(description="The tag's name, which can differ from the one asked for.")


class TagNamesResponseModel(BaseServiceModel):
    """The sorted names of the tags matching a query."""

    tag_names: list[str] = Field(description="The tags' names.")
