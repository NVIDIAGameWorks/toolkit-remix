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

__all__ = ["TestJobsService"]

import asyncio
import dataclasses
import shutil
import stat
from collections import deque
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar
from unittest.mock import patch
from uuid import UUID, uuid4

from carb.settings import get_settings
from lightspeed.trex.asset_pipeline.core.jobs import MeshOptimizationJob, TextureOptimizationJob
from lightspeed.trex.asset_pipeline.core.jobs.models import (
    MeshOptimizationResult,
    PrepareOptimizationResult,
    ProcessedTexture,
    TextureOptimizationRequest,
    TextureOptimizationResult,
)
from lightspeed.trex.comfyui.core.apply_handler import ComfyUITextureApplyHandler
from lightspeed.trex.comfyui.core.models import ComfyUIApplyTarget
from lightspeed.trex.service.core.routes.stagecraft.jobs import JobsService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING, subscribe_job_auto_save
from lightspeed.trex.service.core.tests.e2e.stagecraft.helpers import JOB_REQUEST_TIMEOUT, refusal_reasons, wait_for_job
from lightspeed.trex.service.core.tests.e2e.stagecraft.test_import import IMPORT, JOBS, ImportProjectTestCase
from omni.flux.asset_importer.core.data_models import TextureTypes
from omni.flux.job_queue.core.apply_executor import ApplyExecutor
from omni.flux.job_queue.core.enums import ApplyDisposition, JobState
from omni.flux.job_queue.core.handlers import get_registry
from omni.flux.job_queue.core.interface import QueueInterface
from omni.flux.job_queue.core import persistence
from omni.flux.job_queue.core.job import ApplyBinding, Job, JobGraph, JobOutputs
from omni.flux.job_queue.core.models import QueueJobSnapshot
from omni.flux.job_queue.core.persistence import PersistenceCodec
from omni.flux.job_queue.core.settings import JobQueueSettings
from omni.flux.utils.common.api import send_request
from omni.services.core import main
from omni.usd import get_context

_FIXTURE_JOBS = f"/test-jobs-queue{JobsService.prefix}"
_SCHEDULER = f"{JOBS}/scheduler"
_MATERIAL = "/RootNode/Looks/mat_BC868CE5A075ABB1"
_DIFFUSE = f"{_MATERIAL}/Shader.inputs:diffuse_texture"
_request = partial(send_request, timeout=30)
_WAITING_REASON = "Connect to the test server to run this job."


@dataclasses.dataclass
class _WaitingForServerJob(Job):
    """Wait for a server that the test never connects."""

    reason: ClassVar[str | Exception] = _WAITING_REASON

    async def execute(self, _directory, _inputs, _progress) -> JobOutputs:
        """Return no outputs. The scheduler never starts this job."""
        return JobOutputs({})

    def get_schedule_block_reason(self) -> str | None:
        """Report the server that the job waits for, or raise the configured hook failure."""
        if isinstance(self.reason, Exception):
            raise self.reason
        return self.reason


_WAITING_CODEC = PersistenceCodec(
    "test.WaitingForServerJob",
    _WaitingForServerJob,
    lambda value: (value.job_id, value.name, value.skip_reason, value.apply_binding),
    lambda value: _WaitingForServerJob(*value),
)


@asynccontextmanager
async def _mount_job_queue() -> AsyncIterator[QueueInterface]:
    """Mount the job routes with a private queue and the registered Apply handlers.

    Yields:
        The queue without an active scheduler.
    """
    async with AsyncExitStack() as cleanup:
        directory = cleanup.enter_context(TemporaryDirectory())
        queue = QueueInterface(str(Path(directory) / "queue.sqlite"))
        cleanup.callback(queue.shutdown)
        executor = ApplyExecutor(queue, get_registry())
        cleanup.push_async_callback(executor.shutdown)
        with (
            patch("lightspeed.trex.service.core.routes.stagecraft.jobs.jobs.get_job_queue", return_value=queue),
            patch("lightspeed.trex.service.core.routes.stagecraft.jobs.jobs.get_apply_executor", return_value=executor),
            patch("lightspeed.trex.service.core.saving.get_apply_executor", return_value=executor),
        ):
            service = JobsService()
            _save_subscription = subscribe_job_auto_save()
        main.register_router(router=service.router, prefix=_FIXTURE_JOBS)
        cleanup.callback(main.deregister_router, router=service.router, prefix=_FIXTURE_JOBS)
        yield queue


