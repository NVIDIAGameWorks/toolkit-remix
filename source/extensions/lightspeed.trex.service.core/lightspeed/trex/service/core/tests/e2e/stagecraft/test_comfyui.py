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

__all__ = ["TestComfyUIService"]

import asyncio
import tempfile
from collections import deque
from contextlib import AsyncExitStack
from contextvars import ContextVar
from copy import deepcopy
from functools import partial
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import omni.kit.commands
import omni.usd
from carb.settings import get_settings
from lightspeed.common.constants import REMIX_INGESTED_ASSETS_FOLDER
from lightspeed.trex.asset_pipeline.core.worker import await_settled, run_in_worker_thread
from lightspeed.trex.comfyui.core import get_comfyui_core_instance
from lightspeed.trex.comfyui.core.apply_handler import ComfyUITextureApplyHandler
from lightspeed.trex.comfyui.core.constants import COMFYUI_PROCESSED_FOLDER
from lightspeed.trex.comfyui.core.core import ComfyUICore, ComfyUISubmission, ComfyUISubmissionResult
from lightspeed.trex.comfyui.core.models import Workflow
from lightspeed.trex.service.core.routes.stagecraft.comfyui import ComfyUIService
from lightspeed.trex.service.core.routes.stagecraft.jobs import JobsService
from lightspeed.trex.service.core.routes.stagecraft.stage import StageService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING, subscribe_job_auto_save
from lightspeed.trex.service.core.tests.e2e.stagecraft.comfyui_server import ComfyUIServer
from lightspeed.trex.service.core.tests.e2e.stagecraft.helpers import JOB_REQUEST_TIMEOUT, refusal_reasons, wait_for_job
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.job_queue.core import get_job_queue
from omni.flux.job_queue.core.apply_executor import ApplyExecutor
from omni.flux.job_queue.core.apply_handler_registry import ApplyHandlerRegistry
from omni.flux.job_queue.core.enums import EXECUTING_JOB_STATES, TERMINAL_JOB_STATES, ApplyOperation, JobState
from omni.flux.job_queue.core.execute import JobScheduler
from omni.flux.job_queue.core.interface import QueueInterface
from omni.flux.job_queue.core.models import QueueJobSnapshot, UsageSnapshot
from omni.flux.utils.common.api import send_request
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.services.core import main
from omni.usd import StageEventType
from pxr import Sdf

_MATERIAL = "/RootNode/Looks/mat_BC868CE5A075ABB1"
_MESH = "/RootNode/meshes/mesh_CED45075A077A49A/mesh"
_TEXTURE = f"{_MATERIAL}/Shader.inputs:diffuse_texture"
_PREFIX = "/test-comfyui-queue"
_CONTEXT = "test-comfyui-queue"
_WORKFLOWS = f"{_PREFIX}/comfyui/workflows"
_JOBS = f"{_PREFIX}/jobs"
_APPLY_OPERATIONS = (ApplyOperation.APPLYING, ApplyOperation.REAPPLYING, ApplyOperation.REVERTING)
_SUBMISSION_QUEUE: ContextVar[QueueInterface | None] = ContextVar("comfyui_test_submission_queue", default=None)
_request = partial(send_request, timeout=30)


class _FixtureComfyUICore(ComfyUICore):
    """Use the fixture queue only for submissions from this core."""

    def __init__(self, queue: QueueInterface):
        """Bind a private queue to the fixture core."""
        super().__init__(_CONTEXT)
        self._queue = queue

    async def submit_prepared_submission(self, submission: ComfyUISubmission, **kwargs) -> ComfyUISubmissionResult:
        """Submit to the fixture queue without redirecting other producers."""
        token = _SUBMISSION_QUEUE.set(self._queue)
        try:
            return await super().submit_prepared_submission(submission, **kwargs)
        finally:
            _SUBMISSION_QUEUE.reset(token)


