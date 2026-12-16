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

from unittest.mock import patch

from omni.flux.prim_name.core import PrimNameCoreExtension, get_prim_name_core_instance
from omni.flux.prim_name.core import extension as extension_module
from omni.kit.test import AsyncTestCase

__all__ = ["TestPrimNameCoreExtension"]


class TestPrimNameCoreExtension(AsyncTestCase):
    """Test the core lifecycle that the extension controls."""

    async def test_getter_returns_one_core_per_context_and_raises_after_shutdown(self):
        """Create one core for each context, and create no core after shutdown."""
        # Use a private cache, so that the hooks do not destroy the cores of the running extension.
        cache_patch = patch.object(extension_module, "_instances", None)
        cache_patch.start()
        self.addCleanup(cache_patch.stop)
        extension = PrimNameCoreExtension()
        extension.on_startup(None)

        default_core = get_prim_name_core_instance()
        other_core = get_prim_name_core_instance(context_name="other")
        self.assertIs(get_prim_name_core_instance(context_name=""), default_core)
        self.assertIs(get_prim_name_core_instance(context_name="other"), other_core)
        self.assertIsNot(default_core, other_core)

        extension.on_shutdown()
        with self.assertRaises(RuntimeError):
            get_prim_name_core_instance()
        with self.assertRaises(RuntimeError):
            get_prim_name_core_instance(context_name="other")
