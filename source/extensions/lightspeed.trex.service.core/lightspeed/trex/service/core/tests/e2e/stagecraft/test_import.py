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

__all__ = ["TestImportService"]

import asyncio
import shutil
from contextlib import AsyncExitStack
from pathlib import Path

import omni.kit.commands
import omni.kit.undo
from carb.settings import get_settings
from lightspeed.trex.asset_pipeline.core.constants import VALIDATION_PASSED_KEY
from lightspeed.trex.service.core.routes.stagecraft import StageCraftService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from lightspeed.trex.service.core.tests.e2e.stagecraft.helpers import (
    JOB_REQUEST_TIMEOUT,
    refusal_reasons,
    wait_for_job,
)
from omni.flux.job_queue.core import get_job_queue
from omni.flux.job_queue.core.enums import (
    EXECUTING_JOB_STATES,
    TERMINAL_JOB_STATES,
    ApplyDisposition,
    ApplyOperation,
    JobState,
)
from omni.flux.job_queue.core.handlers import get_apply_executor
from omni.flux.job_queue.core.models import UsageSnapshot
from omni.flux.job_queue.core.settings import JobQueueSettings
from omni.flux.nvtt.core import convert_to_openexr
from omni.flux.utils.common.api import send_request
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.common.path_utils import read_metadata
from omni.flux.utils.common.symlink import create_folder_symlinks
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.services.core import main
from omni.usd import get_context
from pxr import Usd

_STAGECRAFT = "/test-import-queue/stagecraft"
IMPORT = f"{_STAGECRAFT}/assets/import"
ASSETS = f"{_STAGECRAFT}/assets"
JOBS = f"{_STAGECRAFT}/jobs"
_INGESTCRAFT_QUEUE = "/ingestcraft/mass-validator"


class ImportProjectTestCase(AsyncTestCase):
    """Provide the project fixture, REST job waits, and queue cleanup for import workflows."""

    async def setUp(self):
        """Save the queue settings and mount StageCraft."""
        self.queue = get_job_queue()
        self.graph_ids_before = {graph.graph_id for graph in self.queue.get_graph_snapshots()}
        self.queue_settings = JobQueueSettings()
        self.scheduler_before = self.queue_settings.scheduler_enabled
        self.auto_apply_before = self.queue_settings.auto_apply
        self.auto_save_before = get_settings().get_as_bool(AUTO_SAVE_SETTING)
        self.project = AsyncExitStack()
        self.service = StageCraftService(context_name="")
        main.register_router(router=self.service.router, prefix=_STAGECRAFT)

    async def _open_import_project(self) -> None:
        """Open a copy of the project with the model and texture fixtures."""
        self.queue_settings.set_auto_apply(False)
        get_settings().set_bool(AUTO_SAVE_SETTING, False)
        async with asyncio.timeout(30):
            project_url = await self.project.enter_async_context(
                open_test_project("usd/project_example/combined.usda", context_name="")
            )
        self.project_directory = Path(OmniUrl(project_url.parent_url).path)
        self.model_item = {"asset_type": "model", "path": str(self.project_directory / "assets/models/cube.usda")}
        self.texture_item = {
            "asset_type": "texture",
            "path": str(self.project_directory / "assets/textures/16px.png"),
            "texture_type": "DIFFUSE",
        }

    async def tearDown(self):
        """Remove test graphs and restore the project and settings."""
        self.queue_settings.set_scheduler_enabled(False)
        self.queue_settings.set_auto_apply(False)
        try:
            graphs = [
                graph for graph in self.queue.get_graph_snapshots() if graph.graph_id not in self.graph_ids_before
            ]
            for graph in graphs:
                for job in graph.jobs:
                    details = await send_request("GET", f"{JOBS}/{job.job_id}", timeout=JOB_REQUEST_TIMEOUT)
                    if details["state"] == JobState.IN_PROGRESS and not details["stop_requested"]:
                        await send_request("POST", f"{JOBS}/{job.job_id}/stop", timeout=JOB_REQUEST_TIMEOUT)
                    await wait_for_job(
                        JOBS,
                        job.job_id,
                        lambda value: (
                            value["state"] not in EXECUTING_JOB_STATES
                            and value["apply_state"]["operation"]
                            not in (ApplyOperation.APPLYING, ApplyOperation.REAPPLYING, ApplyOperation.REVERTING)
                        ),
                    )
            if graphs:
                async with asyncio.timeout(30):
                    await asyncio.to_thread(
                        self.queue.delete_graphs, [graph.graph_id for graph in graphs], UsageSnapshot()
                    )
        finally:
            main.deregister_router(router=self.service.router, prefix=_STAGECRAFT)
            try:
                async with asyncio.timeout(30):
                    await self.project.aclose()
            finally:
                self.queue_settings.set_auto_apply(self.auto_apply_before)
                self.queue_settings.set_scheduler_enabled(self.scheduler_before)
                get_settings().set_bool(AUTO_SAVE_SETTING, self.auto_save_before)