def _workflow_pair() -> tuple[dict, dict]:
    """Return a texture workflow with an explicit preset and real ComfyUI node types."""
    return (
        {
            "10": {
                "class_type": "ImageScaleBy",
                "inputs": {"image": ["177", 0], "upscale_method": "nearest-exact", "scale_by": 1.0},
                "_meta": {
                    "rtx-remix": {
                        "inputs": {
                            "scale_by": {
                                "name": "Scale",
                                "type": "float",
                                "additional_data": {"tooltip": "Scale factor for the input image."},
                            }
                        }
                    }
                },
            },
            "177": {
                "class_type": "LoadImage",
                "inputs": {"image": "source.png"},
                "_meta": {
                    "rtx-remix": {
                        "inputs": {"image": {"name": "Texture", "type": "str", "remix_type": "texture_file_path"}}
                    }
                },
            },
            "181": {
                "class_type": "RTXRemixSaveTexture",
                "inputs": {
                    "textures": ["10", 0],
                    "texture_type": "albedo",
                    "colorspace": "sRGB",
                    "file_extension": ".png",
                },
                "_meta": {
                    "rtx-remix": {
                        "output": {
                            "name": "Albedo",
                            "type": "str",
                            "remix_type": "texture_file_path",
                            "additional_data": {"texture_type": "albedo"},
                        }
                    }
                },
            },
        },
        {
            "extra": {
                "rtx-remix": {
                    "activePreset": "Large",
                    "presets": {"Large": {"inputs": {"10.scale_by": {"value": 2.0}}}},
                }
            }
        },
    )


