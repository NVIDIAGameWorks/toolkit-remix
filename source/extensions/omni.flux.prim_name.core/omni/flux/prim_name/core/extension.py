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

import carb
import omni.ext

from .core import PrimNameCore as _PrimNameCore

__all__ = ["PrimNameCoreExtension", "get_prim_name_core_instance"]

# The cores by USD context name. None while the extension is not active.
_instances: dict[str, _PrimNameCore] | None = None


def get_prim_name_core_instance(context_name: str = "") -> _PrimNameCore:
    """Return the core for the USD context. Create it at the first call for that context.

    Args:
        context_name: The name of the USD context that holds the stage.

    Raises:
        RuntimeError: If the extension is not active.
    """
    if _instances is None:
        raise RuntimeError("The prim name core extension is not active.")
    instance = _instances.get(context_name)
    if instance is None:
        instance = _PrimNameCore(context_name=context_name)
        _instances[context_name] = instance
    return instance


class PrimNameCoreExtension(omni.ext.IExt):
    """Let the getter create cores while the extension is active, and destroy them at shutdown."""

    def on_startup(self, _):
        """Let the getter create cores."""
        global _instances
        carb.log_info("[omni.flux.prim_name.core] Startup")
        _instances = {}

    def on_shutdown(self):
        """Destroy each core and stop the getter from creating new cores."""
        global _instances
        carb.log_info("[omni.flux.prim_name.core] Shutdown")
        instances, _instances = _instances or {}, None
        for instance in instances.values():
            instance.destroy()
