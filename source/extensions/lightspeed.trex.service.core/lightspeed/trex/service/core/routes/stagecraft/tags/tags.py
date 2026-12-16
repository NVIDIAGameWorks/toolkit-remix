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

__all__ = ["TagsService"]

from lightspeed.trex.asset_replacements.core.shared.data_models import PrimPathsResponseModel
from omni.flux.custom_tags.core import CustomTagsCore
from omni.flux.service.factory import ServiceBase

from ....saving import auto_save_after
from ..validators import StageCraftValidators
from .data_models import (
    AddTagPrimsRequestModel,
    CreateTagRequestModel,
    PrimPathParamModel,
    RemoveTagPrimsRequestModel,
    RenameTagRequestModel,
    TagNameResponseModel,
    TagNamesResponseModel,
    TagPathParamModel,
)


class TagsService(ServiceBase):
    """Expose project tags and their membership through REST endpoints."""

    def __init__(self, context_name: str):
        """Build the service for the supplied USD context.

        Args:
            context_name: The USD context whose project owns the tags.
        """
        self.__context_name = context_name

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for project tags."""
        return "/tags"

    def register_endpoints(self):
        """Register the project's tag and membership endpoints."""
        context_name = self.__context_name
        tag_name_description = "The tag's name."

        @self.router.get(
            path="/",
            operation_id="list_tags",
            description="List the names of the project's tags. A tag is a named set of prims.",
            response_model=TagNamesResponseModel,
        )
        async def list_tags() -> TagNamesResponseModel:
            try:
                StageCraftValidators.project_is_open(context_name)
            except ValueError as error:
                ServiceBase.raise_error(422, error)
            core = CustomTagsCore(context_name=context_name)
            return TagNamesResponseModel(tag_names=sorted(core.get_tag_name(path) for path in core.get_all_tags()))

        @self.router.post(
            path="/",
            operation_id="create_tag",
            description=(
                "Create an empty tag. Returns its name, which gets a number added when traces of an old tag hold that name."
            ),
            response_model=TagNameResponseModel,
        )
        @auto_save_after(context_name)
        async def create_tag(
            body: ServiceBase.inject_hidden_fields(CreateTagRequestModel, context_name=context_name),
        ) -> TagNameResponseModel:
            core = CustomTagsCore(context_name=context_name)
            return TagNameResponseModel(tag_name=core.create_tag(body.tag_name))

        @self.router.put(
            path="/{tag_name}",
            operation_id="rename_tag",
            description="Rename a tag. Returns its new name. The prims in it stay in it and keep their own names.",
            response_model=TagNameResponseModel,
        )
        @auto_save_after(context_name)
        async def rename_tag(
            body: ServiceBase.inject_hidden_fields(RenameTagRequestModel, context_name=context_name),
            tag: TagPathParamModel = ServiceBase.validate_path_param(
                TagPathParamModel, description=tag_name_description, context_name=context_name
            ),
        ) -> TagNameResponseModel:
            core = CustomTagsCore(context_name=context_name)
            tag_path = core.get_tag_path(tag.tag_name)
            return TagNameResponseModel(tag_name=core.rename_tag(tag_path, body.new_name))

        @self.router.delete(
            path="/{tag_name}",
            operation_id="delete_tag",
            description="Delete a tag. The prims in it stay in the project.",
        )
        @auto_save_after(context_name)
        async def delete_tag(
            tag: TagPathParamModel = ServiceBase.validate_path_param(
                TagPathParamModel, description=tag_name_description, context_name=context_name
            ),
        ) -> str:
            """Delete the root-layer tag and return 500 if Kit cannot make the edit."""
            core = CustomTagsCore(context_name=context_name)
            if not core.delete_tags([core.get_tag_path(tag.tag_name)]):
                ServiceBase.raise_error(500, f"Could not delete tag '{tag.tag_name}'. See the Kit log for the cause.")
            return "OK"

        @self.router.get(
            path="/{tag_name}/prims",
            operation_id="list_prims_for_tag",
            description="List the paths of the prims in a tag.",
            response_model=PrimPathsResponseModel,
        )
        async def list_prims_for_tag(
            tag: TagPathParamModel = ServiceBase.validate_path_param(
                TagPathParamModel, description=tag_name_description, context_name=context_name
            ),
        ) -> PrimPathsResponseModel:
            core = CustomTagsCore(context_name=context_name)
            return PrimPathsResponseModel(
                prim_paths=sorted(str(path) for path in core.get_tag_prims(core.get_tag_path(tag.tag_name)))
            )

        @self.router.post(
            path="/{tag_name}/prims",
            operation_id="assign_prims_to_tag",
            description="Add prims to a tag. Returns the paths of every prim in the tag afterwards.",
            response_model=PrimPathsResponseModel,
        )
        @auto_save_after(context_name)
        async def assign_prims_to_tag(
            body: ServiceBase.inject_hidden_fields(AddTagPrimsRequestModel, context_name=context_name),
            tag: TagPathParamModel = ServiceBase.validate_path_param(
                TagPathParamModel, description=tag_name_description, context_name=context_name
            ),
        ) -> PrimPathsResponseModel:
            core = CustomTagsCore(context_name=context_name)
            tag_path = core.get_tag_path(tag.tag_name)
            if not core.add_prims_to_tag(body.prim_paths, tag_path):
                ServiceBase.raise_error(
                    500, f"Could not add prims to tag '{tag.tag_name}'. See the Kit log for the cause."
                )
            return PrimPathsResponseModel(prim_paths=sorted(str(path) for path in core.get_tag_prims(tag_path)))

        @self.router.delete(
            path="/{tag_name}/prims",
            operation_id="unassign_prims_from_tag",
            description="Take prims out of a tag. Returns the paths of the prims left in it.",
            response_model=PrimPathsResponseModel,
        )
        @auto_save_after(context_name)
        async def unassign_prims_from_tag(
            body: ServiceBase.inject_hidden_fields(RemoveTagPrimsRequestModel, context_name=context_name),
            tag: TagPathParamModel = ServiceBase.validate_path_param(
                TagPathParamModel, description=tag_name_description, context_name=context_name
            ),
        ) -> PrimPathsResponseModel:
            core = CustomTagsCore(context_name=context_name)
            tag_path = core.get_tag_path(tag.tag_name)
            if not core.remove_prims_from_tag(body.prim_paths, tag_path):
                ServiceBase.raise_error(
                    500, f"Could not take prims out of tag '{tag.tag_name}'. See the Kit log for the cause."
                )
            return PrimPathsResponseModel(prim_paths=sorted(str(path) for path in core.get_tag_prims(tag_path)))

        @self.router.get(
            path="/by-prim/{prim_path:path}",
            operation_id="list_tags_for_prim",
            description="List every tag a prim is in, by name.",
            response_model=TagNamesResponseModel,
        )
        async def list_tags_for_prim(
            prim: PrimPathParamModel = ServiceBase.validate_path_param(
                PrimPathParamModel, description="The prim's absolute path.", context_name=context_name
            ),
        ) -> TagNamesResponseModel:
            core = CustomTagsCore(context_name=context_name)
            return TagNamesResponseModel(
                tag_names=sorted(core.get_tag_name(path) for path in core.get_prim_tags(prim.prim_path))
            )
