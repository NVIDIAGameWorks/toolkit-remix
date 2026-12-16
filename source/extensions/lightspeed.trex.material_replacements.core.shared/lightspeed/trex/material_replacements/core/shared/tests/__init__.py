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

from .e2e.test_core import TestMaterialInputsE2E, TestMaterialReplacementsCoreE2E, TestTextureReplacementTransactionsE2E
from .e2e.test_material_actions import TestMaterialActions
from .e2e.test_validators import TestTextureReplacementsValidatorsE2E
from .unit.test_core import TestTextureReplacementValidation
from .unit.test_material_values import TestMaterialValues
from .unit.test_validators import TestTextureReplacementAssetValidation

__all__ = [
    "TestMaterialActions",
    "TestMaterialInputsE2E",
    "TestMaterialReplacementsCoreE2E",
    "TestMaterialValues",
    "TestTextureReplacementAssetValidation",
    "TestTextureReplacementTransactionsE2E",
    "TestTextureReplacementValidation",
    "TestTextureReplacementsValidatorsE2E",
]
