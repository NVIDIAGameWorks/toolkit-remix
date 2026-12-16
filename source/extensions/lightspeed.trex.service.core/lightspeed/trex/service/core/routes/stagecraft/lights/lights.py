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

__all__ = ["LightsService"]

from http import HTTPStatus

from lightspeed.trex.asset_replacements.core.shared.lights import LightsCore
from omni.flux.service.factory import ServiceBase
from omni.flux.utils.common.lights import LightTypes

from ....saving import auto_save_after
from ..validators import StageCraftValidators
from .data_models import (
    CreatedLightModel,
    CreatedLightsResponseModel,
    CreateLightsRequestModel,
    DeleteLightsRequestModel,
    LightModel,
    LightsResponseModel,
    SetLightPropertiesRequestModel,
)


class LightsService(ServiceBase):
    """Expose the lights the game draws, and the values it uses, through REST endpoints."""

    def __init__(self, context_name: str):
        """Build the service for the supplied USD context.

        Args:
            context_name: The USD context whose project holds the lights.
        """
        self.__context_name = context_name

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        """Return the route prefix for lights."""
        return "/lights"

    def register_endpoints(self):
        """Register the endpoints that list, change, add and delete lights."""
        context_name = self.__context_name

        @self.router.get(
            path="/",
            operation_id="list_lights",
            description=(
                "List the lights the game draws, with the values it uses and where each comes from. Pass prim_path "
                "for one model or game light. An instance, or a prim in one, lists the lights of the same prim in "
                "its model."
            ),
            response_model=LightsResponseModel,
            response_model_exclude_none=True,
        )
        async def list_lights(
            prim_path: str | None = ServiceBase.describe_query_param(
                None,
                "Only the lights at or under this prim: a model, an instance or a prim in one (for the same prim in "
                "its model), one of the game's lights, or /RootNode/lights for all of the game's lights.",
            ),
        ) -> LightsResponseModel:
            """List the lights at or under prim_path, or every light when it is None.

            Raises:
                KitServicesBaseException: 422 when no project is open, or the path is not an absolute prim path, names
                    no prim, or is under an instance whose model has no such prim.
            """
            core = LightsCore(context_name)
            try:
                StageCraftValidators.project_is_open(context_name)
                if prim_path is not None:
                    StageCraftValidators.is_prim_path(prim_path)
                light_paths = core.get_light_paths(prim_path)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            return LightsResponseModel(lights=[LightModel.from_light(light) for light in core.get_lights(light_paths)])

        @self.router.put(
            path="/",
            operation_id="set_light_properties",
            description=(
                "Change properties of one or more lights in one undo step. Each entry names a light and only what "
                "changes. A light in an instance changes the same light in its model. Returns those lights afterwards, "
                "at their paths in the model."
            ),
            response_model=LightsResponseModel,
            response_model_exclude_none=True,
        )
        @auto_save_after(context_name)
        async def set_light_properties(
            body: ServiceBase.inject_hidden_fields(SetLightPropertiesRequestModel, context_name=context_name),
        ) -> LightsResponseModel:
            """Change lights as one undo step and return every light sent, as it is afterwards.

            Raises:
                KitServicesBaseException: 422 when the request or the core refuses a change, which leaves the project as
                    it was; 500 when Kit fails a write.
            """
            core = LightsCore(context_name)
            try:
                light_paths = core.set_light_values(
                    {light.light_path: light.to_light_values() for light in body.lights},
                    {
                        light.light_path: LightTypes[light.light_type]
                        for light in body.lights
                        if light.light_type is not None
                    },
                )
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
            return LightsResponseModel(lights=[LightModel.from_light(light) for light in core.get_lights(light_paths)])

        @self.router.post(
            path="/",
            operation_id="create_lights",
            description=(
                "Add lights at the origin of models or game lights, in one undo step. Each shows wherever its parent "
                "is drawn. A parent in an instance adds the light to the same prim in its model, so it shows at every "
                "instance of that model. Returns the new lights, and for a parent in an instance each one's path there."
            ),
            response_model=CreatedLightsResponseModel,
            response_model_exclude_none=True,
        )
        @auto_save_after(context_name)
        async def create_lights(
            body: ServiceBase.inject_hidden_fields(CreateLightsRequestModel, context_name=context_name),
        ) -> CreatedLightsResponseModel:
            """Add lights as one undo step and return them in the order sent.

            Raises:
                KitServicesBaseException: 422 when the request or the core refuses a light, which adds none of them; 500
                    when Kit fails to create a light or write a value.
            """
            core = LightsCore(context_name)
            try:
                light_paths = core.create_lights([light.to_new_light() for light in body.lights])
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
            return CreatedLightsResponseModel(
                lights=[
                    CreatedLightModel.from_new_light(light, new_light.parent_path)
                    for light, new_light in zip(core.get_lights(light_paths), body.lights)
                ]
            )

        @self.router.delete(
            path="/",
            operation_id="delete_lights",
            description=(
                "Delete lights the project added, in one undo step, from every layer that defines them. Returns those "
                "layers. A light whose source is game or asset cannot be deleted."
            ),
            response_model=list[str],
        )
        @auto_save_after(context_name)
        async def delete_lights(
            body: ServiceBase.inject_hidden_fields(DeleteLightsRequestModel, context_name=context_name),
        ) -> list[str]:
            """Delete lights the project added as one undo step and return the layers the delete changed.

            Raises:
                KitServicesBaseException: 422 when the request or the core refuses a light, which deletes none of them;
                    500 when Kit leaves one in place.
            """
            try:
                return LightsCore(context_name).delete_lights(body.light_paths)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