class TestComfyUIService(AsyncTestCase):
    """Exercise Remix routes, jobs, and stage Apply against a ComfyUI HTTP stand-in."""

    async def setUp(self):
        """Mount the real route classes with a private project, core, scheduler, and queue."""
        self.graph_ids: set[UUID] = set()
        self.auto_apply = False
        async with AsyncExitStack() as cleanup:
            directory = cleanup.enter_context(tempfile.TemporaryDirectory())
            self.queue = QueueInterface(str(Path(directory) / "queue.sqlite"))
            cleanup.callback(self.queue.shutdown)
            # Reuse the context across tests. Native layer events can outlive a context that the fixture destroys.
            self.context = omni.usd.get_context(_CONTEXT) or omni.usd.create_context(_CONTEXT)
            settings = get_settings()
            auto_save_before = settings.get(AUTO_SAVE_SETTING)
            if auto_save_before is None:
                cleanup.callback(settings.destroy_item, AUTO_SAVE_SETTING)
            else:
                cleanup.callback(settings.set, AUTO_SAVE_SETTING, auto_save_before)
            settings.set_bool(AUTO_SAVE_SETTING, False)
            self.server = ComfyUIServer()
            self.server.workflows[("rtx-remix", "material")] = _workflow_pair()
            self.server.start()
            cleanup.push_async_callback(run_in_worker_thread, self.server.stop)

            # Kit has one command history. Keep fixture commands and redo invalidation out of the original stacks.
            cleanup.enter_context(patch("omni.kit.undo.undo._undo_stack", deque()))
            cleanup.enter_context(patch("omni.kit.undo.undo._redo_stack", deque()))
            await cleanup.enter_async_context(
                open_test_project("usd/project_example/combined.usda", context_name=_CONTEXT)
            )
            stage = self.context.get_stage()
            replacements = Path(stage.GetRootLayer().realPath).with_name("replacements.usda")
            edit_layer = next(layer for layer in stage.GetLayerStack() if Path(layer.realPath) == replacements)
            stage.SetEditTarget(edit_layer)
            self.saved = asyncio.Event()
            self.save_subscription = self.context.get_stage_event_stream().create_subscription_to_pop(
                self.__on_stage_event
            )
            cleanup.callback(setattr, self, "save_subscription", None)

            self.core = _FixtureComfyUICore(self.queue)
            cleanup.callback(self.core.destroy)
            cleanup.enter_context(
                patch(
                    "lightspeed.trex.comfyui.core.core.get_job_queue",
                    new=lambda: _SUBMISSION_QUEUE.get() or get_job_queue(),
                )
            )
            cleanup.enter_context(
                patch(
                    "lightspeed.trex.service.core.routes.stagecraft.comfyui.comfyui.get_comfyui_core_instance",
                    new=lambda name: self.core if name == _CONTEXT else get_comfyui_core_instance(name),
                )
            )
            registry = ApplyHandlerRegistry()
            cleanup.callback(registry.destroy)
            registry.register_plugins([ComfyUITextureApplyHandler])
            self.executor = ApplyExecutor(self.queue, registry, lambda: self.auto_apply)
            cleanup.push_async_callback(self.executor.shutdown)
            self.scheduler = JobScheduler(self.queue)
            cleanup.push_async_callback(self.scheduler.stop)
            with (
                patch(
                    "lightspeed.trex.service.core.routes.stagecraft.jobs.jobs.get_job_queue", return_value=self.queue
                ),
                patch(
                    "lightspeed.trex.service.core.routes.stagecraft.jobs.jobs.get_apply_executor",
                    return_value=self.executor,
                ),
                patch("lightspeed.trex.service.core.saving.get_apply_executor", return_value=self.executor),
            ):
                jobs = JobsService(context_name=_CONTEXT)
                self.job_save_subscription = subscribe_job_auto_save()
            cleanup.callback(setattr, self, "job_save_subscription", None)
            for service in (ComfyUIService(_CONTEXT), jobs, StageService(_CONTEXT)):
                prefix = f"{_PREFIX}{service.prefix}"
                main.register_router(router=service.router, prefix=prefix)
                cleanup.callback(main.deregister_router, router=service.router, prefix=prefix)
            cleanup.push_async_callback(self._delete_owned_graphs)
            self.cleanup = cleanup.pop_all()

    async def tearDown(self):
        """Release fixture resources in reverse acquisition order."""
        await await_settled(self.cleanup.aclose())

    async def _delete_owned_graphs(self) -> None:
        """Stop and remove only graphs the fixture submitted to its queue."""
        self.auto_apply = False
        self.server.resume.set()
        self.scheduler.pause()
        graphs = [graph for graph in self.queue.get_graph_snapshots() if graph.graph_id in self.graph_ids]
        for graph in graphs:
            for job in graph.jobs:
                endpoint = f"{_JOBS}/{job.job_id}"
                details = await wait_for_job(_JOBS, job.job_id, lambda value: value["state"] != JobState.SCHEDULED)
                if details["state"] == JobState.IN_PROGRESS and not details["stop_requested"]:
                    response = await send_request(
                        "POST", f"{endpoint}/stop", raw_response=True, timeout=JOB_REQUEST_TIMEOUT
                    )
                    if response.status_code == 409:
                        details = await send_request("GET", endpoint, timeout=JOB_REQUEST_TIMEOUT)
                        self.assertTrue(
                            details["state"] not in EXECUTING_JOB_STATES or details["stop_requested"], response.text
                        )
                    else:
                        response.raise_for_status()
                await wait_for_job(
                    _JOBS,
                    job.job_id,
                    lambda value: (
                        value["state"] not in EXECUTING_JOB_STATES
                        and value["apply_state"]["operation"] not in _APPLY_OPERATIONS
                    ),
                )
        await self.scheduler.stop()
        await self.executor.wait_idle()
        if graphs:
            await run_in_worker_thread(self.queue.delete_graphs, [graph.graph_id for graph in graphs], UsageSnapshot())

    async def test_list_workflows_reads_fresh_sources_presets_and_unavailable_hint(self):
        """Discovery reads current server data and gives guidance when the server stops."""
        # Both sources remain selectable, and an unusable workflow explains why it cannot run.
        self.server.workflows[("user", "material")] = _workflow_pair()
        # The mesh export node from the mesh uplift fixture adds a mesh input to the user workflow.
        self.server.workflows[("user", "material")][0]["182"] = {
            "class_type": "RTXRemixExportMeshNode",
            "inputs": {"mesh_file_path": "", "filename_prefix": "3D/n1x", "output_format": "same"},
            "_meta": {
                "rtx-remix": {
                    "inputs": {"mesh_file_path": {"name": "Input Mesh", "type": "str", "remix_type": "mesh_file_path"}},
                    "output": {"name": "Upscaled Mesh", "type": "str", "remix_type": "mesh_file_path"},
                }
            },
        }
        self.server.workflows[("user", "no-output")] = ({}, {})
        response = await _request("GET", _WORKFLOWS)
        self.assertEqual(response["status"], "available")
        workflows = {(item["source_type"], item["name"]): item for item in response["workflows"]}
        self.assertEqual(set(workflows), {("rtx-remix", "material"), ("user", "material"), ("user", "no-output")})
        material = workflows[("rtx-remix", "material")]
        self.assertTrue(material["usable"])
        self.assertEqual(material["active_preset"], "Large")
        inputs = {item["port_id"]: item for item in material["inputs"]}
        scale = inputs["10.inputs.scale_by"]
        self.assertEqual(scale["description"], "Scale factor for the input image.")
        self.assertEqual(scale["default"], {"resolver": "Constant", "parameters": {"value": 2.0}})
        constant = next(option for option in scale["resolvers"] if option["label"] == "Constant")
        (value_parameter,) = constant["parameters"]
        self.assertEqual(value_parameter["name"], "value")
        self.assertEqual(value_parameter["type"], "float")
        self.assertEqual(value_parameter["default"], 0.0)
        self.assertTrue(constant["description"])
        self.assertNotIn("choices", value_parameter)
        texture = inputs["177.inputs.image"]
        self.assertEqual(
            texture["default"], {"resolver": "Selected Texture", "parameters": {"texture_type": "DIFFUSE"}}
        )
        texture_options = {option["label"]: option for option in texture["resolvers"]}
        self.assertIn("Constant", texture_options)
        self.assertNotIn("Selected Mesh", texture_options)
        self.assertEqual(texture_options["Selected Texture"]["requires"], {})
        self.assertFalse(texture_options["Selected Texture"]["stage_wide"])
        self.assertTrue(texture_options["All Textures"]["stage_wide"])
        (texture_type,) = texture_options["Selected Texture"]["parameters"]
        self.assertEqual(texture_type["name"], "texture_type")
        self.assertEqual(texture_type["type"], "string")
        self.assertIn("DIFFUSE", texture_type["choices"])
        self.assertIn("ROUGHNESS", texture_type["choices"])
        self.assertEqual(texture_type["default"], "DIFFUSE")
        self.assertEqual(material["outputs"][0]["node_id"], "181")
        self.assertFalse(workflows[("user", "no-output")]["usable"])
        self.assertIn("processable file output", workflows[("user", "no-output")]["reason"])

        # A texture resolver must use the same scope as its workflow's mesh input.
        mixed = workflows[("user", "material")]
        self.assertTrue(mixed["usable"], mixed.get("reason"))
        mixed_texture = next(item for item in mixed["inputs"] if item["port_id"] == "177.inputs.image")
        mixed_options = {option["label"]: option for option in mixed_texture["resolvers"]}
        self.assertEqual(
            mixed_options["Selected Texture"]["requires"], {"182.inputs.mesh_file_path": ["Selected Mesh"]}
        )
        self.assertEqual(mixed_options["All Textures"]["requires"], {"182.inputs.mesh_file_path": ["All Meshes"]})

        # A second discovery request uses a changed preset without a panel refresh.
        self.server.workflows[("rtx-remix", "material")][1]["extra"]["rtx-remix"]["presets"]["Large"]["inputs"][
            "10.scale_by"
        ]["value"] = 3.0
        response = await _request("GET", _WORKFLOWS)
        material = next(item for item in response["workflows"] if item["source_type"] == "rtx-remix")
        self.assertEqual(material["inputs"][0]["default"]["parameters"]["value"], 3.0)

        # Discovery stays readable when submission must report an unavailable server.
        await asyncio.to_thread(self.server.close)
        unavailable = await _request("GET", _WORKFLOWS)
        self.assertEqual(unavailable["status"], "unavailable")
        self.assertEqual(unavailable["workflows"], [])
        self.assertIn("AI Tools server settings", unavailable["hint"])
        refused = await _request(
            "POST", f"{_WORKFLOWS}/run", json={"name": "material", "prim_paths": [_MATERIAL]}, raw_response=True
        )
        self.assertEqual(refused.status_code, 503, refused.text)

    async def test_run_workflow_auto_applies_saves_reverts_and_undoes_one_step(self):
        """A route submission preserves panel data and produces one saved, reversible texture change."""
        # Keep a different panel input so a request cannot silently replace the user's work.
        panel = Workflow.from_litegraph_dict(*_workflow_pair(), name="Panel only", context_name=_CONTEXT)
        panel.inputs[0].value.parameters[0].set_value(0.5)
        self.core.set_workflow(panel)
        panel_before = deepcopy(panel)
        stage = self.context.get_stage()
        layer = stage.GetEditTarget().GetLayer()
        original = stage.GetAttributeAtPath(_TEXTURE).Get().path
        stage_before = self._stage_contents()
        self.auto_apply = True
        get_settings().set_bool(AUTO_SAVE_SETTING, True)

        # Submission returns generation first, reports an unbound prim, and does not edit the stage.
        submitted = await self._run_workflow(
            source_type="rtx-remix",
            prim_paths=[_MESH, "/RootNode/Camera"],
            inputs={
                "Scale": {"resolver": "Constant", "parameters": {"value": 3}},
                "177.inputs.image": {"resolver": "Selected Texture"},
            },
        )
        self.assertEqual(len(submitted["graph_ids"]), 1)
        self.assertEqual(len(submitted["job_ids"]), 2)
        self.assertEqual(submitted["apply_job_ids"], submitted["job_ids"][1:])
        self.assertEqual(submitted["skipped_prims"][0]["prim_path"], "/RootNode/Camera")
        self.assertIn("No material", submitted["skipped_prims"][0]["reason"])
        self.assertEqual(self._stage_contents(), stage_before)
        self.assertIs(self.core.workflow, panel)
        self.assertEqual(panel, panel_before)
        listed = await _request("GET", _JOBS)
        graph = next(item for item in listed["graphs"] if item["graph_id"] == submitted["graph_ids"][0])
        self.assertEqual([job["job_id"] for job in graph["jobs"]], submitted["job_ids"])
        self.assertEqual([job["state"] for job in graph["jobs"]], ["QUEUED", "WAITING_FOR_DEPENDENCIES"])

        # Remix downloads the fixture image and processes it before automatic Apply saves the project.
        self.saved.clear()
        self.scheduler.start()
        for job_id in submitted["job_ids"]:
            finished = await wait_for_job(_JOBS, job_id, lambda value: value["state"] in TERMINAL_JOB_STATES)
            self.assertEqual(finished["state"], JobState.DONE, finished)
        apply_id = submitted["apply_job_ids"][0]
        await wait_for_job(_JOBS, apply_id, lambda value: value["apply_state"]["disposition"] == "applied")
        await asyncio.wait_for(self.saved.wait(), 30)
        applied = stage.GetAttributeAtPath(_TEXTURE).Get().path
        self.assertNotEqual(applied, original)
        disk = Sdf.Layer.OpenAsAnonymous(layer.realPath)
        self.assertEqual(disk.GetAttributeAtPath(_TEXTURE).default.path, applied)
        self.assertEqual(self.server.prompts[0]["10"]["inputs"]["scale_by"], 3.0)
        self.assertIs(type(self.server.prompts[0]["10"]["inputs"]["scale_by"]), float)

        # Revert restores the composed texture and removes its replacement opinion on disk.
        reverted = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": False})
        self.assertEqual(reverted["apply_state"]["disposition"], "declined")
        self.assertEqual(stage.GetAttributeAtPath(_TEXTURE).Get().path, original)
        disk = Sdf.Layer.OpenAsAnonymous(layer.realPath)
        self.assertIsNone(disk.GetAttributeAtPath(_TEXTURE))

        # One Undo must restore the original texture after Reapply.
        reapplied = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": True})
        self.assertEqual(reapplied["apply_state"]["disposition"], "applied")
        self.assertEqual(stage.GetAttributeAtPath(_TEXTURE).Get().path, applied)
        undone = await _request("POST", f"{_PREFIX}/stage/undo")
        self.assertEqual(undone["steps_applied"], 1)
        self.assertEqual(stage.GetAttributeAtPath(_TEXTURE).Get().path, original)

        # An idle graph can be removed through the same public queue surface. No queue window registers a usage
        # reader here, as in the headless app, and the undone texture is unused, so its published folder goes too.
        self.assertIsNone(self.queue.usage_snapshot_provider)
        published = (
            Path(stage.GetRootLayer().realPath).parent
            / REMIX_INGESTED_ASSETS_FOLDER
            / COMFYUI_PROCESSED_FOLDER
            / UUID(submitted["job_ids"][0]).hex[:12]
        )
        self.assertTrue(published.is_dir(), published)
        deleted = await _request("POST", f"{_JOBS}/delete", json={"graph_ids": submitted["graph_ids"]})
        self.assertEqual(deleted["graph_ids"], submitted["graph_ids"])
        self.assertEqual(deleted["retained_output_folders"], [])
        self.assertFalse(published.exists(), published)
        listed = await _request("GET", _JOBS)
        self.assertNotIn(submitted["graph_ids"][0], [item["graph_id"] for item in listed["graphs"]])

    async def test_headless_delete_retains_texture_used_by_the_stage(self):
        """Remove the graph without removing its applied texture."""
        # Apply the output in the open project so Delete must find a live reference without a queue window.
        self.assertIsNone(self.queue.usage_snapshot_provider)
        get_settings().set_bool(AUTO_SAVE_SETTING, True)
        texture = self.context.get_stage().GetAttributeAtPath(_TEXTURE)
        original = texture.Get()
        submitted = await self._run_workflow()
        self.scheduler.start()
        (apply_id,) = submitted["apply_job_ids"]
        finished = await wait_for_job(_JOBS, apply_id, lambda value: value["state"] in TERMINAL_JOB_STATES)
        self.assertEqual(finished["state"], JobState.DONE, finished)
        applied = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": True})
        self.assertEqual(applied["apply_state"]["disposition"], "applied")
        asset = texture.Get()
        self.assertNotEqual(asset, original)
        self.assertTrue(asset.resolvedPath, asset)
        output = Path(asset.resolvedPath)
        content = output.read_bytes()
        self.assertTrue(content, output)

        # Delete removes the graph but preserves the reference and the file data.
        deleted = await _request("POST", f"{_JOBS}/delete", json={"graph_ids": submitted["graph_ids"]})
        self.assertEqual(deleted["graph_ids"], submitted["graph_ids"])
        listed = await _request("GET", _JOBS)
        self.assertNotIn(submitted["graph_ids"][0], [item["graph_id"] for item in listed["graphs"]])
        self.assertEqual(texture.Get(), asset)
        self.assertEqual(output.read_bytes(), content)

    async def test_stop_running_generation_skips_dependents_and_retry_finishes(self):
        """Stop cancels the Remix job, Retry restores its dependent, and Decline leaves the stage unchanged."""
        # Hold the stand-in history response to keep the Remix job active with observable progress.
        self.server.hold("/history/")
        self.scheduler.start()
        self.auto_apply = True
        stage_before = self._stage_contents()
        submitted = await self._run_workflow()
        generation_id, apply_id = submitted["job_ids"]
        running = await wait_for_job(
            _JOBS, generation_id, lambda value: value["progress"] and value["progress"]["completed"] == 2
        )
        self.assertEqual(running["state"], "IN_PROGRESS")
        self.assertIn("generating", running["progress"]["detail"])
        self.assertTrue(await asyncio.to_thread(self.server.holding.wait, 10))
        # Retry and Delete must refuse while the graph has active work.
        for endpoint, body in ((f"{generation_id}/retry", None), ("delete", {"graph_ids": submitted["graph_ids"]})):
            refused = await _request("POST", f"{_JOBS}/{endpoint}", json=body, raw_response=True)
            self.assertEqual(refused.status_code, 409, refused.text)

        # Stop after the long poll subscribes and samples the original job state.
        loop = asyncio.get_running_loop()
        poll_ready = asyncio.Event()
        get_snapshot = self.queue.get_job_snapshot
        generation_uuid = UUID(generation_id)
        reads = 0

        def observe_poll(job_id: UUID) -> QueueJobSnapshot:
            """Signal after the long poll reads its initial and current state."""
            nonlocal reads
            snapshot = get_snapshot(job_id)
            if job_id == generation_uuid:
                reads += 1
                if reads == 2:
                    loop.call_soon_threadsafe(poll_ready.set)
            return snapshot

        with patch.object(self.queue, "get_job_snapshot", new=observe_poll):
            waiting = asyncio.create_task(
                _request("GET", f"{_JOBS}/{generation_id}?wait_seconds=60", timeout=60 + JOB_REQUEST_TIMEOUT)
            )
            try:
                await asyncio.wait_for(poll_ready.wait(), JOB_REQUEST_TIMEOUT)
                self.assertFalse(waiting.done())
                await _request("POST", f"{_JOBS}/{generation_id}/stop", timeout=JOB_REQUEST_TIMEOUT)
                changed = await asyncio.wait_for(waiting, JOB_REQUEST_TIMEOUT)
                self.assertNotEqual(changed, running)
            finally:
                self.server.resume.set()
                if not waiting.done():
                    waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
        stopped = await wait_for_job(_JOBS, generation_id, lambda value: value["state"] == JobState.FAILED)
        # Remix must send an interrupt to the stand-in. This does not verify that ComfyUI interrupts a live prompt.
        self.assertEqual(self.server.interrupts, ["prompt-1"])
        self.assertIn("cancelled", stopped["error_message"])
        dependent = await wait_for_job(_JOBS, apply_id, lambda value: value["state"] == JobState.SKIPPED)
        self.assertEqual(dependent["apply_state"]["disposition"], "not_applicable")
        self.assertEqual(self._stage_contents(), stage_before)

        # Retry uses the same ids and runs both real jobs again without automatic stage changes.
        self.scheduler.pause()
        self.auto_apply = False
        retried = await _request("POST", f"{_JOBS}/{generation_id}/retry")
        self.assertEqual(retried["state"], "QUEUED")
        self.assertIsNone(retried["error_message"])
        self.scheduler.start()
        for job_id in submitted["job_ids"]:
            finished = await wait_for_job(_JOBS, job_id, lambda value: value["state"] in TERMINAL_JOB_STATES)
            self.assertEqual(finished["state"], JobState.DONE, finished)
        self.assertEqual(len(self.server.prompts), 2)

        # Decline must leave the known fixture edit as the next command that Undo removes.
        success, _ = omni.kit.commands.execute(
            "CreatePrim", prim_path="/DeclineMarker", prim_type="Scope", context_name=_CONTEXT
        )
        stage = self.context.get_stage()
        self.assertTrue(success and stage.GetPrimAtPath("/DeclineMarker"))
        declined = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": False})
        self.assertEqual(declined["apply_state"]["disposition"], "declined")
        undone = await _request("POST", f"{_PREFIX}/stage/undo")
        self.assertEqual(undone["steps_applied"], 1)
        self.assertFalse(stage.GetPrimAtPath("/DeclineMarker"))
        self.assertEqual(self._stage_contents(), stage_before)

    async def test_apply_during_edit_session_waits_until_the_history_is_released(self):
        """Manual Apply and Revert refuse a held history, and automatic Apply resumes after release."""
        self.auto_apply = True
        stage = self.context.get_stage()
        original = stage.GetAttributeAtPath(_TEXTURE).Get().path

        # The stage watcher resumes pending Apply through the shared queue. Send it to the fixture queue.
        with (
            patch(
                "lightspeed.trex.asset_pipeline.core.jobs.apply_stage_watcher.get_job_queue", return_value=self.queue
            ),
            patch("omni.flux.job_queue.core.handlers.get_apply_executor", return_value=self.executor),
        ):
            # Finished output stays pending while another edit owns the undo history.
            with Setup.holding_undo_history():
                submitted = await self._run_workflow()
                self.scheduler.start()
                apply_id = submitted["apply_job_ids"][0]
                finished = await wait_for_job(_JOBS, apply_id, lambda value: value["state"] in TERMINAL_JOB_STATES)
                self.assertEqual(finished["state"], JobState.DONE, finished)
                self.assertEqual(finished["apply_state"]["disposition"], "pending")
                refused = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": True}, raw_response=True)
                self.assertEqual(refused.status_code, 409, refused.text)
                self.assertIn("undo history", refusal_reasons(refused))
                self.assertEqual(stage.GetAttributeAtPath(_TEXTURE).Get().path, original)
                missing = await _request("POST", f"{_JOBS}/{uuid4()}/apply", json={"apply": True}, raw_response=True)
                self.assertEqual(missing.status_code, 404, missing.text)

            # Releasing the hold is enough. No explicit Apply or queue mutation is required.
            await wait_for_job(_JOBS, apply_id, lambda value: value["apply_state"]["disposition"] == "applied")
        applied = stage.GetAttributeAtPath(_TEXTURE).Get().path
        self.assertNotEqual(applied, original)
        with Setup.holding_undo_history():
            refused = await _request("POST", f"{_JOBS}/{apply_id}/apply", json={"apply": False}, raw_response=True)
            self.assertEqual(refused.status_code, 409, refused.text)
            self.assertEqual(stage.GetAttributeAtPath(_TEXTURE).Get().path, applied)

    async def test_refused_requests_keep_the_queue_and_complete_reorder_succeeds(self):
        """Invalid input, unknown ids, busy preparation, and incomplete order do not mutate queued work."""
        # Input validation refuses the request before any graph or stage change exists.
        stage_before = self._stage_contents()
        before = await _request("GET", _JOBS)
        for port, override, expected in (
            ("Scale", {"resolver": "Constant", "parameters": {"value": "bad"}}, ("value", "float")),
            (
                "Texture",
                {"resolver": "Selected Texture", "parameters": {"unknown_parameter": "DIFFUSE"}},
                ("unknown_parameter", "texture_type"),
            ),
            ("Texture", {"resolver": "Selected Mesh"}, ("Selected Mesh", "Selected Texture")),
        ):
            with self.subTest(port=port, override=override):
                refused = await _request(
                    "POST",
                    f"{_WORKFLOWS}/run",
                    json={"name": "material", "prim_paths": [_MATERIAL], "inputs": {port: override}},
                    raw_response=True,
                )
                self.assertEqual(refused.status_code, 422, refused.text)
                for text in expected:
                    self.assertIn(text, refusal_reasons(refused))
        self.assertEqual(await _request("GET", _JOBS), before)
        self.assertEqual(self._stage_contents(), stage_before)
        missing = await _request("GET", f"{_JOBS}/{uuid4()}", raw_response=True)
        self.assertEqual(missing.status_code, 404, missing.text)
        invalid_wait = await _request("GET", f"{_JOBS}/{uuid4()}?wait_seconds=61", raw_response=True)
        self.assertEqual(invalid_wait.status_code, 422, invalid_wait.text)

        # A second run cannot enter while the first request reads its workflow.
        self.server.hold("/rtx-remix/v1/workflows/api/")
        preparing = asyncio.create_task(self._run_workflow())
        try:
            self.assertTrue(await asyncio.to_thread(self.server.holding.wait, 10))
            busy = await _request(
                "POST", f"{_WORKFLOWS}/run", json={"name": "material", "prim_paths": [_MATERIAL]}, raw_response=True
            )
            self.assertEqual(busy.status_code, 409, busy.text)
        finally:
            self.server.resume.set()
            first = await preparing
        second = await self._run_workflow()

        # Only a complete permutation can replace the queue order.
        ordered = [item["graph_id"] for item in before["graphs"]] + second["graph_ids"] + first["graph_ids"]
        reordered = await _request("POST", f"{_JOBS}/reorder", json={"graph_ids": ordered})
        self.assertEqual([item["graph_id"] for item in reordered["graphs"]], ordered)
        incomplete = await _request(
            "POST", f"{_JOBS}/reorder", json={"graph_ids": first["graph_ids"]}, raw_response=True
        )
        self.assertEqual(incomplete.status_code, 409, incomplete.text)
        self.assertEqual(await _request("GET", _JOBS), reordered)

    async def _run_workflow(self, **overrides) -> dict:
        """Submit the served texture workflow through its public REST route."""
        result = await _request(
            "POST", f"{_WORKFLOWS}/run", json={"name": "material", "prim_paths": [_MATERIAL], **overrides}
        )
        self.graph_ids.update(UUID(graph_id) for graph_id in result["graph_ids"])
        return result

    def _stage_contents(self) -> dict[str, str]:
        """Read local layer content to detect a stage change."""
        return {layer.identifier: layer.ExportToString() for layer in self.context.get_stage().GetLayerStack()}

    def __on_stage_event(self, event):
        if event.type == int(StageEventType.SAVED):
            self.saved.set()
