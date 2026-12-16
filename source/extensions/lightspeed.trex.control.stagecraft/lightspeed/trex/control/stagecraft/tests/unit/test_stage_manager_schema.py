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

import json
from pathlib import Path

import omni.kit.app
from omni.kit.test import AsyncTestCase
from omni.flux.stage_manager.core import StageManagerSchema
from omni.flux.stage_manager.factory import get_instance as get_stage_manager_factory
from omni.flux.stage_manager.factory.plugins import StageManagerFilterPlugin
from pydantic import Field, ValidationError


class TestStageManagerSchema(AsyncTestCase):
    def _load_default_schema(self):
        extension_manager = omni.kit.app.get_app().get_extension_manager()
        extension_id = extension_manager.get_enabled_extension_id("lightspeed.trex.app.resources")
        self.assertTrue(extension_id)

        schema_path = (
            Path(extension_manager.get_extension_path(extension_id))
            / "data"
            / "stage_manager_schema"
            / "default_schema.json"
        )
        self.assertTrue(schema_path.exists(), str(schema_path))
        return json.loads(schema_path.read_text(encoding="utf-8"))

    async def test_stage_manager_interactions_force_context_refresh_for_filter_property_changes(self):
        """Verify interactions retain required context-refresh rules."""
        # Arrange
        schema = self._load_default_schema()
        expected_interactions = [
            "RemixAllPrimsInteractionPlugin",
            "RemixAllMeshesInteractionPlugin",
            "RemixAllMaterialsInteractionPlugin",
            "RemixAllLightsInteractionPlugin",
            "RemixAllSkeletonsInteractionPlugin",
            "RemixAllCategoriesInteractionPlugin",
            "RemixAllTagsInteractionPlugin",
        ]
        required_rule_starts = ("collection:", "visibility")
        # Act
        resolved_schema = StageManagerSchema(**schema)
        missing_rules = []
        for interaction in schema["interactions"]:
            rules = interaction["filtering_rules"]["force_refresh_rules"]
            for rule_start in required_rule_starts:
                if not any(
                    rule["use_name"] is True and rule["start"] == rule_start and "end" not in rule for rule in rules
                ):
                    missing_rules.append(f"{interaction['name']}: {rule_start}")

        # Assert
        self.assertEqual(expected_interactions, [interaction.name for interaction in resolved_schema.interactions])
        self.assertEqual([], missing_rules)

    async def test_stage_manager_skeleton_interaction_should_not_allow_context_ancestors(self):
        """Verify the Skeleton interaction disallows context ancestors."""
        # Arrange
        schema = self._load_default_schema()
        raw_skeleton_interaction = next(
            interaction
            for interaction in schema["interactions"]
            if interaction["name"] == "RemixAllSkeletonsInteractionPlugin"
        )

        # Act
        resolved_schema = StageManagerSchema(**schema)
        resolved_skeleton_interaction = next(
            interaction
            for interaction in resolved_schema.interactions
            if interaction.name == "RemixAllSkeletonsInteractionPlugin"
        )

        # Assert
        self.assertIs(False, raw_skeleton_interaction["allow_context_ancestors"])
        self.assertFalse(resolved_skeleton_interaction.allow_context_ancestors)

    async def test_stage_manager_schema_rejects_view_filters_in_context_slots(self):
        """Reject misplaced view filters in explicit, default, and prebuilt context fields."""
        factory = get_stage_manager_factory()
        meshes = factory.get_plugin_from_name("RemixAllMeshesInteractionPlugin")

        class _MeshesWithViewFilterDefault(meshes):
            """Supply a misplaced view filter through the interaction's default configuration."""

            internal_context_filters: list[StageManagerFilterPlugin] = Field(
                default=[{"name": "SearchFilterPlugin", "enabled": False}], exclude=True
            )

        class _MeshesWithInheritedDefault(_MeshesWithViewFilterDefault):
            """Use the misplaced default inherited from the parent interaction."""

        factory.register_plugins([_MeshesWithInheritedDefault])
        self.addCleanup(factory.unregister_plugins, [_MeshesWithInheritedDefault])
        search = {"name": "SearchFilterPlugin", "enabled": False}
        prebuilt = meshes()
        prebuilt.context_filters = [factory.get_plugin_from_name("SearchFilterPlugin")(enabled=False)]
        cases = (
            ("context_filters", {"name": meshes.name, "context_filters": [search]}),
            ("internal_context_filters", {"name": meshes.name, "internal_context_filters": [search]}),
            ("internal_context_filters", {"name": _MeshesWithInheritedDefault.name}),
            ("internal_context_filters", _MeshesWithInheritedDefault()),
            ("context_filters", prebuilt),
        )
        for field_name, interaction in cases:
            name = interaction["name"] if isinstance(interaction, dict) else interaction.name
            with self.subTest(field_name=field_name, name=name, prebuilt=not isinstance(interaction, dict)):
                schema = self._load_default_schema()
                schema["interactions"] = [interaction]
                with self.assertRaises(ValidationError) as exc:
                    StageManagerSchema(**schema)
                (error,) = exc.exception.errors()
                if isinstance(interaction, dict) and field_name in interaction:
                    self.assertEqual(error["type"], "model_type")
                    self.assertEqual(error["loc"], (field_name, 0))
                else:
                    self.assertEqual(error["loc"], ("interactions", 0))
                    self.assertIn(f"SearchFilterPlugin cannot run in {field_name} on {name}.", error["msg"])
                    self.assertIn("Move it to filters.", error["msg"])
