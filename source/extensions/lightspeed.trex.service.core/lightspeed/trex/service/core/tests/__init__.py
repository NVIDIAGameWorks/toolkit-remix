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

from .e2e.ingestcraft.test_ingestion import TestIngestionService
from .e2e.stagecraft.test_assets import TestAssetReplacementsService
from .e2e.stagecraft.test_comfyui import TestComfyUIService
from .e2e.stagecraft.test_import import TestImportService
from .e2e.stagecraft.test_jobs import TestJobsService
from .e2e.stagecraft.test_layers import TestLayerManagerService
from .e2e.stagecraft.test_lights import TestLightsService
from .e2e.stagecraft.test_materials import TestMaterialsService
from .e2e.stagecraft.test_project import TestProjectManagerService
from .e2e.stagecraft.test_saving import TestAutoSaveAfterEdits
from .e2e.stagecraft.test_stage import TestStageService
from .e2e.stagecraft.test_tags import TestTagsService
from .e2e.stagecraft.test_textures import TestTextureReplacementsService
from .unit.test_service import TestInstantiateServices, TestRoutesPackage

__all__ = [
    "TestAssetReplacementsService",
    "TestAutoSaveAfterEdits",
    "TestComfyUIService",
    "TestImportService",
    "TestIngestionService",
    "TestInstantiateServices",
    "TestJobsService",
    "TestLayerManagerService",
    "TestLightsService",
    "TestMaterialsService",
    "TestProjectManagerService",
    "TestRoutesPackage",
    "TestStageService",
    "TestTagsService",
    "TestTextureReplacementsService",
]
