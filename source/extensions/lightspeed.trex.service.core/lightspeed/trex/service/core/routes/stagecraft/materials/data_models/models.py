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

__all__ = ["SetMaterialInputsRequestModel"]

from lightspeed.trex.material_replacements.core.shared.data_models import MaterialValue
from omni.flux.service.shared import BaseServiceModel
from pydantic import ConfigDict, Field, model_validator

from ...validators import StageCraftValidators


class SetMaterialInputsRequestModel(BaseServiceModel):
    """Material inputs, textures included, to set as one undo step: pairs of a shader input path and its value."""

    model_config = ConfigDict(extra="forbid")

    inputs: list[tuple[str, MaterialValue]] = Field(
        min_length=1,
        max_length=256,
        description=(
            "Input paths (<shader>.inputs:<name>) and values, each in the input's type: a bool, a number, a color or "
            'vector as a list, the path of an ingested texture, or "" for no texture. To reset an input, send its '
            "default."
        ),
    )

    @model_validator(mode="after")
    @classmethod
    def root_validators(cls, instance_model):
        """Require an open project in the injected USD context; the core checks the inputs and values."""
        StageCraftValidators.project_is_open(instance_model.context_name)
        return instance_model
