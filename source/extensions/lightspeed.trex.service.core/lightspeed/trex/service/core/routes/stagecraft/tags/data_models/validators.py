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

__all__ = ["TagsValidators"]

import omni.usd
from omni.flux.custom_tags.core import CustomTagsCore

from ...validators import StageCraftValidators

_MISSING_PRIM_DISPLAY_LIMIT = 10


class TagsValidators:
    """Validate tag requests before they reach the tag core."""

    @staticmethod
    def tag_exists(tag_name: str, context_name: str) -> str:
        """Require an existing tag with the exact requested name.

        Returns:
            The unchanged name of the existing tag.

        Raises:
            ValueError: If no project is open or no tag has the requested name.
        """
        StageCraftValidators.project_is_open(context_name)
        if CustomTagsCore(context_name=context_name).get_tag_path(tag_name) is None:
            raise ValueError(f"No tag is named '{tag_name}'.")
        return tag_name

    @staticmethod
    def tag_is_free(tag_name: str, context_name: str) -> str:
        """Refuse a name already used by a tag in the requested context.

        Returns:
            The unchanged unused tag name.

        Raises:
            ValueError: If no project is open or a tag already uses the requested name.
        """
        StageCraftValidators.project_is_open(context_name)
        if CustomTagsCore(context_name=context_name).get_tag_path(tag_name) is not None:
            raise ValueError(f"A tag named '{tag_name}' already exists.")
        return tag_name

    @staticmethod
    def prims_exist(prim_paths: list[str], context_name: str) -> list[str]:
        """Require every prim to exist, listing at most ten missing paths.

        Returns:
            The unchanged list of existing prim paths.

        Raises:
            ValueError: If no project is open, any path is malformed, relative, or not a prim path, or a prim is missing.
        """
        StageCraftValidators.project_is_open(context_name)
        TagsValidators.are_prim_paths(prim_paths)
        stage = omni.usd.get_context(context_name).get_stage()
        missing = [path for path in prim_paths if not stage.GetPrimAtPath(path).IsValid()]
        if missing:
            remaining_paths_suffix = (
                f"; and {len(missing) - _MISSING_PRIM_DISPLAY_LIMIT} more"
                if len(missing) > _MISSING_PRIM_DISPLAY_LIMIT
                else ""
            )
            raise ValueError(
                f"No prim exists at these paths: "
                f"{', '.join(missing[:_MISSING_PRIM_DISPLAY_LIMIT])}{remaining_paths_suffix}."
            )
        return prim_paths

    @staticmethod
    def are_prim_paths(prim_paths: list[str]) -> list[str]:
        """Require absolute prim paths without requiring the prims to exist.

        Returns:
            The unchanged list of absolute prim paths.

        Raises:
            ValueError: If any path is malformed, relative, or not a prim path.
        """
        for path in prim_paths:
            StageCraftValidators.is_prim_path(path)
        return prim_paths