class TestImportService(ImportProjectTestCase):
    """Exercise asset import through the REST routes."""

    async def setUp(self):
        """Open the fixture and enable automatic Apply to check published files."""
        await super().setUp()
        self.queue_settings.set_scheduler_enabled(False)
        await self._open_import_project()
        omni.kit.undo.clear_stack()
        self.queue_settings.set_auto_apply(True)
        self.queue_settings.set_scheduler_enabled(True)

    async def tearDown(self):
        """Clear the undo stack before project cleanup."""
        omni.kit.undo.clear_stack()
        await super().tearDown()

    async def test_import_mixed_assets_publishes_validated_files(self):
        """Publish a validated model and texture without a project save or an undo step."""
        # Keep an unrelated project edit dirty with service auto-save enabled.
        get_settings().set_bool(AUTO_SAVE_SETTING, True)
        edit_layer = get_context("").get_stage().GetEditTarget().GetLayer()
        edit_layer_file = Path(edit_layer.realPath)
        original_contents = edit_layer_file.read_bytes()
        omni.kit.commands.execute("CreatePrim", context_name="", prim_type="Xform", prim_path="/UnsavedImportEdit")
        self.assertTrue(edit_layer.dirty)
        undo_depth = len(omni.kit.undo.get_undo_stack())

        # Submit both types in one request. Each file must get a separate graph.
        model, texture = await send_request("POST", IMPORT, json={"items": [self.model_item, self.texture_item]})
        self.assertNotEqual(model["graph_id"], texture["graph_id"])
        self.assertEqual(model["input_path"], self.model_item["path"])
        self.assertEqual(texture["input_path"], self.texture_item["path"])

        # Wait for Apply because a completed job can publish files before it writes the sidecars.
        ingested_directory = (self.project_directory / "assets/ingested").resolve()
        model_file, texture_file = [await self.__applied_file(item["output_job_id"]) for item in (model, texture)]
        for output in (model_file, texture_file):
            path = Path(output["path"])
            self.assertTrue(path.is_file(), path)
            self.assertTrue(path.resolve().is_relative_to(ingested_directory), path)
            self.assertIs(output["validation_passed"], True)
            self.assertIs(read_metadata(str(path), VALIDATION_PASSED_KEY), True)
        with Path(texture_file["path"]).open("rb") as texture_stream:
            self.assertEqual(texture_stream.read(4), b"DDS ")
        self.assertEqual(texture_file["texture_type"], "DIFFUSE")
        self.assertIsNone(model_file["texture_type"])
        self.assertEqual(model_file["udim_tiles"], [])
        self.assertEqual(texture_file["udim_tiles"], [])

        # The queue listing shows the graph names but not the files that the detail route reads.
        output_job_ids = {model["output_job_id"], texture["output_job_id"]}
        listed = await send_request("GET", JOBS)
        graph_names = {graph["graph_id"]: graph["name"] for graph in listed["graphs"]}
        self.assertEqual(graph_names[model["graph_id"]], "Import cube.usda")
        self.assertEqual(graph_names[texture["graph_id"]], "Import 16px.png")
        listed_outputs = {
            job["job_id"]: job["output_files"]
            for graph in listed["graphs"]
            for job in graph["jobs"]
            if job["job_id"] in output_job_ids
        }
        self.assertEqual(listed_outputs, dict.fromkeys(output_job_ids))

        # Apply can report its disposition before its completion callbacks finish.
        async with asyncio.timeout(JOB_REQUEST_TIMEOUT):
            await get_apply_executor().wait_idle()
        self.assertTrue(edit_layer.dirty)
        self.assertEqual(edit_layer_file.read_bytes(), original_contents)
        self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_depth)

    async def test_import_skybox_texture_publishes_skybox_output(self):
        """Publish the texture with the Skybox type and file suffix."""
        # Use the same source as the diffuse texture to check that the requested type controls the output.
        [job] = await send_request("POST", IMPORT, json={"items": [{**self.texture_item, "texture_type": "SKYBOX"}]})

        # Wait for Apply so the job detail has the published file and validation result.
        output = await self.__applied_file(job["output_job_id"])
        self.assertEqual(output["texture_type"], "SKYBOX")
        self.assertTrue(output["path"].endswith(".s.rtex.dds"), output)
        self.assertIs(output["validation_passed"], True)

    async def test_import_openexr_with_model_suffix_publishes_texture(self):
        """Use an OpenEXR header to accept a texture with a model suffix."""
        # Write a real OpenEXR image with a .usda name.
        source = self.project_directory / "renamed_texture.usda"
        convert_to_openexr(Path(self.texture_item["path"]), source, lambda _pixels: None)

        # Import it as a texture and wait for the validated DDS file.
        [job] = await send_request("POST", IMPORT, json={"items": [{**self.texture_item, "path": str(source)}]})
        output = await self.__applied_file(job["output_job_id"])
        path = Path(output["path"])
        self.assertEqual(path.suffix, ".dds")
        self.assertTrue(path.is_file(), path)
        self.assertIs(output["validation_passed"], True)

    async def test_import_model_can_skip_root_wrapping(self):
        """Keep the original root prim when the request skips root wrapping."""
        [wrapped] = await send_request("POST", IMPORT, json={"items": [self.model_item]})
        wrapped_file = await self.__applied_file(wrapped["output_job_id"])
        item = {**self.model_item, "skip_operations": ["root_wrapping"]}
        [unwrapped] = await send_request("POST", IMPORT, json={"items": [item]})
        unwrapped_file = await self.__applied_file(unwrapped["output_job_id"])
        wrapped_stage = Usd.Stage.Open(wrapped_file["path"])
        unwrapped_stage = Usd.Stage.Open(unwrapped_file["path"])
        self.assertEqual(str(wrapped_stage.GetDefaultPrim().GetPath()), "/ReferenceTarget")
        self.assertTrue(wrapped_stage.GetPrimAtPath("/ReferenceTarget/XForms/Root"))
        self.assertEqual(str(unwrapped_stage.GetDefaultPrim().GetPath()), "/Root")
        self.assertFalse(unwrapped_stage.GetPrimAtPath("/ReferenceTarget"))
        self.assertFalse(unwrapped_stage.GetPrimAtPath("/XForms"))

    async def test_imported_captured_model_replaces_it_in_place_and_can_be_resized(self):
        """Replace a captured model with an imported copy of its own file, which keeps it in place and lets it resize."""
        # Arrange: the fixture's captured model, one of its instances, and the mod layer as the edit target.
        stage = get_context("").get_stage()
        target_file = self.project_directory / "replacements.usda"
        stage.SetEditTarget(next(layer for layer in stage.GetLayerStack() if Path(layer.realPath) == target_file))
        mesh_hash = "0AB745B8BEE1F16B"
        model = f"/RootNode/meshes/mesh_{mesh_hash}"
        instance = f"/RootNode/instances/inst_{mesh_hash}_0"
        [[owner, [captured_file, capture_layer]]] = (
            await send_request("GET", f"{ASSETS}/{model}/file-paths?absolute_paths=true")
        )["reference_paths"]
        capture_layers = (await send_request("GET", f"{_STAGECRAFT}/layers/?layer_types=capture"))["layers"]
        captured_bounds = (await send_request("GET", f"{ASSETS}/{instance}/xform"))["world_bounds"]

        # Act: import the captured file at its own scale, replace the model with the copy, then double the part the
        # instance now lists, as returned.
        item = {"asset_type": "model", "path": captured_file, "skip_operations": ["scale_normalization"]}
        [job] = await send_request("POST", IMPORT, json={"items": [item]})
        output = await self.__applied_file(job["output_job_id"])
        await send_request("PUT", f"{ASSETS}/{model}/file-paths", json={"asset_file_path": output["path"]})
        held_after = (await send_request("GET", f"{ASSETS}/{model}/file-paths"))["reference_paths"]
        parts = (await send_request("GET", f"{ASSETS}/{instance}/file-paths?include_children=true"))["reference_paths"]
        [target] = [holder for holder, _ in parts if holder != instance]
        replaced_bounds = (await send_request("GET", f"{ASSETS}/{instance}/xform"))["world_bounds"]
        await send_request("PUT", f"{ASSETS}/{target}/xform", json={"scale": [2, 2, 2]})
        resized_bounds = (await send_request("GET", f"{ASSETS}/{instance}/xform"))["world_bounds"]

        # Assert: the skill sees a capture (the model holds a reference to a file on disk, from a capture layer), the
        # copy passed validation and sits where the captured model was, and the resize doubles it about the model's
        # origin, which this instance keeps at the world origin.
        self.assertEqual(model, owner)
        self.assertTrue(Path(captured_file).is_file(), captured_file)
        self.assertIn(capture_layer, [layer["layer_id"] for layer in capture_layers])
        self.assertIs(output["validation_passed"], True)
        for key in ("minimum", "maximum"):
            for captured, replaced, resized in zip(
                captured_bounds[key], replaced_bounds[key], resized_bounds[key], strict=True
            ):
                self.assertAlmostEqual(replaced, captured, places=3, msg=key)
                self.assertAlmostEqual(resized, 2 * captured, places=3, msg=key)
        # The model holds no reference after the replace: the part the instance lists, which the resize used, holds it.
        self.assertEqual([], held_after)

    async def test_import_udim_texture_publishes_tiles(self):
        """Publish both tiles of a diffuse texture and list them in the job detail."""
        tile_directory = self.project_directory / "udim_test"
        tile_directory.mkdir()
        for number in (1001, 1002):
            shutil.copyfile(self.texture_item["path"], tile_directory / f"tile.{number}.png")

        item = {**self.texture_item, "path": str(tile_directory / "tile.<UDIM>.png")}
        [job] = await send_request("POST", IMPORT, json={"items": [item]})
        output = await self.__applied_file(job["output_job_id"])
        self.assertIs(output["validation_passed"], True)
        first_tile, second_tile = output["udim_tiles"]
        self.assertNotEqual(first_tile, second_tile)
        for tile in (first_tile, second_tile):
            self.assertTrue(Path(tile).is_file(), tile)

    async def test_duplicate_imports_publish_to_distinct_short_folders_in_custom_directory(self):
        """Give each import of the same source its own short folder under a custom destination."""
        # Use a longer source name so a folder that includes the source stem exceeds the bound.
        source = self.project_directory / f"{'texture' * 8}.png"
        shutil.copyfile(self.texture_item["path"], source)
        item = {**self.texture_item, "path": str(source)}
        destination = self.project_directory / "assets/custom"

        # Import the same file twice. Both publications must exist below the requested directory.
        jobs = await send_request("POST", IMPORT, json={"items": [item, item], "output_directory": str(destination)})
        folders = []
        for job in jobs:
            output = await self.__applied_file(job["output_job_id"])
            path = Path(output["path"])
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.parent.resolve().parent, destination.resolve())
            self.assertLessEqual(len(path.parent.name), 32)
            folders.append(path.parent)
        first, second = folders
        self.assertNotEqual(first, second)

    async def test_import_texture_without_type_queues_nothing(self):
        """Refuse a texture without an explicit type."""
        # A valid image path must not let the request omit texture_type.
        response = await send_request(
            "POST",
            IMPORT,
            json={"items": [{"asset_type": "texture", "path": self.texture_item["path"]}]},
            raw_response=True,
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("texture_type", refusal_reasons(response))
        self.assertEqual({graph.graph_id for graph in self.queue.get_graph_snapshots()}, self.graph_ids_before)

    async def test_refused_import_queues_nothing(self):
        """Reject an invalid request without adding any of the files to the queue."""
        model_with_relative_path = {**self.model_item, "path": "cube.usda"}
        texture_with_model_path = {**self.texture_item, "path": self.model_item["path"]}
        missing_model_path = str(self.project_directory / "assets/models/missing.usda")
        missing_udim_path = str(Path(self.texture_item["path"]).with_name("missing.<UDIM>.png"))
        coordinate_texture = Path(self.texture_item["path"]).with_name("coordinate")
        for coordinates in ("u0_v0", "u1_v1"):
            shutil.copyfile(self.texture_item["path"], coordinate_texture.with_suffix(f".{coordinates}.png"))
        cases = (
            ({"items": [model_with_relative_path]}, ("not an absolute path",)),
            ({"items": [{**self.model_item, "path": missing_model_path}]}, ("not a readable file",)),
            ({"items": [{**self.model_item, "path": self.texture_item["path"]}]}, ("not a model format",)),
            ({"items": [texture_with_model_path]}, ("not a texture format",)),
            (
                {"items": [self.model_item, texture_with_model_path, model_with_relative_path]},
                ("Nothing was queued:", "not a texture format", "not an absolute path"),
            ),
            ({"items": [{**self.model_item, "texture_type": "DIFFUSE"}]}, ("texture_type", "Extra inputs")),
            ({"items": [{"path": self.model_item["path"]}]}, ("asset_type",)),
            ({"items": [{**self.model_item, "asset_type": "material"}]}, ("asset_type",)),
            ({"items": [self.model_item], "destination": {}}, ("destination",)),
            ({"items": [{**self.texture_item, "key": "color"}]}, ("key",)),
            ({"items": []}, ("body.items",)),
            (
                {"items": [self.model_item], "output_directory": str(self.project_directory.parent / "outside_import")},
                ("Nothing was queued: output_directory", "not inside the project directory"),
            ),
            (
                {"items": [self.model_item], "output_directory": str(self.project_directory / "deps/custom")},
                ("Nothing was queued: output_directory", "inside the project deps directory"),
            ),
            (
                {"items": [self.model_item, texture_with_model_path], "output_directory": "assets/custom"},
                ("Nothing was queued: output_directory: not an absolute path", "not a texture format"),
            ),
            (
                {"items": [self.model_item], "output_directory": str(self.project_directory / "../outside_import")},
                ("Nothing was queued: output_directory", "not inside the project directory"),
            ),
            (
                {"items": [self.model_item], "output_directory": self.texture_item["path"]},
                ("Nothing was queued: output_directory", "not a directory"),
            ),
            (
                {
                    "items": [self.model_item, self.texture_item],
                    "output_directory": str(Path(self.texture_item["path"]) / "child"),
                },
                ("Nothing was queued: output_directory", "not a directory"),
            ),
            (
                {"items": [self.texture_item, {**self.model_item, "skip_operations": ["unknown"]}]},
                ("skip_operations", "root_wrapping"),
            ),
            (
                {"items": [{**self.model_item, "replace_udim_textures_by_empty": "false"}]},
                ("replace_udim_textures_by_empty", "valid boolean"),
            ),
            (
                {"items": [self.model_item, {**self.texture_item, "path": missing_udim_path}]},
                ("Nothing was queued:", "no readable UDIM tiles"),
            ),
            (
                {"items": [{**self.texture_item, "path": str(coordinate_texture.with_suffix(".<UVTILE0>.png"))}]},
                ("use <UDIM> with numeric tiles",),
            ),
            (
                {"items": [{**self.texture_item, "path": str(coordinate_texture.with_suffix(".<UVTILE1>.png"))}]},
                ("use <UDIM> with numeric tiles",),
            ),
            (
                {"items": [{**self.texture_item, "skip_operations": ["root_wrapping"]}]},
                ("skip_operations", "Extra inputs"),
            ),
        )
        # Check the queue after each refusal so a valid item cannot be submitted as a partial batch.
        for body, problems in cases:
            with self.subTest(body=body):
                response = await send_request("POST", IMPORT, json=body, raw_response=True)
                self.assertEqual(response.status_code, 422, response.text)
                reason = refusal_reasons(response)
                if problems[0].startswith("Nothing was queued:"):
                    self.assertTrue(reason.startswith(problems[0]), reason)
                for problem in problems:
                    self.assertIn(problem, reason)
                self.assertEqual({graph.graph_id for graph in self.queue.get_graph_snapshots()}, self.graph_ids_before)

    async def test_import_already_ingested_model_outside_project_queues_nothing(self):
        """Refuse a model that the pipeline would return at its external source path."""
        # Copy an ingested model and its matching sidecar outside the open project.
        ingested_model = self.project_directory / "assets/ingested/cube.usda"
        external_model = self.project_directory.parent / "external.usda"
        shutil.copyfile(ingested_model, external_model)
        shutil.copyfile(ingested_model.with_suffix(".usda.meta"), external_model.with_suffix(".usda.meta"))

        # Request a local publication for both a valid texture and the external model.
        response = await send_request(
            "POST",
            IMPORT,
            json={
                "items": [self.texture_item, {**self.model_item, "path": str(external_model)}],
                "output_directory": str(self.project_directory / "assets/custom"),
            },
            raw_response=True,
        )

        # Refuse the entire batch instead of returning the source path as a publication.
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(
            refusal_reasons(response),
            f"Nothing was queued: {external_model}: this model is already ingested outside the project. "
            "Use it at its current path or copy it and its dependencies into the project first.",
        )
        self.assertEqual({graph.graph_id for graph in self.queue.get_graph_snapshots()}, self.graph_ids_before)

    async def test_import_with_linked_default_outside_publication_root_queues_nothing(self):
        """Reject a default output directory linked outside the project or into its dependencies."""
        # Replace the default directory in the temporary fixture with a link to each forbidden location.
        directory = self.project_directory / "assets/ingested"
        directory.rename(directory.with_name("original_ingested"))
        outside = self.project_directory.parent / "outside_import"
        outside.mkdir()
        for target, reason in (
            (outside, "not inside the project directory"),
            (self.project_directory / "deps", "inside the project deps directory"),
        ):
            with self.subTest(target=target):
                create_folder_symlinks([(directory, target)], create_junction=True)
                try:
                    # Omit output_directory so that import must check the linked default.
                    response = await send_request(
                        "POST", IMPORT, json={"items": [self.model_item, self.texture_item]}, raw_response=True
                    )
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertIn(reason, refusal_reasons(response))
                    self.assertEqual(
                        {graph.graph_id for graph in self.queue.get_graph_snapshots()}, self.graph_ids_before
                    )
                finally:
                    if directory.is_symlink():
                        directory.unlink()
                    else:
                        directory.rmdir()

    async def test_import_without_a_remix_workfile_queues_nothing(self):
        """Reject a mixed batch when only a standalone USD model is open."""
        # Open an ordinary saved USD stage instead of the Remix project.
        opened, error = await get_context("").open_stage_async(self.model_item["path"])
        self.assertTrue(opened, error)

        # Both files are valid, but import requires a Remix project.
        response = await send_request(
            "POST", IMPORT, json={"items": [self.model_item, self.texture_item]}, raw_response=True
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("open a local Remix project", refusal_reasons(response))
        self.assertEqual({graph.graph_id for graph in self.queue.get_graph_snapshots()}, self.graph_ids_before)

    async def test_import_is_version_2_of_the_ingestcraft_queue_routes(self):
        """Keep the deprecated schema update available to IngestCraft."""
        # Read the public API metadata and prepare a valid progress update.
        paths = main.get_app().openapi()["paths"]
        operations = {
            operation["operationId"]: operation
            for path_item in paths.values()
            for operation in path_item.values()
            if isinstance(operation, dict) and "operationId" in operation
        }
        schema_path = f"{_INGESTCRAFT_QUEUE}/schema"
        context = {"name": "CurrentStage", "data": {"context_name": ""}}
        body = {
            "name": "IngestCraft progress update",
            "context_plugin": context,
            "check_plugins": [
                {
                    "name": "PrintPrims",
                    "context_plugin": context,
                    "selector_plugins": [{"name": "AllPrims", "data": {}}],
                    "data": {},
                }
            ],
            "progress": 0.75,
        }

        # Submit to the fixed path that IngestCraft uses, not a path from OpenAPI.
        response = await send_request("PUT", schema_path, json=body, raw_response=True)

        # Check the progress update and the deprecation of the old routes.
        newer_path = "/stagecraft/assets/import"
        newer = paths[newer_path]["post"]
        self.assertEqual(newer["operationId"], "import_assets")
        self.assertNotIn("deprecated", newer)
        for legacy_type in ("model", "material"):
            with self.subTest(legacy_type=legacy_type):
                older = operations[f"ingest_{legacy_type}_asset_v1_0"]
                self.assertIs(older.get("deprecated"), True)
                self.assertIn(f"version 2.0 of this endpoint uses `POST {newer_path}`", older["description"])
        self.assertIs(paths[schema_path]["put"].get("deprecated"), True)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), "OK")

    async def test_import_versions_on_the_wrong_paths_return_supported_paths(self):
        """Return the replacement paths for a version that the requested path cannot serve."""
        import_path = "/stagecraft/assets/import"
        model_path = f"{_INGESTCRAFT_QUEUE}/queue/model"
        for path, version, expected_paths in (
            (model_path, "2.0", (import_path,)),
            (import_path, "1.0", (f"{_INGESTCRAFT_QUEUE}/queue/material", model_path)),
        ):
            with self.subTest(path=path, version=version):
                # Request a version at the other version's path. Version selection precedes body validation.
                response = await send_request(
                    "POST",
                    path,
                    headers={"Accept": f"application/lightspeed.remix.service+json; version={version}"},
                    raw_response=True,
                )
                self.assertEqual(response.status_code, 406, response.text)
                for expected_path in expected_paths:
                    self.assertIn(expected_path, refusal_reasons(response))

    async def __applied_file(self, job_id: str) -> dict:
        """Wait for automatic Apply or report the reason that the job cannot publish."""
        details = await wait_for_job(
            JOBS,
            job_id,
            lambda value: (
                value["apply_state"]["disposition"] == ApplyDisposition.APPLIED
                or value["apply_state"]["operation"] == ApplyOperation.APPLY_FAILED
                or (value["state"] in TERMINAL_JOB_STATES and not value["output_files"])
            ),
        )
        self.assertIn(details["state"], TERMINAL_JOB_STATES, details)
        apply_state = details["apply_state"]
        self.assertIsNone(apply_state["error_message"], apply_state["error_message"])
        self.assertEqual(
            apply_state["disposition"],
            ApplyDisposition.APPLIED,
            details["error_message"] or details["state_reason"] or details,
        )
        self.assertTrue(details["output_files"], details)
        return details["output_files"][0]
