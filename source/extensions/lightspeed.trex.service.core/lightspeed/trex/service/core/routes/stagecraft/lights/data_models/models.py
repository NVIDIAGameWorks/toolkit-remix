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
    "CreateLightsRequestModel",
    "CreatedLightModel",
    "CreatedLightsResponseModel",
    "DeleteLightsRequestModel",
    "LightChangeModel",
    "LightIdentityModel",
    "LightModel",
    "LightPropertiesModel",
    "LightTargetModel",
    "LightsResponseModel",
    "NewLightModel",
    "NewLightPlaceModel",
    "SetLightPropertiesRequestModel",
]

import dataclasses
from typing import Annotated, Literal

from lightspeed.trex.asset_replacements.core.shared.lights import Light, LightsCore, LightSource, LightValues, NewLight
from omni.flux.service.shared import BaseServiceModel
from omni.flux.utils.common.lights import LightTypes
from pydantic import ConfigDict, Field, model_validator

from ...validators import StageCraftValidators
from .validators import LightsValidators

_COLOR = LightsCore.get_property("color")
_ColorComponent = Annotated[float, Field(ge=_COLOR.minimum, le=_COLOR.maximum, allow_inf_nan=False)]
_VALUE_FIELDS = frozenset(field.name for field in dataclasses.fields(LightValues))
# The API names a light type by its USD type name, which is its `LightTypes` member's name.
_LightTypeName = Literal[tuple(light_type.name for light_type in LightsCore.get_light_types())]


class LightPropertiesModel(BaseServiceModel):
    """The light properties the game reads."""

    intensity: float | None = LightsValidators.ranged_field(
        "intensity", "Brightness. The light gives off intensity x color x 2^exposure."
    )
    exposure: float | None = LightsValidators.ranged_field(
        "exposure", "Brightness in stops: +1 doubles the light, -1 halves it."
    )
    color: tuple[_ColorComponent, _ColorComponent, _ColorComponent] | None = Field(
        None, description="Red, green and blue, each 0 to 1. Change brightness with intensity or exposure, not color."
    )
    enable_color_temperature: bool | None = Field(None, description="Whether color_temperature tints the light.")
    color_temperature: float | None = LightsValidators.ranged_field(
        "color_temperature",
        "Kelvin, used while enable_color_temperature is true: about 2700 is warm, 6500 white, 10000 cool.",
    )
    radius: float | None = LightsValidators.ranged_field(
        "radius", "A sphere, disk or cylinder light's radius, in stage units."
    )
    width: float | None = LightsValidators.ranged_field("width", "A rect light's width, in stage units.")
    height: float | None = LightsValidators.ranged_field("height", "A rect light's height, in stage units.")
    length: float | None = LightsValidators.ranged_field("length", "A cylinder light's length, in stage units.")
    angle: float | None = LightsValidators.ranged_field(
        "angle", "A distant light's angular size, in degrees: a larger one gives softer shadows."
    )
    shaping_cone_angle: float | None = LightsValidators.ranged_field(
        "shaping_cone_angle", "A sphere, rect or disk light's cone, in degrees off its axis; 180 is no cone."
    )
    shaping_cone_softness: float | None = LightsValidators.ranged_field(
        "shaping_cone_softness", "How soft the cone's edge is; 0 is a hard edge."
    )
    shaping_focus: float | None = LightsValidators.ranged_field(
        "shaping_focus", "How much the light gathers toward the cone's axis; 0 spreads it evenly."
    )
    volumetric_radiance_scale: float | None = LightsValidators.ranged_field(
        "volumetric_radiance_scale", "How bright the light looks in fog and dust; 1 is unchanged."
    )

    def to_light_values(self) -> LightValues:
        """The properties as the lights core takes them."""
        return LightValues(**self.model_dump(include=_VALUE_FIELDS))


class LightIdentityModel(BaseServiceModel):
    """Which light the game draws, and where it comes from."""

    light_path: str = Field(description="The light's absolute path.")
    light_type: _LightTypeName = Field(description="The light's USD type.")
    source: LightSource = Field(
        description=(
            "Where the light comes from: game (captured from the game), asset (an asset's file) or project (added in "
            "this project). Only project lights can be deleted."
        )
    )


class LightModel(LightPropertiesModel, LightIdentityModel):
    """A light the game draws and the values it uses. A property the light's type does not have is left out."""

    @classmethod
    def from_light(cls, light: Light) -> "LightModel":
        """Build the model of a light the lights core read."""
        return cls(
            light_path=light.path,
            light_type=light.light_type.name,
            source=light.source,
            **dataclasses.asdict(light.values),
        )


