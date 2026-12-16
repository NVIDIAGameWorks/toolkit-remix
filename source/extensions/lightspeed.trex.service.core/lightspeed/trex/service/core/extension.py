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

__all__ = ["TrexCoreServiceExtension"]

import carb
import omni.ext
from omni.flux.service.factory import get_instance as _get_service_factory_instance

from .routes import ROUTE_SERVICES as _ROUTE_SERVICES
from .saving import subscribe_job_auto_save
from .service import CoreService as _CoreService


class TrexCoreServiceExtension(omni.ext.IExt):
    """Own Toolkit routes and the queue save subscription."""

    def __init__(self):
        """Start with no service instance or save subscription."""
        super().__init__()

        self._core_service = None
        self._job_save_subscription = None

    def on_startup(self, _ext_id):
        """Register routes and subscribe to successful queue Apply operations."""
        carb.log_info("[lightspeed.trex.service.core] Startup")

        # Route services must register before CoreService resolves the configured service names
        # against the factory.
        _get_service_factory_instance().register_plugins(_ROUTE_SERVICES)

        self._core_service = _CoreService()
        self._job_save_subscription = subscribe_job_auto_save()

    def on_shutdown(self):
        """Remove the save subscription and unregister the Toolkit routes."""
        carb.log_info("[lightspeed.trex.service.core] Shutdown")
        self._job_save_subscription = None

        if self._core_service:
            self._core_service.destroy()
            self._core_service = None

        _get_service_factory_instance().unregister_plugins(_ROUTE_SERVICES)
