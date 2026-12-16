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

from .e2e.test_action_delete_restore import TestDeleteRestoreActionWidgetPlugin
from .e2e.test_mesh_groups_header import TestMeshGroupsHeader
from .e2e.test_widget import TestStageManagerPluginWidget
from .unit.test_action_assign_category import TestAssignCategoryActionWidgetPlugin
from .unit.test_action_delete_restore import TestDeleteRestoreActionWidgetPluginUnit
from .unit.test_action_light_clipboard import TestLightClipboardMenuPlugin
from .unit.test_action_nickname_toggle import TestNicknameToggleActionWidgetPlugin
from .unit.test_action_rename_prim import TestPrimRenameNameActionWidgetPlugin
from .unit.test_action_remap_skeleton import TestRemapSkeletonActionWidgetPlugin
from .unit.test_focus_in_viewport import TestFocusInViewportActionWidgetPlugin
from .unit.test_submit_comfyui_job import TestSubmitComfyUIJobActionWidgetPlugin
from .unit.test_extension import TestLightspeedStageManagerUSDWidgetPluginsExtension

__all__ = [
    "TestAssignCategoryActionWidgetPlugin",
    "TestDeleteRestoreActionWidgetPlugin",
    "TestDeleteRestoreActionWidgetPluginUnit",
    "TestFocusInViewportActionWidgetPlugin",
    "TestLightClipboardMenuPlugin",
    "TestLightspeedStageManagerUSDWidgetPluginsExtension",
    "TestMeshGroupsHeader",
    "TestNicknameToggleActionWidgetPlugin",
    "TestPrimRenameNameActionWidgetPlugin",
    "TestRemapSkeletonActionWidgetPlugin",
    "TestStageManagerPluginWidget",
    "TestSubmitComfyUIJobActionWidgetPlugin",
]