class LightsResponseModel(BaseServiceModel):
    """Lights the game draws and the values it uses."""

    lights: list[LightModel] = Field(description="The lights: in stage order when listed, else in the order sent.")


class CreatedLightModel(LightModel):
    """A new light and the values it uses, with where the instance its parent was given in shows it."""

    instance_light_path: str | None = Field(
        None,
        description=(
            "The light's path in the instance parent_path is in, where that instance shows it. Left out for a parent "
            "outside instances."
        ),
    )

    @classmethod
    def from_new_light(cls, light: Light, parent_path: str) -> "CreatedLightModel":
        """Build the model of a light the lights core created for the parent given."""
        return cls.from_light(light).model_copy(
            update={"instance_light_path": LightsCore.get_instance_light_path(parent_path, light.path)}
        )


class CreatedLightsResponseModel(BaseServiceModel):
    """New lights and the values they use."""

    lights: list[CreatedLightModel] = Field(description="The new lights, in the order sent.")


class LightTargetModel(BaseServiceModel):
    """The light a change is for."""

    light_path: str = Field(
        description=(
            "The light's absolute path, as list_lights returns it. A light in an instance changes the same light in "
            "its model."
        )
    )
    light_type: _LightTypeName | None = Field(
        None, description="The light's type, as list_lights returns it. A light's type cannot change."
    )
    source: LightSource | None = Field(
        None, description="Where the light comes from, as list_lights returns it. A change ignores it."
    )


class LightChangeModel(LightPropertiesModel, LightTargetModel):
    """A light and the properties to change on it. A property left out or null keeps its value."""

    model_config = ConfigDict(extra="forbid")


class SetLightPropertiesRequestModel(BaseServiceModel):
    """Changes to one or more lights, made as one undo step."""

    model_config = ConfigDict(extra="forbid")

    lights: list[LightChangeModel] = Field(min_length=1, description="One entry per light to change.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Require prim paths, each given once, in the injected USD context's open project."""
        LightsValidators.are_light_paths(
            [light.light_path for light in instance_model.lights], instance_model.context_name
        )
        return instance_model


class NewLightPlaceModel(BaseServiceModel):
    """Where a new light goes, its type and its name."""

    parent_path: str = Field(
        description=(
            "Where to add the light: a model (/RootNode/meshes/mesh_<HASH>), one of the game's lights "
            "(/RootNode/lights/light_<HASH>), or a prim inside one. The light starts at that prim's origin. An "
            "instance, or a prim in one, adds the light to the same prim in its model."
        )
    )
    light_type: _LightTypeName = Field(description="The light's USD type.")
    name: str | None = Field(
        None,
        description=(
            "The light's name: letters, digits and underscores, starting with a letter or underscore. The type when "
            "left out; a taken name gets a number added."
        ),
    )


class NewLightModel(LightPropertiesModel, NewLightPlaceModel):
    """A light to add, and the properties to give it over the Remix window's defaults for its type."""

    model_config = ConfigDict(extra="forbid")

    def to_new_light(self) -> NewLight:
        """The light as the lights core takes it."""
        return NewLight(
            parent_path=self.parent_path,
            light_type=LightTypes[self.light_type],
            name=self.name,
            values=self.to_light_values(),
        )


class CreateLightsRequestModel(BaseServiceModel):
    """Lights to add where the game draws them, as one undo step."""

    model_config = ConfigDict(extra="forbid")

    lights: list[NewLightModel] = Field(min_length=1, description="One entry per light to add.")

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Require prim paths for the parents, in the injected USD context's open project."""
        StageCraftValidators.project_is_open(instance_model.context_name)
        for light in instance_model.lights:
            StageCraftValidators.is_prim_path(light.parent_path)
        return instance_model


class DeleteLightsRequestModel(BaseServiceModel):
    """Lights the project added, to delete as one undo step."""

    model_config = ConfigDict(extra="forbid")

    light_paths: list[str] = Field(
        min_length=1,
        description=(
            "The lights' absolute paths, as list_lights returns them. A light in an instance deletes the same light "
            "in its model."
        ),
    )

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Require prim paths, each given once, in the injected USD context's open project."""
        LightsValidators.are_light_paths(instance_model.light_paths, instance_model.context_name)
        return instance_model
