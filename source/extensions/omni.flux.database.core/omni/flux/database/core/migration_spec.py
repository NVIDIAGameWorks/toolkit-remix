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

from __future__ import annotations

__all__ = ("MigrationSpec",)

import dataclasses
import pathlib

from sqlalchemy import MetaData


@dataclasses.dataclass(frozen=True, slots=True)
class MigrationSpec:
    """Specification for database migrations owned by a domain extension.

    This extension ships the Alembic environment (``env.py`` and ``script.py.mako``). The domain ships only its
    revision files.

    Args:
        metadata: The domain's SQLAlchemy metadata.
        versions_path: The domain directory that holds the Alembic revision files.
        reset_incompatible: Replace a file that Alembic cannot upgrade after its replacement migration succeeds.
            Incompatible files contain tables without an ``alembic_version`` table or a revision unknown to
            ``versions_path``. Migration failure preserves the original file. Use only for disposable,
            application-owned data. When ``False``, opening such a file raises.
    """

    metadata: MetaData
    versions_path: pathlib.Path
    reset_incompatible: bool = dataclasses.field(default=False, compare=False)
