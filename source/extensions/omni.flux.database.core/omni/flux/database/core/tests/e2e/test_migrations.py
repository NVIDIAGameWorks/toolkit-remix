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

__all__ = ["TestMigrationManager"]

import pathlib
import tempfile

from omni.flux.database.core.migration_spec import MigrationSpec
from omni.flux.database.core.migrations import MigrationManager, generate_revision
from omni.flux.database.core.tests.e2e.migration_scaffold import scaffold_versions, write_revision
from omni.kit.test import AsyncTestCase
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, inspect


class TestMigrationManager(AsyncTestCase):
    """Check that the manager starts the Alembic flow and releases the file."""

    async def setUp(self):
        """Create a temporary versions directory and schema metadata."""
        self._temporary_directory = tempfile.TemporaryDirectory()
        self._root = pathlib.Path(self._temporary_directory.name)
        # A space in the path checks that Alembic does not split version_locations on spaces.
        self._versions_path = scaffold_versions(self._root / "domain versions")
        # A percent sign in the path checks that the Alembic options escape it.
        self._database_path = self._root / "100% done.sqlite"
        self._database_url = f"sqlite:///{self._database_path.as_posix()}"
        self._metadata = MetaData()
        Table(
            "widgets", self._metadata, Column("id", Integer, primary_key=True), Column("name", String, nullable=False)
        )
        Table(
            "gadgets", self._metadata, Column("id", Integer, primary_key=True), Column("label", String, nullable=False)
        )

    async def tearDown(self):
        """Remove the temporary project after each migration context exits."""
        self._temporary_directory.cleanup()

    async def test_auto_upgrade_with_empty_database_applies_revisions_to_head(self):
        """Apply the shipped revision to an empty database and stamp its head."""
        # Upgrade the empty database and expect the shipped revision and its tables.
        with self._make_manager() as manager:
            self.assertIsNone(manager.get_current_revision())
            manager.auto_upgrade()
            self.assertEqual(manager.get_current_revision(), "initial")
        self.assertEqual(self._table_names(), {"widgets", "gadgets", "alembic_version"})

    async def test_auto_upgrade_without_revisions_raises(self):
        """Refuse to start when the versions directory has no revisions."""
        # Use a versions directory without revisions and expect an error without a schema change.
        empty_versions = scaffold_versions(self._root / "empty", initial_revision=False)
        manager = MigrationManager(self._database_url, empty_versions, metadata=self._metadata)
        with manager, self.assertRaisesRegex(RuntimeError, "no revisions"):
            manager.auto_upgrade()
        self.assertEqual(self._table_names(), set())

    async def test_generate_revision_writes_model_changes_once(self):
        """Write a revision with the model tables, then write nothing when the models have no changes."""
        # Generate from an empty versions directory and expect one revision file from the shared template.
        specification = MigrationSpec(self._metadata, self._root / "generated versions")
        revision_path = generate_revision(specification, "create widgets")
        self.assertEqual([path.name for path in specification.versions_path.glob("*.py")], [revision_path.name])
        self.assertIn("SPDX-License-Identifier", revision_path.read_text(encoding="utf-8"))
        # Upgrade a new database with the generated revision and expect the model tables at that revision.
        manager = MigrationManager(self._database_url, specification.versions_path, metadata=self._metadata)
        with manager:
            manager.auto_upgrade()
            self.assertIn(manager.get_current_revision(), revision_path.name)
        self.assertEqual(self._table_names(), {"widgets", "gadgets", "alembic_version"})
        # Generate again without a model change and expect no new file.
        self.assertIsNone(generate_revision(specification, "no change"))
        self.assertEqual([path.name for path in specification.versions_path.glob("*.py")], [revision_path.name])

    async def test_auto_upgrade_with_failed_revision_keeps_previous_schema(self):
        """Roll back all statements of a revision that fails."""
        # Add a revision that creates a table, then fails, after the initial revision.
        write_revision(
            self._versions_path,
            "partial",
            "initial",
            "partial",
            "op.create_table('parts', sa.Column('id', sa.Integer(), primary_key=True))\n"
            "raise RuntimeError('second step failed')",
            "pass",
        )
        # Upgrade and expect the error, the initial revision, and no table from the failed revision.
        with self._make_manager() as manager:
            with self.assertRaisesRegex(RuntimeError, "second step failed"):
                manager.auto_upgrade()
            self.assertEqual(manager.get_current_revision(), "initial")
        self.assertEqual(self._table_names(), {"widgets", "gadgets", "alembic_version"})

    async def test_context_manager_exit_releases_file_handles(self):
        """Permit database file deletion after the migration context exits."""
        # Apply the schema so the migration context opens the database file.
        with self._make_manager() as manager:
            manager.auto_upgrade()
            self.assertIn("widgets", self._table_names())
        # Delete the file after context exit and expect no open handle to prevent removal.
        self._database_path.unlink()
        self.assertFalse(self._database_path.exists())

    def _make_manager(self) -> MigrationManager:
        """Create a migration manager for the temporary database and versions directory."""
        return MigrationManager(self._database_url, self._versions_path, metadata=self._metadata)

    def _table_names(self) -> set[str]:
        """Return the database table names and release the inspection engine."""
        engine = create_engine(self._database_url)
        try:
            return set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
