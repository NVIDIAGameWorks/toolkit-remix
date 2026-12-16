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

from omni.ext import IExt
from omni.mdl.neuraylib import ensure_running
from pxr import Ar

__all__ = ["MaterialApiExtension"]


class MaterialApiExtension(IExt):
    """Initialize the MDL backend for material API consumers."""

    def on_startup(self, _ext_id: str) -> None:
        """Enable MDL asset resolution before dependent extensions start.

        The USD resolver is created first, on this thread. MDL's background loads, such as the material library's
        preload once the app is ready, create it too, and a worker creating it while a Python call waits for it
        deadlocks the app: loading the resolver's plugins needs the Python lock that the waiting call holds.

        Args:
            _ext_id: Kit extension identifier.
        """
        Ar.GetResolver()
        ensure_running()
