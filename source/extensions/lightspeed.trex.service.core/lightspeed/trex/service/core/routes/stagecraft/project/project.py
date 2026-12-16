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

__all__ = ["ProjectManagerService"]

from lightspeed.common.constants import GlobalEventNames, LayoutFiles
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.layer_manager.core.data_models import LayerResponseModel, OpenProjectPathParamModel
from lightspeed.trex.recent_projects.core import RecentProjectsCore
from lightspeed.trex.recent_projects.core.data_models import RecentProjectsResponseModel
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.service.factory import ServiceBase


class ProjectManagerService(ServiceBase):
    def __init__(self, context_name: str = ""):
        """
        A service class that provides access to project management functionality in a RestAPI.

        Args:
            context_name: The USD context name
        """

        self.__context_name = context_name
        self.__layer_core = LayerManagerCore(context_name=context_name)
        self.__stage_core = Setup(context_name)
        self.__recent_core = RecentProjectsCore()

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        return "/project"

    def register_endpoints(self):
        @self.router.get(
            path="/",
            operation_id="get_loaded_project",
            description="Get the currently loaded project if one is loaded.",
            response_model=LayerResponseModel,
        )
        async def get_loaded_project() -> LayerResponseModel:
            try:
                return self.__layer_core.get_loaded_project_with_data_models()
            except ValueError as e:
                raise ServiceBase.raise_error(404, e) from e

        @self.router.get(
            path="/recent",
            operation_id="get_recent_projects",
            description="List the projects opened recently, newest first. Open one by its path.",
            response_model=RecentProjectsResponseModel,
        )
        async def get_recent_projects() -> RecentProjectsResponseModel:
            return self.__recent_core.get_recent_projects_with_data_models()

        @self.router.put(
            path="/{layer_id:path}",
            operation_id="open_project",
            description=(
                "Open a project. Refused while the open project has unsaved changes, unless `force` is true. In code "
                "mode, open it in a block of its own."
            ),
        )
        async def open_project(
            layer_id: str = ServiceBase.validate_path_param(
                OpenProjectPathParamModel, description="Project identifier for the project to open as project"
            ),
            force: bool = ServiceBase.describe_query_param(
                False, "Discard the open project's unsaved changes. Set it only when the user chose to."
            ),
        ) -> str:
            self.__refuse_unsaved_changes(force, "open another project")
            self.__layer_core.open_project_with_data_models(layer_id)
            # The Remix window shows a project it opens on its Modding tab: ask it to show this one too. The headless
            # app has no window to answer.
            _get_event_manager_instance().call_global_custom_event(
                GlobalEventNames.OPEN_WORKSPACE.value, LayoutFiles.WORKSPACE_PAGE, self.__context_name
            )
            return "OK"

        @self.router.delete(
            path="/",
            operation_id="close_project",
            description=(
                "Close the currently open project. Refused while it has unsaved changes, unless `force` is true. In "
                "code mode, close it in a block of its own."
            ),
        )
        async def close_project(
            force: bool = ServiceBase.describe_query_param(
                False, "Discard the project's unsaved changes. Set it only when the user chose to."
            ),
        ) -> str:
            self.__refuse_unsaved_changes(force, "close the project")
            return self.__layer_core.close_project_with_data_models(force=force) or "OK"

    def __refuse_unsaved_changes(self, force: bool, action: str) -> None:
        """Refuse (403) to replace or close a project that has unsaved changes, unless `force` discards them.

        Unsaved changes are layers with unsaved edits or Kit's pending-edit flag (`Setup.has_unsaved_changes`). Saving
        the layers one by one leaves the flag up, as the Remix window's per-layer save does; only a project save clears
        it, so the refusal asks for one.

        Args:
            force: Whether the caller chose to discard the unsaved changes.
            action: What the caller was asked to do, for the message.
        """
        if not force and self.__stage_core.has_unsaved_changes():
            ServiceBase.raise_error(
                403,
                f"Cannot {action}: the open project has unsaved changes. Saving its layers one by one is not enough: "
                "ask the user to save the project in the Remix window (File > Save), or set force to true to discard "
                "the changes, only when the user chose to.",
            )
