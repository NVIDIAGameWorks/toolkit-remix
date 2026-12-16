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

import asyncio
import pathlib
import tempfile
import threading
from functools import partial
from unittest import mock

from lightspeed.trex.asset_pipeline.core.jobs import TextureOptimizationJob
from lightspeed.trex.asset_pipeline.core.jobs.apply_handler import SaveTextureMetadataHandler
from lightspeed.trex.asset_pipeline.core.jobs.models import ReferenceTarget, TextureOptimizationRequest
from lightspeed.trex.comfyui.core import connection, extension, settings
from lightspeed.trex.comfyui.core import core as core_module
from lightspeed.trex.comfyui.core.api import ComfyUIAPI
from lightspeed.trex.comfyui.core.apply_handler import ComfyUITextureApplyHandler
from lightspeed.trex.comfyui.core.connection import get_connected_endpoint, set_connected_endpoint
from lightspeed.trex.comfyui.core.constants import COMFYUI_WORKFLOWS_ROUTE
from lightspeed.trex.comfyui.core.core import (
    ComfyUIBusyError,
    ComfyUICore,
    ComfyUICoreDestroyedError,
    ComfyUISubmission,
    ComfyUIWorkflowError,
)
from lightspeed.trex.comfyui.core.enums import (
    WORKFLOW_TYPES_BY_CATEGORY,
    ComfyUIEventType,
    ComfyUIOperation,
    ComfyUIState,
    IntroducingLayer,
    MeshReferenceSelection,
    OutputApplyBehavior,
    RemixType,
    WorkflowCategory,
    WorkflowSourceType,
    WorkflowType,
)
from lightspeed.trex.comfyui.core.events import publish_comfyui_event, subscribe_comfyui_event
from lightspeed.trex.comfyui.core.job import ComfyUIJob
from lightspeed.trex.comfyui.core.models import (
    ComfyUIInputBinding,
    ComfyUIWorkflowRequest,
    Workflow,
    WorkflowInput,
    WorkflowOutput,
    WorkflowTypeCategory,
    WorkflowTypeOption,
)
from lightspeed.trex.comfyui.core.resolvers import (
    AllStageMeshesResolver,
    AllStageTexturesResolver,
    ConstantResolver,
    ResolverConfigurationError,
    ResolverValueError,
    SelectedMeshResolver,
    SelectedPrimPathResolver,
    SelectedTextureResolver,
    StageExpandingResolver,
    ValueResolver,
    get_resolver_factory,
)
from lightspeed.trex.comfyui.core.tests.unit.fixtures import get_test_workflow_pair
from omni.flux.asset_importer.core.data_models import TextureTypes
from omni.flux.job_queue.core.enums import JobState
from omni.flux.job_queue.core.errors import QueueSubmissionError
from omni.flux.job_queue.core.interface import QueueInterface
from omni.flux.job_queue.core.job import JobGraph, JobOutputs
from omni.flux.job_queue.core.models import QueueJob
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd, UsdGeom, UsdShade

__all__ = ("TestComfyUICore",)


def _make_prim(path: str) -> mock.MagicMock:
    """Create a mock USD prim with a stable path.

    Args:
        path: USD path returned by the prim mock.

    Returns:
        A prim mock configured with the requested path.
    """
    prim = mock.MagicMock()
    prim.GetPath.return_value = path
    return prim


def _make_context(
    project_path: str = "/project/project.usda",
    edit_target: str = "/project/mod.usda",
) -> mock.MagicMock:
    """Create a mock USD context with root and edit-target layers.

    Args:
        project_path: Identifier exposed by the stage root layer.
        edit_target: Identifier exposed by the stage edit-target layer.

    Returns:
        A context mock with a stage configured for both layer identifiers.
    """
    context = mock.MagicMock()
    stage = context.get_stage.return_value
    stage.GetRootLayer.return_value.identifier = project_path
    stage.GetRootLayer.return_value.anonymous = False
    stage.GetEditTarget.return_value.GetLayer.return_value.identifier = edit_target
    stage.GetEditTarget.return_value.GetLayer.return_value.anonymous = False
    return context


def _make_material(path: str) -> mock.MagicMock:
    """Create a material mock with a stable prim identity.

    Args:
        path: USD path used to derive the material path and name.

    Returns:
        A material mock configured with the requested prim identity.
    """
    material = mock.MagicMock()
    material.GetPrim.return_value.GetPath.return_value = path
    material.GetPrim.return_value.GetName.return_value = path.rsplit("/", 1)[-1]
    return material


def _get_workflow_request(graph: JobGraph, job: ComfyUIJob) -> ComfyUIWorkflowRequest:
    """Return the exact typed literal request bound to a generated job.

    Args:
        graph: Graph containing the generation job and its literal inputs.
        job: Generation job whose request should be returned.

    Returns:
        Typed workflow request bound to the job.

    Raises:
        RuntimeError: If the graph does not contain exactly one matching request binding.
    """
    bindings = [
        binding
        for binding in graph.literal_inputs
        if binding.job_id == job.job_id and binding.port is ComfyUIJob.WORKFLOW_REQUEST
    ]
    if len(bindings) != 1 or type(bindings[0].value) is not ComfyUIWorkflowRequest:
        raise RuntimeError("ComfyUI job does not have exactly one typed workflow request")
    return bindings[0].value


def _get_graph_shape(graph: JobGraph) -> tuple[tuple[str, object, str, object], ...]:
    """Return exact job names and typed ports for every graph connection.

    Args:
        graph: Job graph whose connections are inspected.

    Returns:
        Ordered source name, source port, target name, and target port tuples.
    """
    jobs_by_id = {job.job_id: job for job in graph.jobs}
    return tuple(
        (
            jobs_by_id[connection.source_job_id].name,
            connection.source_port,
            jobs_by_id[connection.target_job_id].name,
            connection.target_port,
        )
        for connection in graph.connections
    )


def _build_texture_graphs(
    core: ComfyUICore,
    candidates: list[tuple[mock.MagicMock, list[str]]],
    project_path: str = "/project/project.usda",
    edit_target_layer: str = "/project/mod.usda",
) -> list[JobGraph]:
    """Build texture graphs for material mocks through the shared builder.

    Args:
        core: Core whose selected workflow is built.
        candidates: Material mocks paired with their owner prim paths.
        project_path: Root-layer identifier captured for the Apply target.
        edit_target_layer: Edit-layer identifier captured for the Apply target.

    Returns:
        One graph per accepted material.
    """
    return core._create_job_graphs_for_candidates(
        [core_module._GraphCandidate(material, material.GetPrim(), paths) for material, paths in candidates],
        core._workflow,
        None,
        project_path,
        edit_target_layer,
        ("http", "127.0.0.1", 8188),
        core._client_id,
        core.settings.job_timeout,
        stage=core_module.get_context(core.context_name).get_stage(),
    )


def _texture_output(
    node_id: str,
    texture_type: str = "albedo",
    *,
    order: int = 0,
    apply_behavior: OutputApplyBehavior = OutputApplyBehavior.REPLACE,
) -> WorkflowOutput:
    """Create one typed texture output with explicit persisted settings.

    Args:
        node_id: ComfyUI node that owns the output.
        texture_type: Canonical texture metadata key.
        order: Stable output order.
        apply_behavior: Replace or Do Nothing behavior.

    Returns:
        A fully typed texture workflow output.
    """
    return WorkflowOutput(
        node_id=node_id,
        remix_type=RemixType.TEXTURE_FILE_PATH,
        order=order,
        texture_type=texture_type,
        apply_behavior=apply_behavior,
    )


def _mesh_output(
    node_id: str,
    *,
    order: int = 0,
    apply_behavior: OutputApplyBehavior = OutputApplyBehavior.APPEND,
) -> WorkflowOutput:
    """Create one typed mesh output with explicit persisted settings.

    Args:
        node_id: ComfyUI node that owns the output.
        order: Stable output order.
        apply_behavior: Append, Replace, or Do Nothing behavior.

    Returns:
        A fully typed mesh workflow output.
    """
    return WorkflowOutput(
        node_id=node_id,
        remix_type=RemixType.MESH_FILE_PATH,
        order=order,
        texture_type=None,
        apply_behavior=apply_behavior,
    )


def _workflow_input(
    port_id: str,
    value: ValueResolver,
    *,
    default=None,
    native_type: type = str,
    remix_type: RemixType | None = None,
) -> WorkflowInput:
    """Create one concise workflow input for core behavior tests.

    Args:
        port_id: Stable node-port identifier for the workflow input.
        value: Resolver or literal value assigned to the input.
        default: Fallback value exposed by the input.
        native_type: Python type expected by the ComfyUI node port.
        remix_type: Optional RTX Remix semantic type for the input.

    Returns:
        A workflow input configured with a label derived from its port identifier.
    """
    return WorkflowInput(
        port_id=port_id,
        label=port_id.rsplit(".", 1)[-1],
        native_type=native_type,
        default_value=default,
        value=value,
        remix_type=remix_type,
    )


def _scale_workflow_pair(scale: float = 2.0) -> tuple[dict, dict]:
    """Return workflow exports with a scalar input and no file input."""
    api, full = get_test_workflow_pair()
    del api["177"]
    api["10"]["inputs"] = {"scale_by": 0.5}
    api["10"]["_meta"]["rtx-remix"]["inputs"] = {"scale_by": {"name": "Scale", "type": "float"}}
    preset = full["extra"]["rtx-remix"]["presets"]["Strong"]
    preset["inputs"] = {"10.scale_by": {"value": scale}}
    return api, full


def _accept_graphs(queue: QueueInterface, graphs: tuple[JobGraph, ...]) -> list[QueueJob]:
    """Return the handles that a queue commit gives to its caller."""
    return [QueueJob(queue, graph.graph_id, job.job_id) for graph in graphs for job in graph.iter_jobs()]


class _MissingTextureResolver(ValueResolver[str]):
    """Report a user-facing missing texture without reading USD."""

    label = "Selected Texture"

    def __call__(self, prim) -> str:
        """Raise the user-facing missing-texture reason.

        Args:
            prim: Material prim whose missing texture is reported.

        Raises:
            ResolverValueError: Always, with guidance for resolving the missing input.
        """
        raise ResolverValueError("This material has no albedo texture.")


