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

__all__ = ["scaffold_versions", "write_revision"]

import pathlib
import textwrap


def scaffold_versions(versions_path: pathlib.Path, *, initial_revision: bool = True) -> pathlib.Path:
    """Create a domain versions directory for the shared Alembic environment.

    Args:
        versions_path: Directory that receives the revision files.
        initial_revision: Write an ``initial`` revision that creates the tables of the target metadata.

    Returns:
        The versions directory for the migration manager or specification.
    """
    versions_path.mkdir(parents=True, exist_ok=True)
    if initial_revision:
        write_revision(
            versions_path,
            "initial",
            None,
            "initial schema",
            "op.get_context().opts['target_metadata'].create_all(op.get_bind())",
            "pass",
        )
    return versions_path


def write_revision(
    versions_path: pathlib.Path,
    revision: str,
    down_revision: str | None,
    message: str,
    upgrade_body: str,
    downgrade_body: str,
) -> pathlib.Path:
    """Write an Alembic revision to the versions directory.

    Args:
        versions_path: The directory that holds the revision files.
        revision: The revision identifier of the new file.
        down_revision: The parent revision identifier, or ``None`` for the initial revision.
        message: The revision message used in the docstring and file name.
        upgrade_body: Unindented Python statements for ``upgrade()``.
        downgrade_body: Unindented Python statements for ``downgrade()``.

    Returns:
        The path of the written revision file.
    """
    down_revision_literal = "None" if down_revision is None else f'"{down_revision}"'
    slug = message.lower().replace(" ", "_")
    content = (
        f'"""{message}"""\n\nimport sqlalchemy as sa\nfrom alembic import op\n\n'
        f'revision = "{revision}"\ndown_revision = {down_revision_literal}\nbranch_labels = None\ndepends_on = None\n\n\n'
        'def upgrade() -> None:\n    """Upgrade schema."""\n'
        f"{textwrap.indent(upgrade_body, '    ')}\n\n\n"
        'def downgrade() -> None:\n    """Downgrade schema."""\n'
        f"{textwrap.indent(downgrade_body, '    ')}\n"
    )
    versions_path.mkdir(parents=True, exist_ok=True)
    revision_path = versions_path / f"2026_08_19_1200-{revision}_{slug}.py"
    revision_path.write_text(content, encoding="utf-8")
    return revision_path
