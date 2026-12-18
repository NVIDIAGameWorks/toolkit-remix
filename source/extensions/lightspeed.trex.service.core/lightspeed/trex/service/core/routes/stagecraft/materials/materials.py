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

__all__ = ["MaterialsService"]

from http import HTTPStatus

from lightspeed.trex.asset_replacements.core.shared.data_models import PrimTexturesPathParamModel
from lightspeed.trex.material_replacements.core.shared import MaterialReplacementsCore
from lightspeed.trex.material_replacements.core.shared.data_models import MaterialInputsResponseModel
from omni.flux.service.factory import ServiceBase

from ....saving import auto_save_after
from .data_models import SetMaterialInputsRequestModel


class MaterialsService(ServiceBase):
    """Expose the material panel's shader inputs through REST."""

    def __init__(self, context_name: str):
        """Build the service for the supplied USD context.

        Args:
            context_name: The USD context whose project holds the materials.
        """
        self.__context_name = context_name

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for materials."""
        return "/materials"

    def register_endpoints(self):
        """Register the endpoints that read and set material inputs."""
        context_name = self.__context_name

        @self.router.get(
            path="/{prim_path:path}/inputs",
            operation_id="get_material_inputs",
            description=(
                "Get every input of a material except hidden ones, textures included: its path, type, value, "
                "default, its label, description, group and enable_if condition from the MDL, and overridden_by, "
                "the path of the texture input whose DDS file the game uses instead of a value. search keeps the "
                "inputs that have each of its words, in "
                "any case, in their name, label or texture file name; textures keeps only texture inputs (true) or "
                "only the others (false)."
            ),
            response_model=MaterialInputsResponseModel,
        )
        async def get_material_inputs(
            params: PrimTexturesPathParamModel = ServiceBase.validate_path_param(
                PrimTexturesPathParamModel,
                description="The material, as get_prim_materials returns it",
                context_name=context_name,
            ),
            search: str | None = ServiceBase.describe_query_param(
                None, "Words each input must have in its name, label or texture file name, in any case"
            ),
            textures: bool | None = ServiceBase.describe_query_param(
                None, "True for texture inputs only, false for the other inputs only"
            ),
        ) -> MaterialInputsResponseModel:
            """Read a material's inputs and their MDL defaults, the matching ones only when filtered."""
            try:
                return MaterialInputsResponseModel(
                    inputs=MaterialReplacementsCore(context_name).get_material_inputs(
                        params.prim_path, search=search, textures=textures
                    )
                )
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)

        @self.router.put(
            path="/inputs",
            operation_id="set_material_inputs",
            description=(
                "Set material inputs, textures included, as one undo step: all of them, or none. To reset an input, "
                "send its default. A value outside the input's MDL hard range or choices is refused. A material "
                "whose source is game (see get_prim_materials) is shared by other objects, which change too: tell "
                "the user."
            ),
        )
        @self.router.set_api_version((2, 0), replaces=("override_textures",))
        @auto_save_after(context_name)
        async def set_material_inputs(
            body: ServiceBase.inject_hidden_fields(SetMaterialInputsRequestModel, context_name=context_name),
        ):
            """Set a batch of material inputs as one undo step."""
            try:
                MaterialReplacementsCore(context_name).set_material_inputs(body.inputs)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
