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

import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from lightspeed.trex.asset_pipeline.core import get_usage_snapshot, usage
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd, UsdUtils

__all__ = ("TestJobOutputUsageSnapshot",)


class TestJobOutputUsageSnapshot(AsyncTestCase):
    """Check cleanup permission and capture exclusions without a live stage."""

    async def test_get_usage_snapshot_with_no_layer_handle_verifies_only_if_file_is_missing(self):
        """Keep the referenced folder and withhold verified roots if its layer cannot be read."""
        for exists in (False, True):
            with self.subTest(exists=exists), TemporaryDirectory() as directory:
                # Arrange
                project = Path(directory)
                dependency = project / "layers" / "dependency.usda"
                dependency.parent.mkdir()
                if exists:
                    dependency.touch()
                dependency_id = Sdf.Layer.CreateIdentifier(dependency.as_posix(), {"target": "usd"})
                relative_path = "./layers/dependency.usda"
                root = self.__layer(project / "project.usda", relative_path)
                root.ComputeAbsolutePath.configure_mock(side_effect=None, return_value=dependency_id)
                with (
                    self.__open_stage(root),
                    patch.object(Sdf.Layer, "FindOrOpen", return_value=None) as open_layer,
                    patch.object(UsdUtils, "ExtractExternalReferences", return_value=([relative_path], [], [])),
                    patch.object(usage.carb, "log_warn") as log_warn,
                ):
                    # Act
                    snapshot = await get_usage_snapshot()

                # Assert
                open_layer.assert_called_once_with(dependency_id)
                root.ComputeAbsolutePath.assert_called_once_with(relative_path)
                self.assertIn(os.path.normcase(os.path.realpath(dependency.parent)), snapshot.used)
                expected_roots = set() if exists else {os.path.normcase(os.path.realpath(project))}
                self.assertEqual(snapshot.verified_roots, expected_roots)
                if exists:
                    log_warn.assert_called_once()
                    self.assertIn(dependency_id, log_warn.call_args.args[0])
                else:
                    log_warn.assert_not_called()

    async def test_get_usage_snapshot_normalizes_capture_paths_and_follows_project_dependencies(self):
        """Skip capture-only layers but read the project layer in the capture folder."""
        # Arrange
        with TemporaryDirectory() as directory:
            project = Path(directory)
            captures = project / "deps" / "captures"
            relative_path = "./deps/captures/project.usda"
            root = self.__layer(project / "project.usda", "./deps/captures/capture.usda", relative_path, "")
            capture = self.__layer(captures / "capture.usda")
            capture_only = self.__layer(captures / "meshes" / "mesh.usda")
            attached = self.__layer(captures / "project.usda")
            sibling = self.__layer(captures.with_name("captures_extra") / "sibling.usda")
            if os.name == "nt":
                capture.realPath = str(captures / "capture.usda")
            texture = project / "published" / "asset.dds"

            def extract_references(identifier):
                return ([], [texture.as_posix()] if identifier == attached.identifier else [], [])

            with (
                self.__open_stage(root, capture, capture_only, attached, sibling, capture=capture),
                patch.object(UsdUtils, "ExtractExternalReferences", side_effect=extract_references) as extract,
            ):
                # Act
                snapshot = await get_usage_snapshot()

            # Assert
            self.assertEqual(
                {call.args[0] for call in extract.call_args_list},
                {root.identifier, attached.identifier, sibling.identifier},
            )
            self.assertIn(os.path.normcase(os.path.realpath(texture.parent)), snapshot.used)
            self.assertIn(os.path.normcase(os.path.realpath(project)), snapshot.verified_roots)
            self.assertNotIn(call(""), root.ComputeAbsolutePath.call_args_list)

    @staticmethod
    def __layer(path, *dependencies):
        layer = Mock(spec=Sdf.Layer, identifier=path.as_posix(), realPath=path.as_posix())
        layer.GetCompositionAssetDependencies.return_value = set(dependencies)
        layer.ComputeAbsolutePath.side_effect = lambda dependency: (path.parent / dependency).as_posix()
        return layer

    @staticmethod
    @contextmanager
    def __open_stage(root, *layers, capture=None):
        stage = Mock(spec=Usd.Stage)
        stage.GetRootLayer.return_value = root
        stage.GetUsedLayers.return_value = (root, *layers)
        stage.GetMutedLayers.return_value = ()
        with (
            patch.object(UsdUtils.StageCache, "Get") as stage_cache,
            patch.object(usage, "get_context_from_stage", return_value=Mock()),
            patch.object(usage, "LayerManagerCore") as layer_manager,
        ):
            stage_cache.return_value.GetAllStages.return_value = [stage]
            layer_manager.return_value.get_layer_of_type.return_value = capture
            yield