class TestJobsService(ImportProjectTestCase):
    """Exercise job actions and persisted job details through REST."""

    async def test_apply_save_failure_keeps_the_stage_edit(self):
        """Return 500 after a save failure without changing the committed disposition."""
        self.project.enter_context(patch("omni.kit.undo.undo._undo_stack", deque()))
        self.project.enter_context(patch("omni.kit.undo.undo._redo_stack", deque()))
        await self._open_import_project()
        stage = get_context("").get_stage()
        target_file = self.project_directory / "replacements.usda"
        layer = next(layer for layer in stage.GetLayerStack() if Path(layer.realPath) == target_file)
        stage.SetEditTarget(layer)
        original = stage.GetAttributeAtPath(_DIFFUSE).Get().path
        original_disk = target_file.read_bytes()
        source = self.project_directory / "assets/ingested/16px_Diffuse.dds"
        output = source.with_name("save_failure.a.rtex.dds")
        shutil.copyfile(source, output)
        result = TextureOptimizationResult(
            items=(ProcessedTexture("diffuse", source, str(output), TextureTypes.DIFFUSE),)
        )
        target = ComfyUIApplyTarget(
            "", stage.GetRootLayer().identifier, layer.identifier, _MATERIAL, (("diffuse", _DIFFUSE),)
        )
        job = TextureOptimizationJob(
            apply_binding=ApplyBinding(TextureOptimizationJob.PROCESSED_TEXTURES, ComfyUITextureApplyHandler, target)
        )
        graph = JobGraph(jobs=[job])
        graph.bind(job, job.SOURCE_TEXTURES, TextureOptimizationRequest((), source.parent, None))

        async with _mount_job_queue() as queue:
            queue.submit(graph)
            self.assertEqual(queue.claim_runnable_jobs(), [job.job_id])
            self.assertTrue(queue.start_job(job.job_id))
            self.assertTrue(queue.complete_job(job.job_id, JobOutputs({job.PROCESSED_TEXTURES: result})))
            get_settings().set_bool(AUTO_SAVE_SETTING, True)
            endpoint = f"{_FIXTURE_JOBS}/{job.job_id}"
            target_file.chmod(stat.S_IREAD)
            try:
                failed = await _request("POST", f"{endpoint}/apply", json={"apply": True}, raw_response=True)
            finally:
                target_file.chmod(stat.S_IREAD | stat.S_IWRITE)

            self.assertEqual(failed.status_code, 500, failed.text)
            self.assertIn("saving", failed.text)
            job_details = await _request("GET", endpoint)
            self.assertEqual(job_details["apply_state"]["disposition"], ApplyDisposition.APPLIED)
            applied = stage.GetAttributeAtPath(_DIFFUSE).Get().path
            self.assertNotEqual(applied, original)
            self.assertIn(output.name, applied)
            self.assertTrue(layer.dirty)
            self.assertEqual(target_file.read_bytes(), original_disk)

    async def test_prerequisite_completion_wakes_job_wait_and_terminal_output_reports_validation(self):
        """Wake the mesh job before dispatch and report only its published files."""
        source = Path("source.usda")
        working_texture = ProcessedTexture("normal", Path("source.png"), "work/normal.dds", TextureTypes.NORMAL_OTH)
        handoff = TextureOptimizationResult(items=(working_texture,), validation_passed=False)
        texture = TextureOptimizationJob()
        mesh = MeshOptimizationJob()
        graph = JobGraph(jobs=[texture, mesh])
        graph.bind(texture, texture.SOURCE_TEXTURES, TextureOptimizationRequest((), Path("."), None))
        graph.bind(mesh, mesh.SOURCE_MODEL, PrepareOptimizationResult(source, (), source, Path("."), (), ()))
        graph.connect(texture.output(texture.PROCESSED_TEXTURES), mesh.input(mesh.TEXTURE_INPUT))

        async with _mount_job_queue() as queue:
            queue.submit(graph)
            self.assertEqual(queue.claim_runnable_jobs(), [texture.job_id])
            self.assertTrue(queue.start_job(texture.job_id))
            endpoint = f"{_FIXTURE_JOBS}/{mesh.job_id}"
            before = await _request("GET", endpoint, timeout=JOB_REQUEST_TIMEOUT)
            self.assertEqual(before["state"], JobState.WAITING_FOR_DEPENDENCIES)

            loop = asyncio.get_running_loop()
            sampled = asyncio.Event()
            get_snapshot = queue.get_job_snapshot
            reads = 0

            def observe_poll(job_id: UUID) -> QueueJobSnapshot:
                """Signal after the registered GET takes both samples."""
                nonlocal reads
                snapshot = get_snapshot(job_id)
                if job_id == mesh.job_id:
                    reads += 1
                    if reads == 2:
                        loop.call_soon_threadsafe(sampled.set)
                return snapshot

            with patch.object(queue, "get_job_snapshot", new=observe_poll):
                waiting = asyncio.create_task(_request("GET", f"{endpoint}?wait_seconds=30", timeout=31))
                try:
                    await asyncio.wait_for(sampled.wait(), JOB_REQUEST_TIMEOUT)
                    self.assertFalse(waiting.done())
                    self.assertTrue(
                        queue.complete_job(texture.job_id, JobOutputs({texture.PROCESSED_TEXTURES: handoff}))
                    )
                    ready = await asyncio.wait_for(waiting, JOB_REQUEST_TIMEOUT)
                    self.assertEqual(ready["state"], JobState.QUEUED)
                finally:
                    if not waiting.done():
                        waiting.cancel()
                    await asyncio.gather(waiting, return_exceptions=True)

            details = await _request("GET", f"{_FIXTURE_JOBS}/{texture.job_id}")
            self.assertIsNone(details["output_files"])
            self.assertEqual(queue.claim_runnable_jobs(), [mesh.job_id])
            self.assertTrue(queue.start_job(mesh.job_id))
            published_texture = ProcessedTexture(
                "normal",
                working_texture.source_path,
                "published/normal.<UDIM>.dds",
                TextureTypes.NORMAL_OTH,
                ("published/normal.1001.dds",),
            )
            publication = MeshOptimizationResult(
                "published/model.usda",
                TextureOptimizationResult(items=(published_texture,), validation_passed=False),
                lineage=(
                    (str(source), "published/model.usda", "model-hash"),
                    ("source_layer.usda", "published/layer.usda", "layer-hash"),
                    ("source.1001.png", published_texture.udim_tiles[0], "tile-hash"),
                ),
            )
            self.assertTrue(queue.complete_job(mesh.job_id, JobOutputs({mesh.OPTIMIZED_MESH: publication})))
            model, layer, normal = (await _request("GET", endpoint))["output_files"]
            self.assertEqual(model["path"], publication.asset_url)
            self.assertIs(model["validation_passed"], False)
            self.assertEqual(layer["path"], "published/layer.usda")
            self.assertEqual(normal["path"], published_texture.asset_url)
            self.assertEqual(normal["udim_tiles"], list(published_texture.udim_tiles))
            self.assertEqual(normal["texture_type"], "NORMAL_OTH")
            self.assertIs(normal["validation_passed"], False)

    async def test_reorder_rejects_duplicate_without_changing_the_queue(self):
        """Accept an empty permutation only when the queue is empty."""
        async with _mount_job_queue() as queue:
            endpoint = f"{_FIXTURE_JOBS}/reorder"
            empty = await _request("POST", endpoint, json={"graph_ids": []})
            self.assertEqual(empty["graphs"], [])
            for _ in range(2):
                job = TextureOptimizationJob()
                graph = JobGraph(jobs=[job])
                graph.bind(job, job.SOURCE_TEXTURES, TextureOptimizationRequest((), Path("."), None))
                queue.submit(graph)
            before = await _request("GET", _FIXTURE_JOBS)
            ordered = [graph["graph_id"] for graph in before["graphs"]]
            for graph_ids, status in ((ordered[::-1] + ordered[:1], 422), ([], 409), ([str(uuid4())], 404)):
                with self.subTest(status=status):
                    response = await _request("POST", endpoint, json={"graph_ids": graph_ids}, raw_response=True)
                    self.assertEqual(response.status_code, status, response.text)
                    self.assertEqual(await _request("GET", _FIXTURE_JOBS), before)

    async def test_get_job_reports_why_a_queued_job_waits_and_survives_a_failing_hook(self):
        """A queued job reports its wait reason, and a failing readiness hook leaves the saved state readable."""
        registry = persistence.get_registry()
        registry.register_codecs([_WAITING_CODEC])
        self.addCleanup(registry.unregister_codecs, [_WAITING_CODEC])
        self.addCleanup(setattr, _WaitingForServerJob, "reason", _WAITING_REASON)
        for reason, expected in ((_WAITING_REASON, _WAITING_REASON), (RuntimeError("hook failed"), None)):
            with self.subTest(expected=expected):
                _WaitingForServerJob.reason = reason
                async with _mount_job_queue() as queue:
                    (handle,) = queue.submit(_WaitingForServerJob(name="Wait for server"))
                    job = await _request("GET", f"{_FIXTURE_JOBS}/{handle.job_id}")
                self.assertEqual(job["state"], JobState.QUEUED.value)
                self.assertEqual(job["state_reason"], expected)

    async def test_job_wait_returns_when_the_wait_reason_changes(self):
        """A long poll returns the new reason when only the queued job's wait reason changes."""
        registry = persistence.get_registry()
        registry.register_codecs([_WAITING_CODEC])
        self.addCleanup(registry.unregister_codecs, [_WAITING_CODEC])
        self.addCleanup(setattr, _WaitingForServerJob, "reason", _WAITING_REASON)
        changed_reason = "Connect to the other test server to run this job."
        async with _mount_job_queue() as queue:
            (handle,) = queue.submit(_WaitingForServerJob(name="Wait for server"))
            loop = asyncio.get_running_loop()
            sampled = asyncio.Event()
            get_snapshot = queue.get_job_snapshot
            reads = 0

            def observe_poll(job_id: UUID) -> QueueJobSnapshot:
                """Signal after the registered GET takes both samples."""
                nonlocal reads
                snapshot = get_snapshot(job_id)
                reads += 1
                if reads == 2:
                    loop.call_soon_threadsafe(sampled.set)
                return snapshot

            with patch.object(queue, "get_job_snapshot", new=observe_poll):
                endpoint = f"{_FIXTURE_JOBS}/{handle.job_id}?wait_seconds=30"
                waiting = asyncio.create_task(_request("GET", endpoint, timeout=31))
                try:
                    await asyncio.wait_for(sampled.wait(), JOB_REQUEST_TIMEOUT)
                    self.assertFalse(waiting.done())
                    _WaitingForServerJob.reason = changed_reason
                    queue.notify_schedule_conditions_changed()
                    job = await asyncio.wait_for(waiting, JOB_REQUEST_TIMEOUT)
                finally:
                    if not waiting.done():
                        waiting.cancel()
                    await asyncio.gather(waiting, return_exceptions=True)
        self.assertEqual(job["state_reason"], changed_reason)

    async def test_get_job_scheduler_after_setting_change_reports_current_value(self):
        """Report both states when the setting changes outside the API."""
        # The panel changes the same setting, so each GET must report its current value.
        for running in (False, True):
            with self.subTest(running=running):
                self.queue_settings.set_scheduler_enabled(running)
                response = await send_request("GET", _SCHEDULER)
                self.assertIs(response["running"], running)

    async def test_set_job_scheduler_with_both_values_persists_setting(self):
        """Stop and restart the scheduler through the API."""
        self.queue_settings.set_scheduler_enabled(True)

        # Stop dispatch first, then start it again. Each write must change the shared setting.
        for running in (False, True):
            updated = await send_request("PUT", _SCHEDULER, json={"running": running})
            self.assertIs(updated["running"], running)
            current = await send_request("GET", _SCHEDULER)
            self.assertIs(current["running"], running)
            self.assertIs(JobQueueSettings().scheduler_enabled, running)

    async def test_set_job_scheduler_with_invalid_body_returns_422_without_change(self):
        """Reject a string boolean, and a field that looks like a graph scope, without stopping the queue."""
        self.queue_settings.set_scheduler_enabled(True)

        # A string spells a valid boolean, and graph_id suggests that only one graph stops. Both must not stop the queue.
        for body, field in (
            ({"running": "false"}, "body.running"),
            ({"running": False, "graph_id": "00000000-0000-0000-0000-000000000000"}, "body.graph_id"),
        ):
            with self.subTest(field=field):
                response = await send_request("PUT", _SCHEDULER, json=body, raw_response=True)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn(field, refusal_reasons(response))
                self.assertIs(JobQueueSettings().scheduler_enabled, True)

    async def test_model_import_waits_until_scheduler_resumes(self):
        """Keep all jobs in a new model graph idle until the scheduler starts."""
        await self._open_import_project()

        # Stop dispatch before submission. Start it first so the stop request must change the setting.
        await send_request("PUT", _SCHEDULER, json={"running": True}, timeout=5)
        stopped = await send_request("PUT", _SCHEDULER, json={"running": False}, timeout=5)
        self.assertIs(stopped["running"], False)
        [graph] = await send_request("POST", IMPORT, json={"items": [self.model_item]}, timeout=5)

        # Give the scheduler a chance to dispatch. The terminal job must still wait for its dependencies.
        first_job_id = graph["job_ids"][0]
        output = await send_request("GET", f"{JOBS}/{graph['output_job_id']}?wait_seconds=1", timeout=5)
        self.assertEqual(output["state"], JobState.WAITING_FOR_DEPENDENCIES, output)
        listed = await send_request("GET", JOBS, timeout=5)
        [queued] = [entry for entry in listed["graphs"] if entry["graph_id"] == graph["graph_id"]]
        self.assertEqual(
            {job["job_id"]: job["state"] for job in queued["jobs"]},
            {
                job_id: JobState.QUEUED if job_id == first_job_id else JobState.WAITING_FOR_DEPENDENCIES
                for job_id in graph["job_ids"]
            },
        )

        # Resume dispatch and wait for the first job to leave QUEUED.
        started = await send_request("PUT", _SCHEDULER, json={"running": True}, timeout=5)
        self.assertIs(started["running"], True)
        await wait_for_job(JOBS, first_job_id, lambda job: job["state"] != JobState.QUEUED, timeout=5)
