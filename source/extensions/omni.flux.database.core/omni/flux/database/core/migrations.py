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

__all__ = ["MigrationManager", "generate_revision", "run_environment_migrations"]

import logging
import tempfile
import threading
from pathlib import Path
from typing import ClassVar

import carb
from alembic import command, context
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import MetaData, create_engine, engine_from_config, inspect, pool

from .migration_spec import MigrationSpec

# The shared Alembic environment: env.py and script.py.mako. Domains supply only their versions directory.
_SCRIPT_LOCATION = Path(__file__).parents[4] / "data" / "alembic"
# The dated file name template from the Alembic tutorial. Percent signs are doubled for option interpolation.
_FILE_TEMPLATE = "%%(year)d_%%(month).2d_%%(day).2d_%%(hour).2d%%(minute).2d-%%(rev)s_%%(slug)s"


class MigrationManager:
    """Manage Alembic migrations within a serialized SQLite migration context.

    Use a ``with`` block to serialize revision inspection, creation, and upgrade.
    """

    # Migrations use one process lock. Use per-directory locks if Alembic removes its shared context.
    _LOCK: ClassVar[threading.RLock] = threading.RLock()

    def __init__(self, database_url: str, versions_path: str | Path, metadata: MetaData):
        """Initialize the migration manager.

        Args:
            database_url: The synchronous database URL
            versions_path: The domain directory that holds the Alembic revision files
            metadata: The SQLAlchemy metadata describing the target schema
        """
        self._database_url = database_url
        self._versions_path = Path(versions_path).as_posix()
        self._metadata = metadata

        self._engine = create_engine(database_url)

        logging.getLogger("alembic").setLevel(logging.WARNING)
        logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

    def __enter__(self):
        """Serialize revision inspection and migrations until this context exits."""
        self._LOCK.acquire()
        return self

    def __exit__(self, exception_type, exception_value, exception_traceback):
        """Dispose the engine and release the migration lock after this context exits."""
        try:
            self._engine.dispose()
        finally:
            self._LOCK.release()

    def get_current_revision(self) -> str | None:
        """Return the database revision after a successful inspection."""
        with self._engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def is_incompatible(self) -> bool:
        """Return whether the database has data that Alembic cannot upgrade with this script directory.

        A database is incompatible when it has tables but no ``alembic_version`` table (it was not created by
        Alembic), or when its stored revision is not in the script directory (it was created by a newer or a
        different schema). A database at an older known revision is compatible: ``auto_upgrade()`` upgrades it.

        Raises:
            RuntimeError: The script directory or its revision graph cannot be loaded. This is a packaging error,
                not a database error, so the caller must not treat the database as incompatible.
        """
        table_names = inspect(self._engine).get_table_names()
        if not table_names:
            return False
        # Load the complete revision graph before reset is permitted. Alembic raises the same CommandError for a
        # broken graph (for example a cycle) and an unknown revision. It skips a missing versions directory, so an
        # empty graph is also a packaging error.
        try:
            script = ScriptDirectory.from_config(self._get_alembic_config())
            known_revisions = {script_revision.revision for script_revision in script.walk_revisions()}
        except CommandError as error:
            raise RuntimeError(f"Failed to load the migration scripts: {error}") from error
        if not known_revisions:
            raise RuntimeError(f"Failed to load the migration scripts: no revisions in {self._versions_path}")
        if "alembic_version" not in table_names:
            return True
        revision = self.get_current_revision()
        return revision is not None and revision not in known_revisions

    def auto_upgrade(self) -> None:
        """Upgrade the database to the head revision of the shipped migration scripts.

        Raises:
            RuntimeError: The scripts have no revisions, or a migration or schema inspection fails.
        """
        try:
            if not list(ScriptDirectory.from_config(self._get_alembic_config()).walk_revisions()):
                raise RuntimeError(f"The migration scripts have no revisions: {self._versions_path}")

            command.upgrade(self._get_alembic_config(), "head")

            with self._engine.connect() as connection:
                context = MigrationContext.configure(connection)
                if compare_metadata(context, self._metadata):
                    carb.log_warn(
                        "[omni.flux.database.core] The models do not match the database schema at the head revision. "
                        "A migration revision may be missing."
                    )
        except Exception as error:
            raise RuntimeError(f"Failed to initialize/upgrade database: {str(error)}") from error

    def generate_revision(self, message: str) -> Path | None:
        """Upgrade the database to head, then write a revision with the model changes that remain.

        Use an empty database: Alembic compares the models with the schema of this database.

        Args:
            message: The revision message, also used in the file name.

        Returns:
            The path of the new revision file, or ``None`` when the models have no changes.
        """
        configuration = self._get_alembic_config()
        command.upgrade(configuration, "head")
        script = command.revision(
            configuration, message=message, autogenerate=True, process_revision_directives=_skip_empty_revision
        )
        return Path(script.path) if script else None

    def _get_alembic_config(self) -> Config:
        """Create the Alembic configuration for the shared environment and the domain revisions."""
        configuration = Config()
        # Alembic interpolates option values, so a literal percent sign must be escaped.
        configuration.set_main_option("script_location", _SCRIPT_LOCATION.as_posix().replace("%", "%%"))
        configuration.set_main_option("version_locations", self._versions_path.replace("%", "%%"))
        configuration.set_main_option("sqlalchemy.url", self._database_url.replace("%", "%%"))
        # Without path_separator, Alembic splits version_locations on spaces and commas.
        configuration.set_main_option("path_separator", "os")
        configuration.set_main_option("file_template", _FILE_TEMPLATE)
        configuration.attributes["target_metadata"] = self._metadata
        return configuration


def _skip_empty_revision(_context, _revision, directives) -> None:
    """Write no revision file when autogenerate finds no change (Alembic cookbook)."""
    if directives[0].upgrade_ops.is_empty():
        directives[:] = []


def generate_revision(migration: MigrationSpec, message: str) -> Path | None:
    """Write a revision with the model changes since the head revision to the domain versions directory.

    Development command: run it from the Script Editor of a development build. A development build links the
    extension ``data`` directory to the source tree, so the file goes to the repository. Review the file before
    you commit it: autogenerate cannot detect renames and data changes.

    Args:
        migration: The domain migration specification.
        message: The revision message, also used in the file name.

    Returns:
        The path of the new revision file, or ``None`` when the models have no changes.
    """
    with tempfile.TemporaryDirectory() as directory:
        database_url = f"sqlite:///{(Path(directory) / 'schema.sqlite').as_posix()}"
        with MigrationManager(database_url, migration.versions_path, migration.metadata) as manager:
            return manager.generate_revision(message)


def run_environment_migrations() -> None:
    """Run the active Alembic environment with the metadata that ``MigrationManager`` supplies.

    The shared ``data/alembic/env.py`` calls this function, so all SQLite databases use one migration policy.
    """
    config = context.config
    target_metadata = config.attributes.get("target_metadata")
    if context.is_offline_mode():
        context.configure(
            url=config.get_main_option("sqlalchemy.url"),
            target_metadata=target_metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            render_as_batch=True,  # SQLite requires batch mode for table changes.
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        # The legacy sqlite3 mode commits each DDL statement at once, so a failed revision would leave part of its
        # schema. With autocommit=False, each revision runs in one transaction (SQLAlchemy SQLite dialect docs).
        connect_args={"autocommit": False},
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,  # SQLite requires batch mode for table changes.
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()
