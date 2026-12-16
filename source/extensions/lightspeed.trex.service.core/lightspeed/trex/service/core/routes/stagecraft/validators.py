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

__all__ = ["StageCraftValidators"]

from omni.usd import get_context
from pxr import Sdf


class StageCraftValidators:
    """Validate what the requests of several StageCraft areas share."""

    @staticmethod
    def project_is_open(context_name: str) -> None:
        """Require an open project in the requested USD context.

        Raises:
            ValueError: If the USD context does not exist or has no open stage.
        """
        context = get_context(context_name)
        if not context or not context.get_stage():
            raise ValueError("No project is open. Open a project first.")

    @staticmethod
    def is_prim_path(path: str) -> str:
        """Require an absolute prim path, without requiring the prim to exist.

        Returns:
            The unchanged path.

        Raises:
            ValueError: If the path is malformed, relative, or not a prim path.
        """
        if (
            not Sdf.Path.IsValidPathString(path)
            or not (prim_path := Sdf.Path(path)).IsAbsolutePath()
            or not prim_path.IsPrimPath()
        ):
            raise ValueError(f"'{path}' is not an absolute prim path.")
        return path