class TestComfyUICore(AsyncTestCase):
    """Test the public ComfyUI lifecycle and job-preparation behavior."""

    async def setUp(self) -> None:
        """Give each test an isolated extension instance registry."""
        self._settings_backend = mock.MagicMock()
        self._settings_backend.get.return_value = "http"
        self._settings_backend.get_as_string.return_value = "127.0.0.1"
        self._settings_backend.get_as_int.return_value = 8188
        self._settings_patch = mock.patch.object(
            settings,
            "get_settings",
            return_value=self._settings_backend,
        )
        self._settings_patch.start()
        self.addCleanup(self._settings_patch.stop)
        self._notice_listener = mock.MagicMock()
        self._tf_patch = mock.patch.object(core_module, "Tf")
        self._tf = self._tf_patch.start()
        self._tf.Notice.Register.return_value = self._notice_listener
        self.addCleanup(self._tf_patch.stop)
        register_commands_patch = mock.patch.object(extension.omni.kit.commands, "register_all_commands_in_module")
        self._register_commands = register_commands_patch.start()
        self.addCleanup(register_commands_patch.stop)
        unregister_commands_patch = mock.patch.object(extension.omni.kit.commands, "unregister_module_commands")
        self._unregister_commands = unregister_commands_patch.start()
        self.addCleanup(unregister_commands_patch.stop)
        self._saved_instances = extension._instances
        self._saved_shutting_down = extension._shutting_down
        self._saved_started = extension._started
        extension._instances = {}
        extension._shutting_down = False
        extension._started = False
        set_connected_endpoint("texturecraft", None)

    async def tearDown(self) -> None:
        """Restore extension globals after each test."""
        extension._instances.clear()
        extension._instances = self._saved_instances
        extension._shutting_down = self._saved_shutting_down
        extension._started = self._saved_started
        set_connected_endpoint("texturecraft", None)

    def _serve_workflows(self, exports: dict[tuple[WorkflowSourceType, str], tuple[dict, dict]]) -> mock.AsyncMock:
        """Serve catalog and export payloads without making an HTTP request."""
        catalog = {}
        payloads = {COMFYUI_WORKFLOWS_ROUTE: {"workflows": {"api": catalog}}}
        for (source, name), (api, full) in exports.items():
            catalog.setdefault(source.value, []).append({"name": name})
            payloads[f"{COMFYUI_WORKFLOWS_ROUTE}/api/{source.value}/{name}"] = {"data": api}
            payloads[f"{COMFYUI_WORKFLOWS_ROUTE}/full/{source.value}/{name}"] = {"data": full}
        transport = mock.AsyncMock(side_effect=lambda _method, endpoint: payloads[endpoint])
        patch = mock.patch.object(ComfyUIAPI, "_send_request", transport)
        patch.start()
        self.addCleanup(patch.stop)
        return transport

    async def test_core_requires_explicit_context_name(self) -> None:
        """A missing context is rejected at construction."""
        # Arrange
        context_name = None

        # Act
        with self.assertRaises(ValueError) as error_context:
            ComfyUICore(context_name)

        # Assert
        self.assertIn("context_name", str(error_context.exception))

    async def test_core_accepts_explicit_default_context_name(self) -> None:
        """An explicitly supplied empty name selects Kit's default USD context."""
        # Arrange
        context_name = ""

        # Act
        core = ComfyUICore(context_name)

        # Assert
        self.assertEqual(core.context_name, "")

    async def test_visibility_notice_uses_core_context_name(self) -> None:
        """Visibility changes publish for the USD context supplied by the core's parent."""
        # Arrange
        context = mock.MagicMock()
        stage = context.get_stage.return_value
        notice = mock.MagicMock()
        notice.GetChangedInfoOnlyPaths.return_value = [Sdf.Path("/World/Object.visibility")]
        notice.GetResyncedPaths.return_value = []
        core = ComfyUICore("texturecraft")

        # Act
        with (
            mock.patch.object(core_module, "get_context", return_value=context) as get_context,
            mock.patch.object(core_module, "publish_comfyui_event") as publish_event,
        ):
            core._on_objects_changed(notice, stage)

        # Assert
        self._tf.Notice.Register.assert_called_once_with(Usd.Notice.ObjectsChanged, core._on_objects_changed, None)
        get_context.assert_called_once_with("texturecraft")
        publish_event.assert_called_once_with("texturecraft", ComfyUIEventType.STAGE_VISIBILITY_CHANGED)

    async def test_destroy_releases_context_visibility_listener(self) -> None:
        """Destroying a context core revokes its visibility listener."""
        # Arrange
        core = ComfyUICore("texturecraft")

        # Act
        core.destroy()

        # Assert
        self._notice_listener.Revoke.assert_called_once_with()
        self.assertIsNone(core._objects_changed_subscription)

    async def test_submission_block_reason_requires_only_a_live_stage(self) -> None:
        """New graph preparation needs a live stage but not a saved project or validated edit target."""
        # Arrange
        core = ComfyUICore("texturecraft")
        no_project = _make_context()
        no_project.get_stage.return_value = None
        unsaved_project = _make_context()
        unsaved_project.get_stage.return_value.GetRootLayer.return_value.anonymous = True
        invalid_edit_target = _make_context()
        invalid_edit_target.get_stage.return_value.HasLocalLayer.return_value = False
        cases = (
            (
                no_project,
                "Open a project to select materials for new ComfyUI jobs. Existing queued jobs can continue.",
            ),
            (unsaved_project, None),
            (invalid_edit_target, None),
            (_make_context(), None),
        )

        for context, expected_reason in cases:
            with self.subTest(expected_reason=expected_reason):
                # Act
                with mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=context):
                    reason = core.get_submission_block_reason()

                # Assert
                self.assertEqual(reason, expected_reason)

    async def test_configure_request_inputs_uses_class_defaults_for_different_resolver(self) -> None:
        """A different resolver does not inherit the preset resolver's parameters."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow_input = _workflow_input(
            "1.inputs.image",
            SelectedTextureResolver(texture_type=TextureTypes.NORMAL_DX),
            native_type=pathlib.Path,
            remix_type=RemixType.TEXTURE_FILE_PATH,
        )
        workflow = Workflow(inputs=[workflow_input])

        # Act
        core._configure_request_inputs(workflow, {workflow_input.port_id: ("All Textures", {})})

        # Assert
        self.assertIsInstance(workflow_input.value, AllStageTexturesResolver)
        self.assertIs(workflow_input.value.texture_type, TextureTypes.DIFFUSE)
        self.assertIs(workflow_input.value.introducing_layer, IntroducingLayer.CAPTURE)

    async def test_configure_request_inputs_rejects_unknown_parameter_with_accepted_names(self) -> None:
        """An unknown parameter points to the parameters that the resolver accepts."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.image",
                    AllStageTexturesResolver(),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                )
            ]
        )

        # Act / Assert
        with self.assertRaisesRegex(ValueError, r"unknown.*texture_type.*introducing_layer"):
            core._configure_request_inputs(workflow, {"image": ("All Textures", {"unknown": "DIFFUSE"})})

    async def test_configure_request_inputs_rejects_invalid_enum_choices_with_accepted_names(self) -> None:
        """A display value or a member outside the choices reports accepted enum names."""
        for choice in ("Albedo", "OTHER"):
            with self.subTest(choice=choice):
                # Arrange
                core = ComfyUICore("texturecraft")
                workflow = Workflow(
                    inputs=[
                        _workflow_input(
                            "1.inputs.image",
                            SelectedTextureResolver(),
                            native_type=pathlib.Path,
                            remix_type=RemixType.TEXTURE_FILE_PATH,
                        )
                    ]
                )

                # Act / Assert
                with self.assertRaisesRegex(ValueError, r"texture_type.*DIFFUSE.*NORMAL_DX"):
                    core._configure_request_inputs(workflow, {"image": ("Selected Texture", {"texture_type": choice})})

    async def test_configure_request_inputs_normalizes_constant_value(self) -> None:
        """The Constant value parameter converts a file path string to a native path."""
        # Arrange
        core = ComfyUICore("texturecraft")
        path = pathlib.Path(__file__).resolve()
        workflow_input = _workflow_input(
            "1.inputs.image",
            SelectedTextureResolver(),
            native_type=pathlib.Path,
            remix_type=RemixType.TEXTURE_FILE_PATH,
        )
        workflow = Workflow(inputs=[workflow_input])

        # Act
        core._configure_request_inputs(workflow, {"image": ("Constant", {"value": str(path)})})

        # Assert
        self.assertIsInstance(workflow_input.value, ConstantResolver)
        self.assertEqual(workflow_input.value.value, path)

    async def test_configure_request_inputs_rejects_wrong_constant_type_with_parameter_name(self) -> None:
        """A Constant parameter type error identifies the input and parameter."""
        # Arrange
        core = ComfyUICore("texturecraft")
        for invalid in ("0.75", None):
            with self.subTest(value=invalid):
                workflow = Workflow(
                    inputs=[_workflow_input("1.inputs.strength", ConstantResolver(0.5), native_type=float)]
                )

                # Act / Assert
                with self.assertRaisesRegex(ValueError, r"strength.*value.*float"):
                    core._configure_request_inputs(workflow, {"strength": ("Constant", {"value": invalid})})

    async def test_queue_workflow_ambiguous_source_adds_no_graphs(self) -> None:
        """Run requires a source if the name identifies two exports."""
        # Arrange
        core = ComfyUICore("texturecraft")
        transport = self._serve_workflows(
            {
                (WorkflowSourceType.RTX_REMIX, "scale"): _scale_workflow_pair(4.0),
                (WorkflowSourceType.USER, "scale"): _scale_workflow_pair(),
            }
        )
        with (
            mock.patch.object(core_module, "get_context", return_value=_make_context()),
            mock.patch.object(core_module, "get_job_queue") as get_queue,
        ):
            # Act
            with self.assertRaisesRegex(ValueError, "exists in both sources. Set source_type"):
                await core.queue_workflow("scale", [], {})

        # Assert
        transport.assert_awaited_once_with("GET", COMFYUI_WORKFLOWS_ROUTE)
        get_queue.assert_not_called()

    async def test_queue_workflow_explicit_source_preserves_omitted_scale_value_in_prompt(self) -> None:
        """The chosen export supplies the value if an override omits its Constant parameter."""
        # Arrange
        core = ComfyUICore("texturecraft")
        self._serve_workflows(
            {
                (WorkflowSourceType.RTX_REMIX, "scale"): _scale_workflow_pair(4.0),
                (WorkflowSourceType.USER, "scale"): _scale_workflow_pair(),
            }
        )
        queue = mock.Mock(spec=QueueInterface)
        queue.submit_graphs.side_effect = partial(_accept_graphs, queue)
        with (
            mock.patch.object(core_module, "get_context", return_value=_make_context()),
            mock.patch.object(core_module, "get_job_queue", return_value=queue),
        ):
            # Act
            submission = await core.queue_workflow(
                "scale", [], {"Scale": ("Constant", {})}, source_type=WorkflowSourceType.USER
            )

        # Assert
        queue.submit_graphs.assert_called_once_with(submission.graphs)
        (graph,) = submission.graphs
        request = _get_workflow_request(graph, graph.jobs[0])
        self.assertEqual(request.workflow.source_type, WorkflowSourceType.USER)
        self.assertEqual(request.prompt["10"]["inputs"]["scale_by"], 2.0)
        self.assertIs(type(request.prompt["10"]["inputs"]["scale_by"]), float)

    async def test_queue_workflow_requires_explicit_or_independently_authorized_file(self) -> None:
        """A preset file is usable only if the request authorizes it or a stage input resolves it."""
        for mode in ("omitted", "explicit", "stage_binding"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                # Arrange
                core = ComfyUICore("texturecraft")
                self.addCleanup(core.destroy)
                texture = pathlib.Path(directory) / "fixture.png"
                texture.write_bytes(b"fixture")
                api, full = get_test_workflow_pair()
                preset = full["extra"]["rtx-remix"]["presets"]["Strong"]["inputs"]
                preset["177.image"] = {"value": texture.as_posix()}
                if mode == "stage_binding":
                    api["178"] = dict(api["177"])
                inputs = {}
                if mode == "explicit":
                    inputs["177.inputs.image"] = ("Constant", {"value": str(texture)})
                paths = ["/World/Material"] if mode == "stage_binding" else []
                material = _make_material("/World/Material")
                candidate = core_module._MaterialCandidate(material, origins=dict.fromkeys(paths))
                queue = mock.Mock(spec=QueueInterface)
                queue.submit_graphs.side_effect = partial(_accept_graphs, queue)
                self._serve_workflows({(WorkflowSourceType.USER, "material"): (api, full)})
                with (
                    mock.patch.object(core_module, "get_context", return_value=_make_context()),
                    mock.patch.object(core_module, "get_job_queue", return_value=queue),
                    mock.patch.object(core, "_get_material_candidates", return_value=[candidate]),
                    mock.patch.object(core, "_capture_texture_targets", return_value=()),
                    mock.patch.object(SelectedTextureResolver, "__call__", return_value=texture),
                    mock.patch.object(connection, "get_job_queue", return_value=queue),
                ):
                    # Act
                    if mode == "omitted":
                        with self.assertRaisesRegex(ValueError, r"177\.inputs\.image.*explicit Constant value"):
                            await core.queue_workflow("material", paths, inputs)
                    else:
                        submission = await core.queue_workflow("material", paths, inputs)
                    # Clear this test's scheduler permission before the next case.
                    await core.shutdown()

                # Assert
                if mode == "omitted":
                    queue.submit_graphs.assert_not_called()
                else:
                    (graph,) = submission.graphs
                    request = _get_workflow_request(graph, graph.jobs[0])
                    expected_ports = ["177.inputs.image"]
                    if mode == "stage_binding":
                        expected_ports.append("178.inputs.image")
                    self.assertEqual(
                        [(binding.port_id, binding.source) for binding in request.input_bindings],
                        [(port, texture.as_posix()) for port in expected_ports],
                    )

    async def test_queue_workflow_checks_target_after_discovery_and_before_enqueue(self) -> None:
        """Stage, edit-layer, and connection changes prevent a commit at both boundaries."""
        cases = (("stage", "project"), ("layer", "edit layer"), ("disconnect", "connection"))
        for boundary in ("discovery", "commit"):
            for change, expected in cases:
                with self.subTest(boundary=boundary, change=change):
                    await self._assert_changed_target_refuses_enqueue(boundary, change, expected)

    async def _assert_changed_target_refuses_enqueue(self, boundary: str, change: str, expected: str) -> None:
        """Check a target change during a catalog request or before the commit worker starts."""
        # Arrange
        core = ComfyUICore("texturecraft")
        self.addCleanup(core.destroy)
        context = _make_context()
        transport = self._serve_workflows({(WorkflowSourceType.USER, "scale"): _scale_workflow_pair()})
        respond = transport.side_effect

        async def change_target() -> None:
            """Change the identity without changing the endpoint URL or layer identifiers."""
            if change == "stage":
                context.get_stage.return_value = _make_context().get_stage.return_value
            elif change == "layer":
                target = context.get_stage.return_value.GetEditTarget.return_value
                target.GetLayer.return_value = mock.MagicMock(identifier=target.GetLayer.return_value.identifier)
            else:
                await core.shutdown()

        async def send_request(method: str, endpoint: str) -> dict:
            """Change the target during the catalog request if this case checks discovery."""
            if boundary == "discovery" and endpoint == COMFYUI_WORKFLOWS_ROUTE:
                await change_target()
            return respond(method, endpoint)

        async def enqueue(worker):
            """Change the target after the commit leaves the main thread."""
            await change_target()
            return worker()

        transport.side_effect = send_request
        with (
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "get_job_queue") as get_queue,
            mock.patch.object(core_module, "run_in_worker_thread", side_effect=enqueue) as commit,
        ):
            # Act
            with self.assertRaisesRegex(ComfyUIBusyError, expected):
                await core.queue_workflow("scale", [], {})

        # Assert
        get_queue.return_value.submit_graphs.assert_not_called()
        if boundary == "commit":
            commit.assert_awaited_once()
        else:
            transport.assert_awaited_once_with("GET", COMFYUI_WORKFLOWS_ROUTE)

    async def test_queue_workflow_grants_its_server_only_after_the_queue_accepts_it(self) -> None:
        """Run leaves the panel disconnected, and only an accepted Run releases waiting jobs for its server."""
        for refused in (True, False):
            with self.subTest(refused=refused):
                # Arrange
                core = ComfyUICore("texturecraft")
                self.addCleanup(core.destroy)
                core.set_workflow(Workflow(name="Panel workflow"))
                self._serve_workflows({(WorkflowSourceType.USER, "scale"): _scale_workflow_pair()})
                waiting = ComfyUIJob(context_name=core.context_name)
                other_server = ComfyUIJob(context_name=core.context_name, host="other.example")
                queue = mock.Mock(spec=QueueInterface)
                queue.submit_graphs.side_effect = (
                    QueueSubmissionError("queue refused") if refused else partial(_accept_graphs, queue)
                )

                with (
                    mock.patch.object(core_module, "get_context", return_value=_make_context()),
                    mock.patch.object(core_module, "get_job_queue", return_value=queue),
                    mock.patch.object(core_module, "publish_comfyui_event") as publish,
                ):
                    # Act
                    if refused:
                        with self.assertRaisesRegex(RuntimeError, "queue refused the ComfyUI submission"):
                            await core.queue_workflow("scale", [], {})
                    else:
                        submission = await core.queue_workflow("scale", [], {})

                # Assert
                self.assertEqual(core.workflow.name, "Panel workflow")
                self.assertEqual(core.available_workflows, [])
                self.assertIs(core.state, ComfyUIState.READY)
                self.assertFalse(core.is_connected)
                self.assertIsNotNone(other_server.get_schedule_block_reason())
                self.assertIsNone(get_connected_endpoint(core.context_name))
                publish.assert_not_called()
                if refused:
                    self.assertIsNotNone(waiting.get_schedule_block_reason())
                    queue.notify_schedule_conditions_changed.assert_not_called()
                else:
                    (graph,) = submission.graphs
                    self.assertIsNone(graph.jobs[0].get_schedule_block_reason())
                    self.assertIsNone(waiting.get_schedule_block_reason())
                    self.assertEqual(submission.queued_jobs, tuple(_accept_graphs(queue, submission.graphs)))
                    queue.notify_schedule_conditions_changed.assert_called_once_with()
                    with mock.patch.object(connection, "get_job_queue", return_value=queue):
                        await core.shutdown()
                    self.assertIsNotNone(graph.jobs[0].get_schedule_block_reason())
                    self.assertIsNotNone(waiting.get_schedule_block_reason())

    async def test_queue_workflow_selected_input_needs_explicit_prim_paths(self) -> None:
        """A request with no paths does not fall back to the viewport selection."""
        # Arrange
        core = ComfyUICore("texturecraft")
        context = _make_context()
        context.get_selection.return_value.get_selected_prim_paths.return_value = ["/World/Selected"]
        self._serve_workflows({(WorkflowSourceType.USER, "material"): get_test_workflow_pair()})
        with (
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "get_job_queue") as get_queue,
        ):
            # Act
            with self.assertRaisesRegex(ComfyUIWorkflowError, "Select at least one target prim"):
                await core.queue_workflow("material", [], {})

        # Assert
        context.get_selection.assert_not_called()
        get_queue.assert_not_called()

    async def test_list_workflows_core_shutdown_refuses_empty_or_nonempty_catalog(self) -> None:
        """Core shutdown aborts the List request, even if the server returns a complete response."""
        for empty in (True, False):
            with self.subTest(empty=empty):
                # Arrange
                core = ComfyUICore("texturecraft")
                exports = {} if empty else {(WorkflowSourceType.USER, "scale"): _scale_workflow_pair()}
                transport = self._serve_workflows(exports)
                respond = transport.side_effect

                async def send_request(method: str, endpoint: str, *, empty=empty, core=core, respond=respond) -> dict:
                    """Destroy the core before the last successful HTTP response."""
                    if empty or "/full/" in endpoint:
                        core.destroy()
                    return respond(method, endpoint)

                transport.side_effect = send_request

                # Act / Assert
                with self.assertRaisesRegex(ComfyUICoreDestroyedError, "Toolkit service"):
                    await core.list_workflows()

    async def test_create_job_graphs_with_constant_file_preserves_selected_prim_input(self) -> None:
        """A Constant file does not remove the context of another input."""
        for file_type, output, expected_prim in (
            (RemixType.TEXTURE_FILE_PATH, _texture_output("99"), "/World/Looks/Selected"),
            (RemixType.MESH_FILE_PATH, _mesh_output("99"), "/World/Selected"),
        ):
            with self.subTest(title=file_type.value):
                # Arrange
                core = ComfyUICore("texturecraft")
                core._workflow = Workflow(
                    api={"1": {"inputs": {"file": "", "prim": ""}}},
                    inputs=[
                        _workflow_input(
                            "1.inputs.file",
                            ConstantResolver(pathlib.Path(__file__)),
                            native_type=pathlib.Path,
                            remix_type=file_type,
                        ),
                        _workflow_input("1.inputs.prim", SelectedPrimPathResolver()),
                    ],
                    output_specs=[output],
                )
                context = _make_context()
                stage = context.get_stage.return_value
                stage.GetPrimAtPath.side_effect = _make_prim
                material = _make_material("/World/Looks/Selected")
                run_worker = mock.AsyncMock(side_effect=lambda worker, **_kwargs: worker(mock.MagicMock()))
                with (
                    mock.patch.object(core, "_get_submission_target", return_value=(stage, "/root.usda", "/edit.usda")),
                    mock.patch.object(core_module, "get_context", return_value=context),
                    mock.patch.object(core_module, "run_worker_with_latest_progress", run_worker),
                    mock.patch.object(
                        core,
                        "_get_material_candidates",
                        return_value=[
                            core_module._MaterialCandidate(
                                material, {"/World/Selected": None}, {"/World/Selected": None}
                            )
                        ],
                    ),
                    mock.patch.object(core, "_capture_texture_targets", return_value=()),
                    mock.patch.object(
                        type(core.settings), "job_timeout", new_callable=mock.PropertyMock, return_value=7200.0
                    ),
                ):
                    # Act
                    graphs = await core._create_job_graphs(prim_paths=["/World/Selected"])

                # Assert
                graph = graphs[0]
                generation_job = next(job for job in graph.jobs if isinstance(job, ComfyUIJob))
                request = _get_workflow_request(graph, generation_job)
                self.assertEqual(request.prompt["1"]["inputs"]["prim"], expected_prim)
                self.assertEqual(request.timeout, 7200.0)

    async def test_create_texture_constant_graph_ends_at_metadata_apply(self) -> None:
        """A Constant texture lane is one generation job and one texture job that applies metadata."""
        # Arrange
        core = ComfyUICore("texturecraft")
        source_path = pathlib.Path(__file__)
        workflow = Workflow(
            name="Upscale",
            api={"1": {"inputs": {"image": ""}}},
            inputs=[
                _workflow_input(
                    "1.inputs.image",
                    ConstantResolver(source_path),
                    default=pathlib.Path(),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                )
            ],
            output_specs=[_texture_output("99")],
        )
        stage = _make_context().get_stage.return_value

        # Act
        graph = core._create_job_graphs_for_candidates(
            [core_module._GraphCandidate(None, stage.GetPseudoRoot(), [])],
            workflow,
            None,
            "/project/project.usda",
            "/project/mod.usda",
            ("http", "127.0.0.1", 8188),
            core._client_id,
            core.settings.job_timeout,
            stage=stage,
        )[0]

        # Assert
        self.assertEqual([type(job) for job in graph.jobs], [ComfyUIJob, TextureOptimizationJob])
        generation_job, processing_job = graph.jobs
        self.assertEqual(
            _get_graph_shape(graph),
            (
                (
                    "ComfyUI generation",
                    ComfyUIJob.GENERATED_TEXTURES,
                    "Texture optimization",
                    TextureOptimizationJob.SOURCE_TEXTURES,
                ),
            ),
        )
        self.assertIsNone(generation_job.apply_binding)
        self.assertIs(processing_job.apply_binding.output_port, TextureOptimizationJob.PROCESSED_TEXTURES)
        self.assertIs(processing_job.apply_binding.handler_type, SaveTextureMetadataHandler)
        self.assertIsNone(processing_job.apply_binding.target)
        request = _get_workflow_request(graph, generation_job)
        self.assertEqual(
            request.input_bindings,
            (
                ComfyUIInputBinding(
                    port_id="1.inputs.image",
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                    source=str(core_module.OmniUrl(source_path)),
                ),
            ),
        )

    async def test_create_asset_constant_graph_preserves_mesh_input_binding(self) -> None:
        """A constant asset request preserves the source mesh binding."""
        # Arrange
        core = ComfyUICore("texturecraft")
        source_path = pathlib.Path(__file__)
        mesh_output = _mesh_output("200")
        workflow = Workflow(
            name="Generate Asset",
            api={"1": {"inputs": {"model": ""}}},
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    ConstantResolver(source_path),
                    default=pathlib.Path(),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ],
            output_specs=[mesh_output],
        )
        stage = _make_context().get_stage.return_value

        # Act
        graph = core._create_job_graphs_for_candidates(
            [
                core_module._GraphCandidate(
                    None, stage.GetPseudoRoot(), [], overrides={"1.inputs.model": source_path.as_posix()}
                )
            ],
            workflow,
            mesh_output,
            "/project/project.usda",
            "/project/mod.usda",
            ("http", "127.0.0.1", 8188),
            core._client_id,
            core.settings.job_timeout,
            stage=stage,
        )[0]

        # Assert
        request = _get_workflow_request(graph, graph.jobs[0])
        self.assertEqual(
            request.input_bindings,
            (
                ComfyUIInputBinding(
                    port_id="1.inputs.model",
                    remix_type=RemixType.MESH_FILE_PATH,
                    source=source_path.as_posix(),
                ),
            ),
        )

    async def test_create_jobs_marks_material_skipped_with_exact_resolver_reason(self) -> None:
        """An unresolved required texture remains visible as one skipped material job."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow = Workflow(
            name="Upscale",
            api={"68": {"inputs": {"image": ""}}},
            inputs=[
                _workflow_input(
                    "68.inputs.image",
                    _MissingTextureResolver(),
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                )
            ],
            output_specs=[_texture_output("99")],
        )
        core._workflow = workflow

        material = _make_material("/World/Looks/Wall")

        with mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=_make_context()):
            # Act
            graph = _build_texture_graphs(core, [(material, ["/World/Wall"])])[0]

        # Assert
        generation_job, processing_job = graph.jobs
        self.assertEqual(generation_job.skip_reason, "This material has no albedo texture.")
        self.assertIsNone(processing_job.skip_reason)
        self.assertEqual(generation_job.material_path, "/World/Looks/Wall")
        self.assertEqual(generation_job.prim_paths, ["/World/Wall"])
        request = _get_workflow_request(graph, generation_job)
        self.assertEqual(request.input_bindings, ())
        self.assertIsNot(request.workflow, workflow)
        self.assertEqual(graph.name, workflow.display_name)
        self.assertIsNone(generation_job.apply_binding)
        self.assertIs(processing_job.apply_binding.handler_type, ComfyUITextureApplyHandler)
        self.assertEqual(processing_job.apply_binding.target.texture_targets, ())

    async def test_create_jobs_captures_project_and_edit_target(self) -> None:
        """Jobs retain the project and edit target active at submission time."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(
            api={"1": {"inputs": {"strength": 0.5}}},
            inputs=[_workflow_input("1.inputs.strength", ConstantResolver(0.5), native_type=float)],
            output_specs=[_texture_output("99")],
        )
        material = _make_material("/World/Looks/Wall")

        # Act
        with (
            mock.patch(
                "lightspeed.trex.comfyui.core.core.get_context",
                return_value=_make_context("/projects/scene.usda", "/projects/mod.usda"),
            ),
            mock.patch.object(
                core,
                "_capture_texture_targets",
                return_value=(("99", "/World/Looks/Shader.inputs:diffuse_texture"),),
            ),
        ):
            graph = _build_texture_graphs(
                core, [(material, ["/World/Mesh"])], "/projects/scene.usda", "/projects/mod.usda"
            )[0]

        # Assert
        generation_job, terminal_job = graph.jobs
        target = terminal_job.apply_binding.target
        self.assertEqual(target.project_path, "/projects/scene.usda")
        self.assertEqual(target.edit_target_layer, "/projects/mod.usda")
        self.assertEqual(
            dict(target.texture_targets),
            {"99": "/World/Looks/Shader.inputs:diffuse_texture"},
        )
        request = _get_workflow_request(graph, generation_job)
        self.assertIn("/assets/ingested/comfyui/", request.output_url.replace("\\", "/"))

    async def test_submission_target_captures_live_anonymous_layers(self) -> None:
        """Submission captures the live layer identities without requiring a save operation."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow()
        context = _make_context("anon:project", "anon:edit-target")
        context.get_stage.return_value.GetRootLayer.return_value.anonymous = True
        context.get_stage.return_value.GetEditTarget.return_value.GetLayer.return_value.anonymous = True
        context.get_stage.return_value.HasLocalLayer.return_value = False

        # Act
        with mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=context):
            stage, stage_identifier, edit_target_identifier = core._get_submission_target()

        # Assert
        self.assertIs(stage, context.get_stage.return_value)
        self.assertEqual(stage_identifier, "anon:project")
        self.assertEqual(edit_target_identifier, "anon:edit-target")

    async def test_create_jobs_preserves_json_value_types(self) -> None:
        """Resolved booleans, numbers, paths, and nulls retain their JSON meaning."""
        # Arrange
        core = ComfyUICore("texturecraft")
        readable_path = pathlib.Path(__file__)
        core._workflow = Workflow(
            api={"1": {"inputs": {"strength": 0.5, "enabled": True, "path": "", "optional": "x"}}},
            inputs=[
                _workflow_input("1.inputs.strength", ConstantResolver(0.75), native_type=float),
                _workflow_input("1.inputs.enabled", ConstantResolver(False), native_type=bool),
                _workflow_input("1.inputs.path", ConstantResolver(readable_path), native_type=pathlib.Path),
                _workflow_input("1.inputs.optional", ConstantResolver(None)),
            ],
            output_specs=[_texture_output("99")],
        )

        # Act
        with (
            mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=_make_context()),
            mock.patch.object(core, "_capture_texture_targets", return_value=(("99", "/Shader.inputs:albedo"),)),
        ):
            graph = _build_texture_graphs(core, [(_make_material("/World/Looks/Wall"), ["/World/Mesh"])])[0]

        # Assert
        job = graph.jobs[0]
        request = _get_workflow_request(graph, job)
        self.assertEqual(
            request.prompt["1"]["inputs"],
            {"strength": 0.75, "enabled": False, "path": readable_path.as_posix(), "optional": None},
        )

    async def test_create_jobs_rejects_empty_file_path_constant_before_submission(self) -> None:
        """An empty file Constant is invalid workflow configuration, not a queued skipped material."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(
            api={"1": {"inputs": {"path": "workflow-example.png"}}},
            inputs=[
                _workflow_input(
                    "1.inputs.path",
                    ConstantResolver(pathlib.Path(), value_type=pathlib.Path),
                    native_type=pathlib.Path,
                )
            ],
        )

        # Act
        with mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=_make_context()):
            with self.assertRaisesRegex(ResolverConfigurationError, "Select a valid file"):
                _build_texture_graphs(core, [(_make_material("/World/Looks/Wall"), ["/World/Mesh"])])

    async def test_create_jobs_skips_non_finite_json_values(self) -> None:
        """NaN and infinity cannot enter a JSON prompt payload."""
        # Arrange
        core = ComfyUICore("texturecraft")
        non_finite_values = (float("nan"), float("inf"), float("-inf"))

        for value in non_finite_values:
            with self.subTest(value=value):
                core._workflow = Workflow(
                    api={"1": {"inputs": {"strength": 0.5}}},
                    inputs=[_workflow_input("1.inputs.strength", ConstantResolver(value), native_type=float)],
                )

                # Act
                with mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=_make_context()):
                    graph = _build_texture_graphs(core, [(_make_material("/World/Looks/Wall"), ["/World/Mesh"])])[0]

                # Assert
                job = graph.jobs[0]
                self.assertEqual(
                    job.skip_reason,
                    "strength has a value that this workflow cannot use. Choose a different value and try again.",
                )

    async def test_get_material_candidates_expands_parent_and_deduplicates_subset_owners(self) -> None:
        """A parent selection yields one shared material with each mesh owner exactly once."""
        # Arrange
        core = ComfyUICore("texturecraft")
        material = _make_material("/Asset/Looks/Shared")
        material.GetPrim.return_value.IsValid.return_value = True
        parent = _make_prim("/Asset")
        parent.IsA.return_value = False
        first_mesh = _make_prim("/Asset/First")
        first_mesh.IsA.side_effect = lambda schema: schema is UsdGeom.Mesh
        subset = _make_prim("/Asset/First/Subset")
        subset.IsA.side_effect = lambda schema: schema is UsdGeom.Subset
        subset.GetParent.return_value = first_mesh
        second_mesh = _make_prim("/Asset/Second")
        second_mesh.IsA.side_effect = lambda schema: schema is UsdGeom.Mesh
        stage = mock.MagicMock()
        stage.GetPrimAtPath.return_value = parent

        with (
            mock.patch(
                "lightspeed.trex.comfyui.core.core.Usd.PrimRange",
                return_value=[first_mesh, subset, second_mesh],
            ),
            mock.patch("lightspeed.trex.comfyui.core.core.get_bound_material", return_value=material),
        ):
            # Act
            candidates = core._get_material_candidates(stage, ("/Asset",))

        # Assert
        self.assertEqual(
            candidates,
            [
                core_module._MaterialCandidate(
                    material, dict.fromkeys(("/Asset/First", "/Asset/Second")), {"/Asset": None}
                )
            ],
        )

    async def test_get_mesh_candidates_selected_keeps_only_the_reference_of_the_picked_prim(self) -> None:
        """Selected keeps the reference that composes the picked prim, and rejects a prim under none."""
        core = ComfyUICore("texturecraft")
        stage = mock.MagicMock()
        owner_prim = _make_prim("/World/Asset")
        first_layer = mock.MagicMock(identifier="/project/layers/first.usda")
        last_layer = mock.MagicMock(identifier="/project/layers/last.usda")
        references = [(Sdf.Reference("../models/first.glb"), first_layer), (Sdf.Reference("./last.glb"), last_layer)]
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    SelectedMeshResolver(
                        context_name="texturecraft", reference_selection=MeshReferenceSelection.SELECTED
                    ),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ]
        )
        selected = (owner_prim, references[1][0], last_layer)

        with (
            mock.patch.object(
                core_module.AssetReplacementsValidators, "get_prim_references", return_value=(owner_prim, references)
            ),
            mock.patch.object(Sdf, "ComputeAssetPathRelativeToLayer", return_value="/project/models/last.glb"),
            mock.patch.object(SelectedMeshResolver, "select_references", return_value=(selected,)) as select,
        ):
            # Act
            candidates = core._get_mesh_candidates(stage, ["/World/Asset/Cube"], workflow)

        # Assert
        self.assertEqual(select.call_args.args[1], MeshReferenceSelection.SELECTED)
        self.assertIs(select.call_args.args[2], stage.GetPrimAtPath.return_value)
        self.assertEqual([candidate.source_path for candidate in candidates], ["/project/models/last.glb"])
        self.assertEqual(candidates[0].owners[0].source_reference, references[1][0])
        self.assertEqual(candidates[0].owners[0].source_layer_identifier, last_layer.identifier)

        with (
            mock.patch.object(
                core_module.AssetReplacementsValidators, "get_prim_references", return_value=(owner_prim, references)
            ),
            mock.patch.object(SelectedMeshResolver, "select_references", return_value=()),
            self.assertRaisesRegex(ResolverValueError, "not under one reference"),
        ):
            core._get_mesh_candidates(stage, ["/World/Asset"], workflow)

    async def test_get_mesh_candidates_all_groups_owners_by_normalized_source_in_first_seen_order(self) -> None:
        """All groups relative references by normalized source while it keeps composed source order."""
        for resolver_type, selected_paths in (
            (SelectedMeshResolver, ["/World/A", "/World/B"]),
            (AllStageMeshesResolver, []),
        ):
            with self.subTest(resolver=resolver_type.__name__):
                # Arrange
                core = ComfyUICore("texturecraft")
                stage = mock.MagicMock()
                workflow = Workflow(
                    inputs=[
                        _workflow_input(
                            "1.inputs.model",
                            resolver_type(context_name="texturecraft", reference_selection=MeshReferenceSelection.ALL),
                            native_type=pathlib.Path,
                            remix_type=RemixType.MESH_FILE_PATH,
                        )
                    ]
                )
                shared_from_a = Sdf.Reference("../models/shared.glb")
                unique_from_a = Sdf.Reference("../models/unique.glb")
                shared_from_b = Sdf.Reference("./shared.glb")
                layer_a = mock.MagicMock()
                layer_a.identifier = "/project/scenes/a.usda"
                layer_b = mock.MagicMock()
                layer_b.identifier = "/project/models/b.usda"
                references_by_path = {
                    "/World/A": (
                        _make_prim("/World/A"),
                        [(shared_from_a, layer_a), (unique_from_a, layer_a)],
                    ),
                    "/World/B": (
                        _make_prim("/World/B"),
                        [(shared_from_b, layer_b)],
                    ),
                }
                normalized_sources = {
                    "../models/shared.glb": "omniverse://server/project/models/shared.glb",
                    "../models/unique.glb": "omniverse://server/project/models/unique.glb",
                    "./shared.glb": "omniverse://server/project/models/shared.glb",
                }

                with (
                    mock.patch.object(
                        AllStageMeshesResolver, "iter_stage_prim_paths", return_value=iter(("/World/A", "/World/B"))
                    ),
                    mock.patch.object(
                        core_module.AssetReplacementsValidators,
                        "get_prim_references",
                        side_effect=lambda prim_path, _context_name, references=references_by_path, **_: references[
                            prim_path
                        ],
                    ),
                    mock.patch.object(
                        Sdf,
                        "ComputeAssetPathRelativeToLayer",
                        side_effect=lambda _layer, path, sources=normalized_sources: sources[path],
                    ),
                ):
                    # Act
                    candidates = core._get_mesh_candidates(
                        stage,
                        selected_paths,
                        workflow,
                    )

                # Assert
                self.assertEqual(
                    [candidate.source_path for candidate in candidates],
                    [
                        "omniverse://server/project/models/shared.glb",
                        "omniverse://server/project/models/unique.glb",
                    ],
                )
                self.assertEqual(
                    [owner.owner_prim_path for owner in candidates[0].owners],
                    ["/World/A", "/World/B"],
                )
                self.assertEqual(
                    [owner.source_reference for owner in candidates[0].owners],
                    [shared_from_a, shared_from_b],
                )
                self.assertEqual(
                    [owner.owner_prim_path for owner in candidates[1].owners],
                    ["/World/A"],
                )

    async def test_get_mesh_candidates_caches_child_scans_but_resolves_each_selected_prim(self) -> None:
        """Each discovery scans a shared owner's children once and preserves each selected prim's inputs."""
        core = ComfyUICore("texturecraft")
        stage = Usd.Stage.CreateInMemory()
        owner = stage.DefinePrim("/World/Asset")
        child = stage.DefinePrim("/World/Asset/ref_added")
        selected_paths = ["/World/Asset/A", "/World/Asset/B"]
        for path in selected_paths:
            stage.DefinePrim(path)
        layer = stage.GetRootLayer()
        reference = Sdf.Reference("/models/source.usda")
        added_reference = Sdf.Reference("/models/added.usda")
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    AllStageMeshesResolver(context_name="texturecraft", reference_selection=MeshReferenceSelection.ALL),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ]
        )
        with (
            mock.patch.object(
                AllStageMeshesResolver, "iter_stage_prim_paths", side_effect=lambda *args: iter(selected_paths)
            ),
            mock.patch.object(core, "_get_reference_owner", return_value=(owner, [(reference, layer)])),
            mock.patch.object(core_module, "is_remix_reference", side_effect=lambda prim: prim == child),
            mock.patch.object(
                core_module, "_stage_references", return_value=[(added_reference, layer)]
            ) as read_references,
            mock.patch.object(
                core,
                "_resolve_workflow_inputs",
                side_effect=lambda workflow, prim, **kwargs: ({"selected": str(prim.GetPath())}, (), None, ()),
            ),
        ):
            for pass_index in range(2):
                candidates = core._get_mesh_candidates(stage, [], workflow)
                self.assertEqual(
                    {(candidate.source_path, candidate.resolved_inputs[0]["selected"]) for candidate in candidates},
                    {
                        (source, path)
                        for source in (reference.assetPath, added_reference.assetPath)
                        for path in selected_paths
                    },
                )
                self.assertEqual(read_references.call_count, pass_index + 1)
                self.assertEqual(read_references.call_args.args[0], child)

    async def test_get_mesh_candidates_all_meshes_reads_references_once_per_prototype(self) -> None:
        """All Meshes maps an instance path to its prototype and reads that prototype's references once."""
        # Arrange
        core = ComfyUICore("texturecraft")
        prototype_path = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"
        instance_path = "/RootNode/instances/inst_0AB745B8BEE1F16B_0"
        prototype = _make_prim(prototype_path)
        stage = mock.MagicMock()
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    AllStageMeshesResolver(context_name="texturecraft", reference_selection=MeshReferenceSelection.ALL),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ]
        )
        layer = mock.MagicMock(identifier="/project/models/a.usda")
        reference = Sdf.Reference("./model.glb")

        with (
            mock.patch.object(
                AllStageMeshesResolver, "iter_stage_prim_paths", return_value=iter((instance_path, prototype_path))
            ),
            mock.patch.object(core_module, "get_prototype", return_value=prototype),
            mock.patch.object(
                core_module.AssetReplacementsValidators,
                "get_prim_references",
                return_value=(prototype, [(reference, layer)]),
            ) as get_prim_references,
            mock.patch.object(Sdf, "ComputeAssetPathRelativeToLayer", return_value="/project/models/model.glb"),
        ):
            # Act
            candidates = core._get_mesh_candidates(stage, [], workflow)

        # Assert
        self.assertEqual(
            get_prim_references.call_args_list,
            [mock.call(prototype_path, "texturecraft", stage=mock.ANY, ancestor_cache={})],
        )
        self.assertEqual(
            [
                (candidate.source_path, [owner.owner_prim_path for owner in candidate.owners])
                for candidate in candidates
            ],
            [("/project/models/model.glb", [prototype_path])],
        )

    async def test_get_reference_owner_walks_to_the_ancestor_that_introduces_stage_references(self) -> None:
        """A reference child with its own prim specs still resolves to the mesh prim and all of its references."""
        # Arrange
        core = ComfyUICore("texturecraft")
        mod_layer, capture_layer, model_layer = (
            mock.MagicMock(identifier=name) for name in ("mod.usda", "capture.usda", "5090.usda")
        )
        stage = mock.MagicMock()
        stage.GetLayerStack.return_value = [mod_layer, capture_layer]
        mesh = _make_prim("/RootNode/meshes/mesh_9858949B5B49CCDC")
        world = _make_prim("/RootNode/meshes/mesh_9858949B5B49CCDC/XForms/World")
        child = _make_prim("/RootNode/meshes/mesh_9858949B5B49CCDC/XForms/World/blades_004")
        child.GetParent.return_value = world
        world.GetParent.return_value = mesh
        for prim in (child, world, mesh):
            prim.IsPseudoRoot.return_value = False
        stage.GetPrimAtPath.return_value = child
        mesh_references = [
            (Sdf.Reference("./mesh_9858949B5B49CCDC.usda"), capture_layer),
            (Sdf.Reference("./5090.usda"), mod_layer),
        ]
        composed = {
            # The child's only reference comes from inside the referenced model; it is not a stage reference.
            child: [(Sdf.Reference("./nested.usda"), model_layer)],
            world: [],
            mesh: mesh_references,
        }
        cache = {}

        with (
            mock.patch.object(core_module, "get_composed_references_from_prim", side_effect=composed.get),
            mock.patch.object(core_module.AssetReplacementsValidators, "get_prim_references") as fallback,
        ):
            # Act
            owner, references = core._get_reference_owner(stage, str(child.GetPath()), cache)

        # Assert
        self.assertIs(owner, mesh)
        self.assertEqual(references, mesh_references)
        self.assertEqual(set(cache), {child.GetPath(), world.GetPath(), mesh.GetPath()})
        fallback.assert_not_called()

    async def test_capture_mesh_owners_deduplicates_references_and_ignores_invalid_prims(self) -> None:
        """Owner capture preserves unique references and valid empty destinations."""
        # Arrange
        core = ComfyUICore("texturecraft")
        owner = _make_prim("/World/Owner")
        layer = mock.MagicMock(identifier="/project/mod.usda")
        reference = Sdf.Reference("model.usd")
        context = _make_context()
        context.get_stage.return_value.GetPrimAtPath.side_effect = lambda path: mock.Mock(
            IsValid=lambda: path == "/World/Empty"
        )
        with (
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(
                core_module.AssetReplacementsValidators,
                "get_prim_references",
                side_effect=[(owner, [(reference, layer)]), (owner, [(reference, layer)]), (None, []), (None, [])],
            ),
        ):
            # Act
            owners = core._capture_mesh_owners(
                ["/World/Owner/A", "/World/Owner/B", "/World/Empty", "/World/Invalid"],
                MeshReferenceSelection.ALL,
                include_missing=True,
            )

        # Assert
        self.assertEqual(
            owners,
            (
                ReferenceTarget("/World/Owner", reference, "/project/mod.usda"),
                ReferenceTarget("/World/Empty", None, None),
            ),
        )

    async def test_replace_mesh_graph_skips_texture_targets_inside_the_replaced_reference(self) -> None:
        """A material composed by the replaced source model is not a texture target; a capture material is."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(
            output_specs=[
                _mesh_output("99", apply_behavior=OutputApplyBehavior.REPLACE),
                _texture_output("7", "emissive_mask"),
            ]
        )
        owner = "/RootNode/meshes/mesh_A/ref_1"
        inside = _make_material(f"{owner}/XForms/World/Looks/M_Lens")
        outside = _make_material("/RootNode/Looks/mat_B")
        owners = (ReferenceTarget(owner, Sdf.Reference("model.usd"), "/project/mod.usda"),)
        candidates = [core_module._GraphCandidate(None, _make_prim(owner), [owner], owners)]

        with (
            mock.patch.object(core_module, "get_context", return_value=_make_context()),
            mock.patch.object(
                core,
                "_get_material_candidates",
                return_value=[core_module._MaterialCandidate(inside), core_module._MaterialCandidate(outside)],
            ),
            mock.patch.object(core, "_capture_texture_targets", return_value=()) as capture,
            mock.patch.object(core_module, "add_asset_optimization_jobs"),
            mock.patch.object(core, "_resolve_workflow_inputs", return_value=({}, (), None, False)),
        ):
            # Act
            core._create_job_graphs_for_candidates(
                candidates,
                core._workflow,
                core._workflow.output_specs[0],
                "/project/project.usda",
                "/project/mod.usda",
                ("http", "127.0.0.1", 8188),
                core._client_id,
                core.settings.job_timeout,
                stage=mock.MagicMock(),
            )

        # Assert
        capture.assert_called_once_with([outside], core._workflow)

    async def test_get_input_options_reports_mesh_scope_and_replace_constraint(self) -> None:
        """Texture options require the matching mesh scope, and Replace excludes a Constant mesh."""
        # Arrange
        core = ComfyUICore("texturecraft")
        mesh_port_id = "1.inputs.model"
        texture_port_id = "2.inputs.image"
        workflow_inputs = [
            _workflow_input(
                mesh_port_id, SelectedMeshResolver(), native_type=pathlib.Path, remix_type=RemixType.MESH_FILE_PATH
            ),
            _workflow_input(
                texture_port_id,
                SelectedTextureResolver(),
                native_type=pathlib.Path,
                remix_type=RemixType.TEXTURE_FILE_PATH,
            ),
        ]
        for apply_behavior in (OutputApplyBehavior.REPLACE, OutputApplyBehavior.APPEND):
            with self.subTest(apply_behavior=apply_behavior):
                workflow = Workflow(
                    inputs=workflow_inputs, output_specs=[_mesh_output("99", apply_behavior=apply_behavior)]
                )

                # Act
                options = core.get_input_options(workflow)

                # Assert
                mesh_options = options[mesh_port_id]
                texture_options = options[texture_port_id]
                self.assertEqual(
                    [(option.resolver_type, option.requires) for option in mesh_options],
                    [(SelectedMeshResolver, {}), (AllStageMeshesResolver, {}), (ConstantResolver, {})],
                )
                self.assertEqual(
                    [(option.resolver_type, option.requires) for option in texture_options],
                    [
                        (SelectedTextureResolver, {mesh_port_id: ("Selected Mesh",)}),
                        (AllStageTexturesResolver, {mesh_port_id: ("All Meshes",)}),
                        (ConstantResolver, {mesh_port_id: ("Constant",)}),
                    ],
                )
                for selected, all_stage, constant in (mesh_options, texture_options):
                    self.assertIsNone(selected.unavailable_reason)
                    self.assertIsNone(all_stage.unavailable_reason)
                    if apply_behavior is OutputApplyBehavior.REPLACE:
                        self.assertRegex(constant.unavailable_reason or "", "Replace")
                    else:
                        self.assertIsNone(constant.unavailable_reason)

    async def test_create_job_graphs_rejects_replace_without_mesh_input(self) -> None:
        """Replace requires a mesh input before graph preparation starts."""
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(output_specs=[_mesh_output("99", apply_behavior=OutputApplyBehavior.REPLACE)])

        with self.assertRaisesRegex(RuntimeError, "Replace needs a mesh input"):
            await core._create_job_graphs(["/World/Asset"])

    async def test_create_job_graphs_rejects_replace_with_constant_mesh_input(self) -> None:
        """Replace requires a mesh input that reads stage references, not a fixed file."""
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    ConstantResolver(pathlib.Path(__file__)),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ],
            output_specs=[_mesh_output("99", apply_behavior=OutputApplyBehavior.REPLACE)],
        )

        with self.assertRaisesRegex(RuntimeError, r"1\.inputs\.model.*Replace"):
            await core._create_job_graphs(["/World/Asset"])

    async def test_get_mesh_candidates_rejects_more_than_one_mesh_input(self) -> None:
        """Asset preparation rejects workflows that bind more than one source mesh."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    SelectedMeshResolver(context_name="texturecraft"),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                ),
                _workflow_input(
                    "2.inputs.model",
                    SelectedMeshResolver(context_name="texturecraft"),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                ),
            ]
        )

        # Act
        with self.assertRaisesRegex(ResolverConfigurationError, "at most one mesh input"):
            core._get_mesh_candidates(
                mock.MagicMock(),
                ["/World/Asset"],
                workflow,
            )

    async def test_get_mesh_candidates_stops_reference_discovery_when_cancelled(self) -> None:
        """Cancellation stops selected-mesh discovery before the next prim's references are read."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.model",
                    SelectedMeshResolver(context_name="texturecraft", reference_selection=MeshReferenceSelection.ALL),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                )
            ]
        )
        cancelled = iter((False, True))
        with mock.patch.object(
            core_module.AssetReplacementsValidators, "get_prim_references", return_value=(_make_prim("/World/A"), [])
        ) as get_references:
            # Act
            candidates = core._get_mesh_candidates(
                mock.MagicMock(), ["/World/A", "/World/B", "/World/C"], workflow, is_cancelled=lambda: next(cancelled)
            )

        # Assert
        self.assertEqual(candidates, [])
        get_references.assert_called_once_with("/World/A", "texturecraft", stage=mock.ANY, ancestor_cache={})

    async def test_capture_texture_targets_rejects_inconsistent_texture_maps(self) -> None:
        """A missing shader-input mapping is reported as an unsupported workflow output."""
        # Arrange
        core = ComfyUICore("texturecraft")
        workflow = Workflow(output_specs=[_texture_output("99")])
        material = _make_material("/World/Looks/Wall")

        with mock.patch.dict("lightspeed.trex.comfyui.core.core.TEXTURE_TYPE_INPUT_MAP", {}, clear=True):
            # Act
            with self.assertRaisesRegex(ValueError, "unsupported texture type: albedo"):
                core._capture_texture_targets([material], workflow)

    async def test_stage_prim_paths_collects_meshes_subsets_and_materials(self) -> None:
        """Stage-expanding submissions seed candidates from every mesh, subset, and material prim."""
        # Arrange
        mesh = _make_prim("/World/Mesh")
        mesh.IsA.side_effect = lambda schema: schema is UsdGeom.Mesh
        subset = _make_prim("/World/Mesh/Subset")
        subset.IsA.side_effect = lambda schema: schema is UsdGeom.Subset
        material = _make_prim("/World/Looks/Material")
        material.IsA.side_effect = lambda schema: schema is UsdShade.Material
        camera = _make_prim("/World/Camera")
        camera.IsA.return_value = False
        stage = mock.MagicMock()

        # Act
        with mock.patch(
            "lightspeed.trex.comfyui.core.resolvers.textures.all_stage.Usd.PrimRange.Stage",
            return_value=[mesh, subset, material, camera],
        ):
            paths = list(AllStageTexturesResolver(context_name="texturecraft").iter_stage_prim_paths(stage))

        # Assert
        self.assertEqual(paths, ["/World/Mesh", "/World/Mesh/Subset", "/World/Looks/Material"])

    async def test_create_job_graphs_uses_texture_outputs_when_workflow_type_names_an_asset(self) -> None:
        """Texture outputs select the texture lane even when picker metadata names an asset workflow."""
        # Arrange
        core = ComfyUICore("texturecraft")
        resolver = AllStageTexturesResolver(context_name="texturecraft")
        core._workflow = Workflow(
            name="Upscale",
            workflow_type=WorkflowType.ASSET_GENERATION,
            inputs=[
                _workflow_input(
                    "node.inputs.image",
                    resolver,
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                )
            ],
            output_specs=[_texture_output("99")],
        )
        graph = mock.MagicMock()
        context = _make_context()
        stage = context.get_stage.return_value
        context.get_selection.return_value.get_selected_prim_paths.return_value = ["/World/Selected"]
        workflow = core._workflow
        run_worker = mock.AsyncMock(side_effect=lambda worker, **_kwargs: worker(mock.MagicMock()))

        with (
            mock.patch.object(core, "_get_submission_target", return_value=(stage, "/root.usda", "/edit.usda")),
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "run_worker_with_latest_progress", run_worker),
            mock.patch.object(
                core, "_stage_expansion_prim_paths", return_value=["/World/A", "/World/B"]
            ) as stage_paths,
            mock.patch.object(
                core,
                "_get_material_candidates",
                return_value=[core_module._MaterialCandidate(_make_material("/World/Looks/Material"))],
            ) as material_candidates,
            mock.patch.object(core, "_create_job_graphs_for_candidates", return_value=[graph]) as create_graphs,
        ):
            # Act
            graphs = await core._create_job_graphs()

        # Assert
        stage_paths.assert_called_once_with(
            stage,
            (mock.ANY,),
            report=mock.ANY,
            is_cancelled=None,
        )
        material_candidates.assert_called_once_with(stage, ["/World/A", "/World/B"])
        create_graphs.assert_called_once()
        self.assertIsNone(create_graphs.call_args.args[2])
        workflow_snapshot = create_graphs.call_args.args[1]
        self.assertIsNot(workflow_snapshot, workflow)
        self.assertIs(workflow_snapshot.workflow_type, WorkflowType.ASSET_GENERATION)
        self.assertEqual(
            [output.remix_type for output in workflow_snapshot.output_specs],
            [RemixType.TEXTURE_FILE_PATH],
        )
        self.assertEqual(graphs, [graph])

    async def test_all_constant_texture_inputs_ignore_selected_material_targets(self) -> None:
        """A workflow whose inputs are all Constant creates one processed, unapplied graph despite the selection."""
        for title, workflow_input in (
            (
                "constant texture",
                _workflow_input(
                    "1.inputs.image",
                    ConstantResolver(pathlib.Path(__file__)),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                ),
            ),
            ("constant prompt without texture input", _workflow_input("1.inputs.image", ConstantResolver("brick"))),
        ):
            with self.subTest(title=title):
                # Arrange
                core = ComfyUICore("texturecraft")
                core._workflow = Workflow(
                    name="Constant",
                    api={"1": {"inputs": {"image": ""}}},
                    inputs=[workflow_input],
                    output_specs=[_texture_output("99")],
                )
                context = _make_context()
                stage = context.get_stage.return_value
                context.get_selection.return_value.get_selected_prim_paths.return_value = ["/World/A", "/World/B"]
                run_worker = mock.AsyncMock(side_effect=lambda worker, **_kwargs: worker(mock.MagicMock()))

                with (
                    mock.patch.object(core, "_get_submission_target", return_value=(stage, "/root.usda", "/edit.usda")),
                    mock.patch.object(core_module, "get_context", return_value=context),
                    mock.patch.object(core_module, "run_worker_with_latest_progress", run_worker),
                    mock.patch.object(core, "_get_material_candidates") as material_candidates,
                ):
                    # Act
                    graphs = await core._create_job_graphs()

                # Assert
                material_candidates.assert_not_called()
                self.assertEqual(len(graphs), 1)
                self.assertEqual([type(job) for job in graphs[0].jobs], [ComfyUIJob, TextureOptimizationJob])
                self.assertIs(graphs[0].jobs[-1].apply_binding.handler_type, SaveTextureMetadataHandler)
                self.assertIsNone(graphs[0].jobs[-1].apply_binding.target)

    async def test_prepare_submission_rejects_texture_scope_that_does_not_follow_mesh(self) -> None:
        """A texture input must use the same scope as the mesh input."""
        for mesh_resolver, texture_resolver, required_mesh_label in (
            (ConstantResolver(pathlib.Path(__file__)), SelectedTextureResolver(), "Selected Mesh"),
            (AllStageMeshesResolver(), SelectedTextureResolver(), "Selected Mesh"),
            (SelectedMeshResolver(), AllStageTexturesResolver(), "All Meshes"),
            (SelectedMeshResolver(), ConstantResolver(pathlib.Path(__file__)), "Constant"),
        ):
            with self.subTest(mesh=mesh_resolver.label, texture=texture_resolver.label):
                # Arrange
                core = ComfyUICore("texturecraft")
                workflow = Workflow(
                    inputs=[
                        _workflow_input(
                            "1.inputs.model",
                            mesh_resolver,
                            native_type=pathlib.Path,
                            remix_type=RemixType.MESH_FILE_PATH,
                        ),
                        _workflow_input(
                            "2.inputs.image",
                            texture_resolver,
                            native_type=pathlib.Path,
                            remix_type=RemixType.TEXTURE_FILE_PATH,
                        ),
                    ],
                    output_specs=[_mesh_output("99")],
                )

                # Act / Assert
                with self.assertRaisesRegex(
                    ResolverConfigurationError, rf"2\.inputs\.image.*1\.inputs\.model.*{required_mesh_label}"
                ):
                    await core.prepare_submission(["/World/Asset"], workflow=workflow)

    async def test_get_input_options_includes_mesh_scope_for_registered_texture_subclass(self) -> None:
        """A registered subclass uses the same mesh scope as its base class."""

        # Arrange
        class CustomTextureResolver(SelectedTextureResolver):
            """Use selected textures with a distinct plugin label."""

            label = "Custom Selected Texture"

        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.image",
                    CustomTextureResolver(),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                ),
                _workflow_input(
                    "2.inputs.model",
                    SelectedMeshResolver(),
                    native_type=pathlib.Path,
                    remix_type=RemixType.MESH_FILE_PATH,
                ),
            ],
            output_specs=[_texture_output("99")],
        )

        factory = get_resolver_factory()
        factory.register_plugins([CustomTextureResolver])
        self.addCleanup(factory.unregister_plugins, [CustomTextureResolver])

        # Act
        options = ComfyUICore.get_input_options(workflow)

        # Assert
        custom = next(option for option in options["1.inputs.image"] if option.resolver_type is CustomTextureResolver)
        self.assertEqual(custom.requires, {"2.inputs.model": ("Selected Mesh",)})

    async def test_get_mesh_candidates_without_mesh_input_and_constant_inputs_returns_one_ownerless_candidate(
        self,
    ) -> None:
        """Without a mesh input, Constant inputs give one ownerless job and ignore the selection."""
        # Arrange
        core = ComfyUICore("texturecraft")
        stage = Usd.Stage.CreateInMemory()
        UsdGeom.Mesh.Define(stage, "/World/Mesh")
        workflow = Workflow(inputs=[_workflow_input("1.inputs.prompt", ConstantResolver("brick"))])

        with mock.patch.object(core, "_capture_mesh_owners") as capture_owners:
            # Act
            candidates = core._get_mesh_candidates(stage, ["/World/Mesh", "/World/Other"], workflow)

        # Assert
        self.assertEqual([(c.source_path, c.owners) for c in candidates], [(None, ())])
        capture_owners.assert_not_called()

    async def test_get_mesh_candidates_without_mesh_input_and_all_textures_seeds_every_stage_mesh(self) -> None:
        """Without a mesh input, All Textures seeds every stage mesh, not the selection."""
        # Arrange
        core = ComfyUICore("texturecraft")
        stage = Usd.Stage.CreateInMemory()
        UsdGeom.Mesh.Define(stage, "/World/Mesh")
        UsdShade.Material.Define(stage, "/World/Looks/Material")
        workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.image",
                    AllStageTexturesResolver(context_name="texturecraft"),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                )
            ]
        )
        seeds = []

        def capture_owners(prim_paths, *_args, **_kwargs):
            seeds.extend(prim_paths)
            return [ReferenceTarget(prim_paths[0], None, None)]

        with (
            mock.patch.object(core, "_capture_mesh_owners", side_effect=capture_owners),
            mock.patch.object(
                core, "_resolve_workflow_inputs", return_value=({"1.inputs.image": "a.png"}, (), None, False)
            ),
        ):
            # Act
            candidates = core._get_mesh_candidates(stage, [], workflow)

        # Assert
        self.assertEqual(seeds, ["/World/Mesh"])
        self.assertEqual(
            [[owner.owner_prim_path for owner in candidate.owners] for candidate in candidates], [["/World/Mesh"]]
        )

    async def test_constant_texture_is_auxiliary_to_selected_texture_candidate(self) -> None:
        """A Constant input does not suppress Apply when another texture getter supplies stage owners."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(
            inputs=[
                _workflow_input(
                    "1.inputs.selected",
                    SelectedTextureResolver(context_name="texturecraft"),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                ),
                _workflow_input(
                    "1.inputs.constant",
                    ConstantResolver(pathlib.Path(__file__)),
                    native_type=pathlib.Path,
                    remix_type=RemixType.TEXTURE_FILE_PATH,
                ),
            ],
            output_specs=[_texture_output("99")],
        )
        context = _make_context()
        stage = context.get_stage.return_value
        selected_paths = ["/World/Selected"]
        context.get_selection.return_value.get_selected_prim_paths.return_value = selected_paths
        material = _make_material("/World/Looks/Material")
        graph = mock.MagicMock()
        run_worker = mock.AsyncMock(side_effect=lambda worker, **_kwargs: worker(mock.MagicMock()))

        with (
            mock.patch.object(core, "_get_submission_target", return_value=(stage, "/root.usda", "/edit.usda")),
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "run_worker_with_latest_progress", run_worker),
            mock.patch.object(
                core,
                "_get_material_candidates",
                return_value=[
                    core_module._MaterialCandidate(material, {"/World/Owner": None}, dict.fromkeys(selected_paths))
                ],
            ) as material_candidates,
            mock.patch.object(core, "_create_job_graphs_for_candidates", return_value=[graph]) as create_graphs,
        ):
            # Act
            graphs = await core._create_job_graphs()

        # Assert
        material_candidates.assert_called_once_with(stage, selected_paths)
        self.assertEqual(
            create_graphs.call_args.args[0],
            [
                core_module._GraphCandidate(
                    material, material.GetPrim.return_value, ["/World/Owner"], origins=tuple(selected_paths)
                )
            ],
        )
        self.assertEqual(graphs, [graph])

    async def test_create_job_graphs_rejects_more_than_one_mesh_output(self) -> None:
        """Output routing rejects an ambiguous asset lane before stage inspection."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(output_specs=[_mesh_output("99"), _mesh_output("100")])

        # Act
        with self.assertRaisesRegex(RuntimeError, "exactly one mesh output"):
            await core._create_job_graphs()

    async def test_create_graphs_stage_expansion_resolves_each_material_once_and_filters_by_value(self) -> None:
        """Stage expansion filters the single resolved value without repeating material resolution."""
        # Arrange
        core = ComfyUICore("texturecraft")
        resolver = AllStageTexturesResolver(
            context_name="texturecraft",
            introducing_layer=IntroducingLayer.CAPTURE,
        )
        core._workflow = Workflow(
            api={"node": {"inputs": {"image": ""}}},
            inputs=[_workflow_input("node.inputs.image", resolver)],
        )
        kept_material = _make_material("/World/Looks/Kept")
        dropped_material = _make_material("/World/Looks/Dropped")

        # Act
        with (
            mock.patch("lightspeed.trex.comfyui.core.core.get_context", return_value=_make_context()),
            mock.patch.object(
                AllStageTexturesResolver,
                "__call__",
                side_effect=(pathlib.Path("/game/captured.png"), pathlib.Path("/mods/replaced.png")),
            ) as resolve,
            mock.patch(
                "lightspeed.trex.comfyui.core.resolvers.textures.all_stage.is_texture_from_capture",
                side_effect=(True, False),
            ),
            mock.patch.object(core, "_capture_texture_targets", return_value=()),
        ):
            graphs = _build_texture_graphs(core, [(kept_material, ["/World/A"]), (dropped_material, ["/World/B"])])

        # Assert
        self.assertEqual(resolve.call_count, 2)
        self.assertEqual(len(graphs), 1)
        self.assertEqual(graphs[0].jobs[0].material_path, "/World/Looks/Kept")

    async def test_stage_expansion_prim_paths_stops_streaming_when_cancelled(self) -> None:
        """Cancellation stops consuming a stage-expanding getter before more paths are collected."""
        # Arrange
        resolver = mock.create_autospec(StageExpandingResolver, instance=True)
        resolver.iter_stage_prim_paths.return_value = iter(("/World/A", "/World/B"))
        is_cancelled = mock.MagicMock(side_effect=(False, True))

        # Act
        paths = list(
            ComfyUICore._stage_expansion_prim_paths(
                mock.MagicMock(),
                (resolver,),
                is_cancelled=is_cancelled,
            )
        )

        # Assert
        self.assertEqual(paths, ["/World/A"])

    async def test_capture_texture_targets_requires_exactly_one_valid_input_per_output(self) -> None:
        """Every workflow output captures one stable shader input or skips the material."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(output_specs=[_texture_output("99")])
        material = _make_material("/World/Looks/Wall")
        replacements_core = mock.MagicMock()
        cases = (
            ([], "This material does not have a replaceable albedo texture."),
            (
                ["/ShaderA.inputs:diffuse_texture", "/ShaderB.inputs:diffuse_texture"],
                "This material has more than one albedo texture, so RTX Remix cannot choose which one to replace.",
            ),
        )

        for valid_inputs, message in cases:
            with self.subTest(valid_inputs=valid_inputs):
                replacements_core.get_valid_texture_inputs.return_value = valid_inputs
                with (
                    mock.patch.object(core, "_get_surface_shader_paths", return_value=["/ShaderA", "/ShaderB"]),
                    mock.patch(
                        "lightspeed.trex.comfyui.core.core.MaterialReplacementsCore",
                        return_value=replacements_core,
                    ),
                ):
                    # Act
                    with self.assertRaises(ValueError) as error_context:
                        core._capture_texture_targets([material], core._workflow)

                # Assert
                self.assertEqual(str(error_context.exception), message)

    async def test_prepare_jobs_rejects_concurrent_preparation(self) -> None:
        """Overlapping preparation cannot race connection and graph construction."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(name="Upscale")
        graph = JobGraph(name="Upscale")
        graph.add_job(ComfyUIJob(name="Upscale"))
        connect_started = asyncio.Event()
        release_connect = asyncio.Event()

        async def connect() -> None:
            """Hold the first connection attempt until the test releases it."""
            connect_started.set()
            await release_connect.wait()
            core._state = ComfyUIState.RUNNING
            core._connected_base_url = core.base_url

        with (
            mock.patch.object(core, "connect", side_effect=connect),
            mock.patch.object(core, "_create_job_graphs", mock.AsyncMock(return_value=[graph])),
        ):
            first = asyncio.create_task(core.prepare_jobs())
            await connect_started.wait()

            # Act
            with self.assertRaises(RuntimeError) as error_context:
                await core.prepare_jobs(prim_paths=["/World/Other"])

            # Assert
            self.assertIn("already in progress", str(error_context.exception))
            release_connect.set()
            await first

    async def test_failed_preparation_releases_concurrency_guard(self) -> None:
        """Failed preparation can be retried."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._workflow = Workflow(name="Upscale")

        # Act
        with mock.patch.object(core, "connect", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError) as error_context:
                await core.prepare_jobs()

        # Assert
        self.assertEqual(str(error_context.exception), "offline")
        self.assertIsNone(core._active_operation)

    async def test_fetch_available_workflows_publishes_typed_catalog(self) -> None:
        """A successful refresh caches and publishes the typed workflow catalog."""
        # Arrange
        core = ComfyUICore("texturecraft")
        expected = [Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")]
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_list = mock.AsyncMock(return_value=expected)
        api.get_workflow_types = mock.AsyncMock(return_value=[])
        observed = []
        subscription = subscribe_comfyui_event(
            "texturecraft",
            lambda event: (
                observed.append(event.data["workflows"])
                if event.event_type == ComfyUIEventType.WORKFLOWS_LOADED
                else None
            ),
        )

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            result = await core.fetch_available_workflows()

        # Assert
        self.assertEqual(result, expected)
        self.assertEqual(core.available_workflows, expected)
        self.assertEqual(observed, [expected])
        self.assertIsNotNone(subscription)

    async def test_workflow_type_categories_falls_back_to_mirror_when_unpublished(self) -> None:
        """A fresh core with no discovery falls back to the local vocabulary mirror."""
        # Arrange
        core = ComfyUICore("texturecraft")

        # Act
        categories = core.workflow_type_categories

        # Assert
        expected = [
            WorkflowTypeCategory(
                name=category_name,
                types=tuple(WorkflowTypeOption(workflow_type) for workflow_type in workflow_types),
            )
            for category_name, workflow_types in WORKFLOW_TYPES_BY_CATEGORY.items()
        ]
        self.assertEqual(categories, expected)

    async def test_workflow_type_categories_returns_published_categories_after_fetch(self) -> None:
        """The property returns the server vocabulary once discovery has published it."""
        # Arrange
        core = ComfyUICore("texturecraft")
        expected = [WorkflowTypeCategory(name="Other", types=(WorkflowTypeOption(WorkflowType.OTHER, "Misc."),))]
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_list = mock.AsyncMock(return_value=[])
        api.get_workflow_types = mock.AsyncMock(return_value=expected)

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            await core.fetch_available_workflows()

        # Assert
        self.assertEqual(core.workflow_type_categories, expected)

    async def test_fetch_available_workflows_tolerates_type_request_failure(self) -> None:
        """A server without the types endpoint still connects and keeps its workflow catalog."""
        # Arrange
        core = ComfyUICore("texturecraft")
        expected = [Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")]
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_list = mock.AsyncMock(return_value=expected)
        api.get_workflow_types = mock.AsyncMock(side_effect=RuntimeError("workflows/types not found"))

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            result = await core.fetch_available_workflows()

        # Assert
        mirror = [
            WorkflowTypeCategory(
                name=category_name,
                types=tuple(WorkflowTypeOption(workflow_type) for workflow_type in workflow_types),
            )
            for category_name, workflow_types in WORKFLOW_TYPES_BY_CATEGORY.items()
        ]
        self.assertEqual(result, expected)
        self.assertEqual(core.available_workflows, expected)
        self.assertEqual(core.workflow_type_categories, mirror)

    async def test_fetch_available_workflows_publishes_after_categories_are_stored(self) -> None:
        """A subscriber handling WORKFLOWS_LOADED sees the server categories, not the mirror."""
        # Arrange
        core = ComfyUICore("texturecraft")
        expected_workflows = [
            Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
        ]
        expected_categories = [
            WorkflowTypeCategory(name="Other", types=(WorkflowTypeOption(WorkflowType.OTHER, "Misc."),))
        ]
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_list = mock.AsyncMock(return_value=expected_workflows)
        api.get_workflow_types = mock.AsyncMock(return_value=expected_categories)
        observed = []
        subscription = subscribe_comfyui_event(
            "texturecraft",
            lambda event: (
                observed.append(core.workflow_type_categories)
                if event.event_type == ComfyUIEventType.WORKFLOWS_LOADED
                else None
            ),
        )

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            await core.fetch_available_workflows()

        # Assert
        self.assertEqual(observed, [expected_categories])
        self.assertIsNotNone(subscription)

    async def test_load_workflow_uses_canonical_api_full_pair(self) -> None:
        """Workflow loading requires both canonical server representations."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_data = mock.AsyncMock(return_value=get_test_workflow_pair())

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            await core.load_workflow(
                Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
            )

        # Assert
        api.get_workflow_data.assert_awaited_once_with(WorkflowSourceType.USER, "Material")
        self.assertEqual(core.workflow.name, "Material")
        self.assertIs(core.workflow.source_type, WorkflowSourceType.USER)
        self.assertIs(core.workflow.category, WorkflowCategory.API)

    async def test_load_workflow_preserves_catalog_metadata(self) -> None:
        """A loaded workflow keeps the catalog entry's display metadata."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_data = mock.AsyncMock(return_value=get_test_workflow_pair())
        catalog_workflow = Workflow(
            category=WorkflowCategory.API,
            source_type=WorkflowSourceType.USER,
            name="material",
            display_name="Material Generation",
            description="Generates a PBR material.",
            workflow_type=WorkflowType.MATERIAL_GENERATION,
        )

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            await core.load_workflow(catalog_workflow)

        # Assert
        self.assertIsNot(core.workflow, catalog_workflow)
        self.assertEqual(core.workflow.display_name, "Material Generation")
        self.assertEqual(core.workflow.description, "Generates a PBR material.")
        self.assertIs(core.workflow.workflow_type, WorkflowType.MATERIAL_GENERATION)
        self.assertIs(core.workflow.source_type, WorkflowSourceType.USER)
        self.assertIs(core.workflow.category, WorkflowCategory.API)

    async def test_load_workflow_failure_hides_server_details_from_status(self) -> None:
        """A workflow format failure exposes recovery guidance while retaining the technical exception."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_data = mock.AsyncMock(side_effect=ValueError("invalid node 143 metadata"))

        # Act
        with (
            mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api),
            self.assertRaises(ValueError) as error_context,
        ):
            await core.load_workflow(
                Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
            )

        # Assert
        self.assertEqual(str(error_context.exception), "invalid node 143 metadata")
        self.assertEqual(
            core.status_message,
            "ComfyUI returned workflow information that RTX Remix could not read. "
            "Update the RTX Remix ComfyUI nodes and try again.",
        )

    async def test_load_workflow_rejects_mistyped_active_preset_with_status(self) -> None:
        """A mistyped active preset clears the workflow and exposes recovery guidance."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._state = ComfyUIState.RUNNING
        api_workflow, full_workflow = get_test_workflow_pair()
        full_workflow["extra"]["rtx-remix"]["presets"]["Strong"]["inputs"]["10.strength"]["value"] = "strong"
        api = mock.MagicMock(base_url=core.base_url)
        api.get_workflow_data = mock.AsyncMock(return_value=(api_workflow, full_workflow))

        # Act
        with (
            mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api),
            self.assertRaises(TypeError) as error_context,
        ):
            await core.load_workflow(
                Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
            )

        # Assert
        self.assertEqual(str(error_context.exception), "Workflow value must be float")
        self.assertIsNone(core.workflow)
        self.assertIs(core.state, ComfyUIState.RUNNING)
        self.assertEqual(
            core.status_message,
            "ComfyUI returned workflow information that RTX Remix could not read. "
            "Update the RTX Remix ComfyUI nodes and try again.",
        )

    async def test_set_workflow_during_load_preserves_external_workflow(self) -> None:
        """An explicit workflow selection invalidates an older in-flight load."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        request_started = asyncio.Event()
        release_request = asyncio.Event()

        async def get_workflow_data(*_args):
            """Hold workflow loading until the test changes the selection.

            Args:
                *_args: Workflow lookup arguments ignored by the controlled response.

            Returns:
                Fresh API and full workflow fixtures after the request is released.
            """
            request_started.set()
            await release_request.wait()
            return get_test_workflow_pair()

        api.get_workflow_data = mock.AsyncMock(side_effect=get_workflow_data)
        restored = Workflow(name="Restored")

        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            load_task = asyncio.create_task(
                core.load_workflow(
                    Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
                )
            )
            await request_started.wait()

            # Act
            core.set_workflow(restored)
            release_request.set()
            await load_task

        # Assert
        self.assertIs(core.workflow, restored)

    async def test_cancelled_workflow_load_restores_user_facing_state(self) -> None:
        """Cancellation rolls back the current workflow before propagating."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._state = ComfyUIState.RUNNING
        api = mock.MagicMock(base_url=core.base_url)
        request_started = asyncio.Event()

        async def get_workflow_data(*_args):
            request_started.set()
            await asyncio.Event().wait()

        api.get_workflow_data = mock.AsyncMock(side_effect=get_workflow_data)
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            load_task = asyncio.create_task(
                core.load_workflow(
                    Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
                )
            )
            await request_started.wait()

            # Act
            load_task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await load_task

        # Assert
        self.assertIsNone(core.workflow)
        self.assertIs(core.state, ComfyUIState.RUNNING)
        self.assertEqual(core.status_message, "Workflow loading was canceled. Select the workflow to try again.")

    async def test_connect_sets_current_endpoint_and_catalog(self) -> None:
        """A successful connection publishes RUNNING only for its verified endpoint."""
        # Arrange
        core = ComfyUICore("texturecraft")
        expected = [Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.RTX_REMIX, name="PBRify")]
        api = mock.MagicMock(base_url=core.base_url)
        api.ping = mock.AsyncMock(return_value={})
        api.get_workflow_list = mock.AsyncMock(return_value=expected)
        api.get_workflow_types = mock.AsyncMock(return_value=[])

        # Act
        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            await core.connect()

        # Assert
        self.assertIs(core.state, ComfyUIState.RUNNING)
        self.assertTrue(core.is_connected)
        self.assertEqual(core.available_workflows, expected)
        self.assertEqual(get_connected_endpoint("texturecraft"), ("http", "127.0.0.1", 8188))

    async def test_connect_failure_hides_network_details_from_status(self) -> None:
        """A connection failure exposes recovery guidance while retaining the technical exception."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        api.ping = mock.AsyncMock(side_effect=RuntimeError("connection refused by 10.20.30.40"))

        # Act
        with (
            mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api),
            self.assertRaises(RuntimeError) as error_context,
        ):
            await core.connect()

        # Assert
        self.assertEqual(str(error_context.exception), "connection refused by 10.20.30.40")
        self.assertIs(core.state, ComfyUIState.ERROR)
        self.assertEqual(
            core.status_message,
            "Could not connect to ComfyUI. Check the server address and that ComfyUI is running, then try again.",
        )
        self.assertEqual(core.last_connection_error, "connection refused by 10.20.30.40")

    async def test_connect_retry_clears_last_connection_error(self) -> None:
        """A new connection attempt cannot retain technical details from the previous failure."""
        # Arrange
        core = ComfyUICore("texturecraft")
        api = mock.MagicMock(base_url=core.base_url)
        api.ping = mock.AsyncMock(side_effect=RuntimeError("connection refused"))
        api.get_workflow_list = mock.AsyncMock(return_value=[])
        api.get_workflow_types = mock.AsyncMock(return_value=[])

        with mock.patch.object(ComfyUICore, "api", new_callable=mock.PropertyMock, return_value=api):
            with self.assertRaises(RuntimeError):
                await core.connect()

            self.assertEqual(core.last_connection_error, "connection refused")

            async def ping_after_failure() -> dict:
                self.assertIs(core.state, ComfyUIState.STARTING)
                self.assertEqual(core.last_connection_error, "")
                return {}

            api.ping.side_effect = ping_after_failure

            # Act
            await core.connect()

        # Assert
        self.assertIs(core.state, ComfyUIState.RUNNING)
        self.assertEqual(core.last_connection_error, "")

    async def test_shutdown_clears_connected_endpoint(self) -> None:
        """Disconnecting prevents persisted jobs from running against a stale instance."""
        # Arrange
        core = ComfyUICore("texturecraft")
        set_connected_endpoint("texturecraft", ("http", "comfy-a", 8188))

        # Act
        await core.shutdown()

        # Assert
        self.assertIsNone(get_connected_endpoint("texturecraft"))

    async def test_shared_event_isolates_observer_failures(self) -> None:
        """A broken observer cannot block later subscribers or producer state."""
        # Arrange
        core = ComfyUICore("texturecraft")
        observed = []

        def reject(_event) -> None:
            """Raise from one observer to test event isolation.

            Args:
                _event: Event payload ignored by the failing observer.

            Raises:
                KeyError: Always, to emulate a broken observer.
            """
            raise KeyError("observer failed")

        subscriptions = [
            subscribe_comfyui_event("texturecraft", reject),
            subscribe_comfyui_event("texturecraft", observed.append),
        ]

        # Act
        with mock.patch("lightspeed.trex.comfyui.core.events.carb.log_error") as log_error:
            core.set_workflow(Workflow(name="Material"))

        # Assert
        self.assertEqual(len(observed), 1)
        self.assertEqual(core.workflow.name, "Material")
        log_error.assert_called_once()
        self.assertEqual(len(subscriptions), 2)

    async def test_destroy_releases_settings_observer_without_displacing_shared_subscriber(self) -> None:
        """Core destruction releases owned settings state but not shared event subscriptions."""
        # Arrange
        settings_changed = mock.MagicMock()
        observed = mock.MagicMock()
        core = ComfyUICore("texturecraft", settings_changed_callback=settings_changed)
        subscription = subscribe_comfyui_event("texturecraft", observed)

        # Act
        core.destroy()
        observed.reset_mock()
        publish_comfyui_event("texturecraft", ComfyUIEventType.WORKFLOW_CHANGED)
        core.settings.set_host("comfy.example")

        # Assert
        observed.assert_called_once()
        settings_changed.assert_not_called()
        self.assertIsNotNone(subscription)

    async def test_destroyed_core_cannot_submit_prepared_jobs(self) -> None:
        """A stale core cannot mutate the queue after extension shutdown."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core.destroy()
        submission = ComfyUISubmission((), skip_reasons=())

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue") as get_queue:
            # Act
            with self.assertRaises(RuntimeError):
                await core.submit_prepared_submission(submission)

        # Assert
        get_queue.assert_not_called()

    async def test_destroyed_core_cannot_resolve_workflow_requests(self) -> None:
        """A stale core cannot read durable queue inputs after extension shutdown."""
        # Arrange
        core = ComfyUICore("texturecraft")
        job = ComfyUIJob(context_name="texturecraft")
        core.destroy()

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue") as get_queue:
            # Act
            with self.assertRaises(RuntimeError):
                core.get_workflow_request(job)

        # Assert
        get_queue.assert_not_called()

    async def test_destroyed_core_cannot_read_retarget_state(self) -> None:
        """A stale core cannot inspect queued retarget state after extension shutdown."""
        # Arrange
        core = ComfyUICore("texturecraft")
        job = ComfyUIJob(context_name="texturecraft")
        core.destroy()

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue") as get_queue:
            # Act
            with self.assertRaises(RuntimeError):
                core.get_retarget_state(job)

        # Assert
        get_queue.assert_not_called()

    async def test_destroyed_core_cannot_retarget_jobs(self) -> None:
        """A stale core cannot mutate a queued endpoint after extension shutdown."""
        # Arrange
        core = ComfyUICore("texturecraft")
        job = ComfyUIJob(context_name="texturecraft")
        core.destroy()

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue") as get_queue:
            # Act
            with self.assertRaises(RuntimeError):
                core.retarget_job(job, ("http", "127.0.0.1", 8188))

        # Assert
        get_queue.assert_not_called()

    async def test_submit_prepared_submission_adds_every_graph_in_one_batch(self) -> None:
        """Core submission adds the whole batch in one queue transaction and reports full success."""
        # Arrange
        core = ComfyUICore("texturecraft")
        graphs = (mock.MagicMock(), mock.MagicMock())
        submission = ComfyUISubmission(graphs, skip_reasons=())
        queue = mock.MagicMock()

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            # Act
            result = await core.submit_prepared_submission(submission)

        # Assert
        queue.submit_graphs.assert_called_once_with(graphs)
        self.assertEqual(result.submitted_count, 2)
        self.assertEqual(result.failed_count, 0)

    async def test_submit_prepared_submission_reports_all_or_nothing_on_failure(self) -> None:
        """A failed batch transaction reports every graph as not added rather than a partial count."""
        # Arrange
        core = ComfyUICore("texturecraft")
        graphs = (mock.MagicMock(), mock.MagicMock(), mock.MagicMock())
        submission = ComfyUISubmission(graphs, skip_reasons=())
        queue = mock.MagicMock()
        queue.submit_graphs.side_effect = QueueSubmissionError("duplicate")

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            # Act
            result = await core.submit_prepared_submission(submission)

        # Assert
        self.assertEqual(result.submitted_count, 0)
        self.assertEqual(result.failed_count, 3)
        self.assertIsNone(core._active_operation)

    async def test_submission_rejects_overlapping_preparation_and_submission(self) -> None:
        """Preparation and submission share one exception-safe ownership guard."""
        # Arrange
        core = ComfyUICore("texturecraft")
        graph = mock.MagicMock()
        submission = ComfyUISubmission((graph,), skip_reasons=())
        submit_started = threading.Event()
        release_submit = threading.Event()
        queue = mock.MagicMock()

        def submit_graphs(_graphs) -> list:
            """Hold the queue until the test checks the operation guard."""
            submit_started.set()
            release_submit.wait()
            return []

        queue.submit_graphs.side_effect = submit_graphs

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            active_submission = asyncio.create_task(core.submit_prepared_submission(submission))
            await asyncio.to_thread(submit_started.wait)

            # Act
            with self.assertRaisesRegex(RuntimeError, "queue submission is already in progress"):
                await core.prepare_jobs()

            # Assert
            release_submit.set()
            result = await active_submission
        self.assertEqual(result.submitted_count, 1)
        self.assertIsNone(core._active_operation)

    async def test_cancelled_submission_settles_batch_before_releasing_operation(self) -> None:
        """Cancellation waits for the atomic queue transaction before releasing submission ownership."""
        # Arrange
        core = ComfyUICore("texturecraft")
        graph = mock.MagicMock()
        submission = ComfyUISubmission((graph,), skip_reasons=())
        submit_started = threading.Event()
        release_submit = threading.Event()
        queue = mock.MagicMock()

        def submit_graphs(_graphs) -> list:
            """Hold the batch transaction until the test releases it."""
            submit_started.set()
            release_submit.wait()
            return []

        queue.submit_graphs.side_effect = submit_graphs

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            submission_task = asyncio.create_task(core.submit_prepared_submission(submission))
            await asyncio.to_thread(submit_started.wait)
            submission_task.cancel()
            await asyncio.sleep(0)

            # Act
            operation_while_settling = core._active_operation
            release_submit.set()
            with self.assertRaises(asyncio.CancelledError):
                await submission_task

        # Assert
        self.assertIs(operation_while_settling, ComfyUIOperation.QUEUE_SUBMISSION)
        queue.submit_graphs.assert_called_once_with((graph,))
        self.assertIsNone(core._active_operation)

    async def test_settings_change_invalidates_all_endpoint_owned_state(self) -> None:
        """An endpoint setting change cannot revive an earlier connection or workflow."""
        # Arrange
        core = ComfyUICore("texturecraft")
        core._state = ComfyUIState.RUNNING
        core._connected_base_url = core.base_url
        core._workflow_base_url = core.base_url
        core._workflow = Workflow(name="Material")
        core._available_workflows = [
            Workflow(category=WorkflowCategory.API, source_type=WorkflowSourceType.USER, name="Material")
        ]
        generations = (
            core._connect_generation,
            core._workflow_discovery_generation,
            core._workflow_load_generation,
        )

        # Act
        with mock.patch("lightspeed.trex.comfyui.core.core.set_connected_endpoint") as set_connected_endpoint_mock:
            core.handle_settings_changed("host", "other.example")

        # Assert
        self.assertIs(core.state, ComfyUIState.READY)
        self.assertFalse(core.is_connected)
        set_connected_endpoint_mock.assert_called_once_with("texturecraft", None)
        self.assertIsNone(core.workflow)
        self.assertEqual(core.available_workflows, [])
        self.assertEqual(
            (
                core._connect_generation,
                core._workflow_discovery_generation,
                core._workflow_load_generation,
            ),
            tuple(generation + 1 for generation in generations),
        )

    async def test_get_workflow_request_resolves_and_validates_durable_job_input(self) -> None:
        """Core owns typed workflow-request resolution from durable queue state."""
        # Arrange
        core = ComfyUICore("texturecraft")
        job = ComfyUIJob(context_name="texturecraft")
        request = ComfyUIWorkflowRequest(
            prompt={},
            input_bindings=(),
            client_id="test-client",
            timeout=1.0,
            output_url="file:///project/output",
            workflow=Workflow(name="Test"),
        )
        queue = mock.MagicMock()
        queue.resolve_job_inputs.return_value = {ComfyUIJob.WORKFLOW_REQUEST: request}

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            # Act
            resolved = core.get_workflow_request(job)

        # Assert
        self.assertIs(resolved, request)
        queue.resolve_job_inputs.assert_called_once_with(job.job_id)

    async def test_get_retarget_state_returns_queue_and_endpoint_state_for_rendering(self) -> None:
        """Core returns the domain state needed to render the Retarget action."""
        # Arrange
        core = ComfyUICore("texturecraft")
        job = ComfyUIJob(context_name="texturecraft", scheme="http", host="old.example", port=8188)
        connected = ("https", "new.example", 443)
        set_connected_endpoint("texturecraft", connected)
        queue = mock.MagicMock()
        queue.get_job_snapshot.return_value.state = JobState.QUEUED

        with mock.patch("lightspeed.trex.comfyui.core.core.get_job_queue", return_value=queue):
            # Act
            state = core.get_retarget_state(job)

        # Assert
        self.assertTrue(state.is_queued)
        self.assertEqual(state.saved_endpoint, ("http", "old.example", 8188))
        self.assertEqual(state.connected_endpoint, connected)
        self.assertTrue(state.can_retarget)

    async def test_extension_shutdown_failure_retains_state_for_retry(self) -> None:
        """Failed teardown remains owned and a later shutdown can finish it."""
        # Arrange
        first = mock.MagicMock()
        first.destroy.side_effect = [RuntimeError("destroy failed"), None]
        second = mock.MagicMock()
        extension._instances.update({"first": first, "second": second})
        extension._started = True
        registry = mock.MagicMock()
        resolver_factory = mock.MagicMock()
        event_manager = mock.MagicMock()

        with (
            mock.patch.object(extension.handlers, "unregister_plugins"),
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            core_extension = extension.ComfyUICoreExtension()

            # Act
            with self.assertRaises(RuntimeError) as error_context:
                core_extension.on_shutdown()

            retained_instances = extension._instances.copy()
            retained_started = extension._started
            core_extension.on_shutdown()

        # Assert
        self.assertEqual(str(error_context.exception), "destroy failed")
        registry.unregister_codecs.assert_not_called()
        self.assertEqual(resolver_factory.unregister_plugins.call_count, 2)
        self.assertEqual(event_manager.unregister_global_custom_event.call_count, 2)
        self.assertEqual(retained_instances, {"first": first, "second": second})
        self.assertTrue(retained_started)
        self.assertEqual(first.destroy.call_count, 2)
        self.assertEqual(second.destroy.call_count, 2)
        self.assertEqual(extension._instances, {})
        self.assertFalse(extension._started)

    async def test_extension_lifecycle_is_idempotent(self) -> None:
        """Repeated startup and shutdown retain one exact registration owner."""
        # Arrange
        registry = mock.MagicMock()
        resolver_factory = mock.MagicMock()
        event_manager = mock.MagicMock()
        core_extension = extension.ComfyUICoreExtension()

        with (
            mock.patch.object(extension.handlers, "register_plugins") as register_handlers,
            mock.patch.object(extension.handlers, "unregister_plugins") as unregister_handlers,
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            # Act
            core_extension.on_startup("lightspeed.trex.comfyui.core")
            core_extension.on_startup("lightspeed.trex.comfyui.core")
            core_extension.on_shutdown()
            core_extension.on_shutdown()

        # Assert
        register_handlers.assert_called_once_with(extension.ComfyUICoreExtension._PLUGINS)
        unregister_handlers.assert_called_once_with(extension.ComfyUICoreExtension._PLUGINS)
        self._register_commands.assert_called_once_with(extension.commands)
        self._unregister_commands.assert_called_once_with(extension.commands)
        registry.register_codecs.assert_called_once_with(extension.COMFYUI_CODECS)
        registry.unregister_codecs.assert_not_called()
        self.assertFalse(extension._started)

    async def test_extension_shutdown_keeps_codecs_until_active_comfyui_job_completes(self) -> None:
        """Queue completion can reload an active ComfyUI job after its product extension stops."""
        # Arrange
        generation_job = ComfyUIJob(name="Generate Material", context_name="texturecraft")
        workflow_request = ComfyUIWorkflowRequest(
            prompt={},
            input_bindings=(),
            client_id="",
            timeout=300.0,
            output_url=None,
            workflow=Workflow(),
        )
        graph = JobGraph(name="Material generation")
        graph.add_job(generation_job)
        graph.bind(generation_job, ComfyUIJob.WORKFLOW_REQUEST, workflow_request)
        generation_output = TextureOptimizationRequest(items=(), source_root=pathlib.Path("C:/queue"), output_url=None)
        extension._started = True
        set_connected_endpoint("texturecraft", ("http", "127.0.0.1", 8188))

        with tempfile.TemporaryDirectory(prefix="comfyui-shutdown-") as temp_dir:
            interface = QueueInterface(str(pathlib.Path(temp_dir) / "queue.sqlite"))
            interface.submit(graph)
            self.assertEqual(interface.claim_runnable_jobs(), [generation_job.job_id])
            self.assertTrue(interface.start_job(generation_job.job_id))

            with (
                mock.patch.object(extension.handlers, "unregister_plugins"),
                mock.patch.object(extension, "get_resolver_factory"),
                mock.patch.object(extension, "_get_event_manager_instance"),
            ):
                # Stop the product extension while queue-owned execution is still active.
                extension.ComfyUICoreExtension().on_shutdown()

            # Finish through the real queue persistence boundary after product shutdown.
            completed = interface.complete_job(
                generation_job.job_id,
                JobOutputs(
                    {
                        ComfyUIJob.GENERATED_TEXTURES: generation_output,
                    }
                ),
            )
            snapshot = interface.get_job_snapshot(generation_job.job_id)

        # Assert
        self.assertTrue(completed)
        self.assertEqual(snapshot.state, JobState.DONE)

    async def test_visibility_notice_from_other_stage_does_not_publish_context_event(self) -> None:
        """A context core ignores visibility notices from another USD stage."""
        # Arrange
        core = ComfyUICore("texturecraft")
        notice = mock.MagicMock()
        notice.GetChangedInfoOnlyPaths.return_value = [Sdf.Path("/World/Object.visibility")]
        notice.GetResyncedPaths.return_value = []
        context = mock.MagicMock()
        context.get_stage.return_value = mock.MagicMock()

        # Act
        with (
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "publish_comfyui_event") as publish_event,
        ):
            core._on_objects_changed(notice, mock.MagicMock())

        # Assert
        publish_event.assert_not_called()

    async def test_unrelated_stage_notice_does_not_publish_visibility_event(self) -> None:
        """Transform and prim resync notices do not wake visibility presentation."""
        # Arrange
        core = ComfyUICore("texturecraft")
        notice = mock.MagicMock()
        notice.GetChangedInfoOnlyPaths.return_value = [Sdf.Path("/World/Object.xformOp:translate")]
        notice.GetResyncedPaths.return_value = [Sdf.Path("/World/Object")]
        context = mock.MagicMock()
        stage = mock.MagicMock()
        context.get_stage.return_value = stage

        # Act
        with (
            mock.patch.object(core_module, "get_context", return_value=context),
            mock.patch.object(core_module, "publish_comfyui_event") as publish_event,
        ):
            core._on_objects_changed(notice, stage)

        # Assert
        publish_event.assert_not_called()

    async def test_extension_startup_stays_disabled_when_resolver_registration_fails(self) -> None:
        """Resolver registration failure leaves the core factory disabled and untouched downstream."""
        # Arrange
        registry = mock.MagicMock()
        resolver_factory = mock.MagicMock()
        registration_error = RuntimeError("resolver registration failed")
        resolver_factory.register_plugins.side_effect = registration_error
        event_manager = mock.MagicMock()

        # Act
        with (
            mock.patch.object(extension.handlers, "register_plugins") as register_handlers,
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            with self.assertRaises(RuntimeError) as error_context:
                extension.ComfyUICoreExtension().on_startup("lightspeed.trex.comfyui.core")

        # Assert
        self.assertIs(error_context.exception, registration_error)
        self.assertTrue(extension._shutting_down)
        resolver_factory.unregister_plugins.assert_not_called()
        registry.register_codecs.assert_not_called()
        register_handlers.assert_not_called()
        event_manager.register_global_custom_event.assert_not_called()

    async def test_extension_startup_stays_disabled_when_persistence_registration_fails(self) -> None:
        """Persistence registration failure rolls back resolvers while the core factory stays disabled."""
        # Arrange
        registry = mock.MagicMock()
        registration_error = RuntimeError("persistence registration failed")
        registry.register_codecs.side_effect = registration_error
        resolver_factory = mock.MagicMock()
        event_manager = mock.MagicMock()

        # Act
        with (
            mock.patch.object(extension.handlers, "register_plugins") as register_handlers,
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            with self.assertRaises(RuntimeError) as error_context:
                extension.ComfyUICoreExtension().on_startup("lightspeed.trex.comfyui.core")

        # Assert
        self.assertIs(error_context.exception, registration_error)
        self.assertTrue(extension._shutting_down)
        resolver_factory.unregister_plugins.assert_called_once_with(extension.RESOLVER_PLUGINS)
        registry.unregister_codecs.assert_not_called()
        register_handlers.assert_not_called()
        event_manager.register_global_custom_event.assert_not_called()

    async def test_extension_startup_rolls_back_persistence_codecs_when_handler_registration_fails(self) -> None:
        """A failed handler registration cannot leave ComfyUI codecs partially registered."""
        # Arrange
        registry = mock.MagicMock()
        resolver_factory = mock.MagicMock()
        registration_error = RuntimeError("handler registration failed")
        event_manager = mock.MagicMock()

        # Act
        with (
            mock.patch.object(extension.handlers, "register_plugins", side_effect=registration_error),
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            with self.assertRaises(RuntimeError) as error_context:
                extension.ComfyUICoreExtension().on_startup("lightspeed.trex.comfyui.core")

        # Assert
        self.assertIs(error_context.exception, registration_error)
        resolver_factory.register_plugins.assert_called_once_with(extension.RESOLVER_PLUGINS)
        resolver_factory.unregister_plugins.assert_called_once_with(extension.RESOLVER_PLUGINS)
        registry.register_codecs.assert_called_once_with(extension.COMFYUI_CODECS)
        registry.unregister_codecs.assert_called_once_with(extension.COMFYUI_CODECS)
        event_manager.register_global_custom_event.assert_not_called()
        self.assertTrue(extension._shutting_down)

    async def test_extension_startup_rolls_back_all_plugins_when_event_registration_fails(self) -> None:
        """A failed shared-event registration rolls back every earlier plugin registration."""
        # Arrange
        registry = mock.MagicMock()
        resolver_factory = mock.MagicMock()
        event_manager = mock.MagicMock()
        registration_error = RuntimeError("event registration failed")
        event_manager.register_global_custom_event.side_effect = registration_error

        # Act
        with (
            mock.patch.object(extension.handlers, "register_plugins") as register_handlers,
            mock.patch.object(extension.handlers, "unregister_plugins") as unregister_handlers,
            mock.patch.object(extension, "get_registry", return_value=registry),
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            with self.assertRaises(RuntimeError) as error_context:
                extension.ComfyUICoreExtension().on_startup("lightspeed.trex.comfyui.core")

        # Assert
        self.assertIs(error_context.exception, registration_error)
        register_handlers.assert_called_once_with(extension.ComfyUICoreExtension._PLUGINS)
        unregister_handlers.assert_called_once_with(extension.ComfyUICoreExtension._PLUGINS)
        registry.unregister_codecs.assert_called_once_with(extension.COMFYUI_CODECS)
        resolver_factory.unregister_plugins.assert_called_once_with(extension.RESOLVER_PLUGINS)
        event_manager.unregister_global_custom_event.assert_not_called()
        self.assertTrue(extension._shutting_down)

    async def test_extension_shutdown_invalidates_instances_and_unregisters_handler(self) -> None:
        """Extension shutdown destroys cached cores and unregisters the handler."""
        # Arrange
        cleanup_order = []
        instance = mock.MagicMock()
        instance.destroy.side_effect = lambda: cleanup_order.append("instance")
        extension._instances["texturecraft"] = instance
        extension._started = True
        resolver_factory = mock.MagicMock()
        resolver_factory.unregister_plugins.side_effect = lambda _plugins: cleanup_order.append("resolvers")
        event_manager = mock.MagicMock()
        event_manager.unregister_global_custom_event.side_effect = lambda _name: cleanup_order.append("event")

        # Act
        with (
            mock.patch.object(
                extension.handlers,
                "unregister_plugins",
                side_effect=lambda _plugins: cleanup_order.append("handler"),
            ) as unregister_plugins,
            mock.patch.object(extension, "get_resolver_factory", return_value=resolver_factory),
            mock.patch.object(extension, "_get_event_manager_instance", return_value=event_manager),
        ):
            extension.ComfyUICoreExtension().on_shutdown()

        # Assert
        unregister_plugins.assert_called_once_with(extension.ComfyUICoreExtension._PLUGINS)
        resolver_factory.unregister_plugins.assert_called_once_with(extension.RESOLVER_PLUGINS)
        event_manager.unregister_global_custom_event.assert_called_once_with(extension.COMFYUI_EVENT_NAME)
        instance.destroy.assert_called_once_with()
        self.assertEqual(cleanup_order, ["handler", "instance", "event", "resolvers"])
        self.assertEqual(extension._instances, {})
