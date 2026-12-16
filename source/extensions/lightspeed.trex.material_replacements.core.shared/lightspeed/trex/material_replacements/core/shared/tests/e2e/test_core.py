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

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import carb
import omni.usd
from lightspeed.trex.material_replacements.core.shared import MaterialReplacementsCore
from lightspeed.trex.material_replacements.core.shared.commands import REPLACE_TEXTURES_COMMAND, ReplaceTexturesCommand
from lightspeed.trex.material_replacements.core.shared.data_models import ReplaceTexturesRequestModel
from lightspeed.trex.material_replacements.core.shared.data_models.models import TextureReplacement
from omni.flux.asset_importer.core.data_models import TEXTURE_TYPE_INPUT_MAP, TextureTypes
from omni.flux.material_api import ShaderInfoAPI
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit import commands, undo
from omni.kit.test import AsyncTestCase
from pxr import Gf, Sdf, Tf, Usd, UsdShade

_CONTEXT_NAME = "material_replacements_core_e2e"
_TEST_DATA_EXTENSION = "lightspeed.trex.app.resources"
_TEST_STAGE = "usd/project_example/combined.usda"
# The capture material of the sample project, with textures its capture and its mod set.
_MATERIAL_HASH = "BC868CE5A075ABB1"
_MATERIAL = f"/RootNode/Looks/mat_{_MATERIAL_HASH}"
_SHADER = f"{_MATERIAL}/Shader"


class TestMaterialReplacementsCoreE2E(AsyncTestCase):
    """Test texture replacement queries and authoring against a real USD project."""

    async def test_get_expected_texture_material_inputs_filters_authored_shader_inputs(self):
        """Texture type filters select the expected inputs from a real shader prim."""
        for texture_type, expected_attributes in (
            (None, sorted(set(TEXTURE_TYPE_INPUT_MAP.values()))),
            (TextureTypes.DIFFUSE, ["inputs:diffuse_texture"]),
        ):
            with self.subTest(title=f"texture_type={texture_type}"):
                # Open the real sample project and query its authored shader through the core.
                async with open_test_project(
                    _TEST_STAGE,
                    ext_name=_TEST_DATA_EXTENSION,
                    context_name=_CONTEXT_NAME,
                ):
                    context = omni.usd.get_context(_CONTEXT_NAME)
                    core = MaterialReplacementsCore(_CONTEXT_NAME)
                    prim_path = "/RootNode/Looks/mat_BC868CE5A075ABB1/Shader"
                    expected_prim = context.get_stage().GetPrimAtPath(Sdf.Path(prim_path).GetPrimPath())
                    input_properties = []
                    for input_property in TEXTURE_TYPE_INPUT_MAP.values():
                        property_mock = Mock()
                        property_mock.GetName.return_value = input_property
                        input_properties.append(property_mock)

                    with (
                        patch.object(ShaderInfoAPI, "__init__", return_value=None) as initialize_shader_info,
                        patch.object(ShaderInfoAPI, "get_input_properties", return_value=input_properties),
                    ):
                        shader_inputs = await core.get_expected_texture_material_inputs(
                            prim_path,
                            texture_type=texture_type,
                        )

                    # The filter returns only authored inputs matching the requested semantic type.
                    self.assertEqual(initialize_shader_info.call_args, call(expected_prim))
                    self.assertEqual(
                        sorted(shader_input.split(".")[-1] for shader_input in shader_inputs),
                        expected_attributes,
                    )

    async def test_get_textures_keeps_unresolved_assignments_and_skips_unset_inputs(self):
        """A missing texture file stays listed, anchored to the layer that sets it; an unset input is skipped."""
        async with open_test_project(_TEST_STAGE, ext_name=_TEST_DATA_EXTENSION, context_name=_CONTEXT_NAME):
            # A layer in a folder of its own sets one texture to a file that is missing and declares another unset.
            stage = omni.usd.get_context(_CONTEXT_NAME).get_stage()
            folder = Path(stage.GetRootLayer().realPath).parent / "texture_layers"
            folder.mkdir()
            layer = Sdf.Layer.CreateNew(str(folder / "textures.usda"))
            stage.GetRootLayer().subLayerPaths.insert(0, layer.identifier)
            with Usd.EditContext(stage, layer):
                shader = UsdShade.Shader(stage.GetPrimAtPath(_SHADER))
                shader.CreateInput("emissive_mask_texture", Sdf.ValueTypeNames.Asset).Set(
                    Sdf.AssetPath("./textures/missing.dds")
                )
                shader.CreateInput("height_texture", Sdf.ValueTypeNames.Asset)

            textures = dict(
                MaterialReplacementsCore(_CONTEXT_NAME).get_texture_prims_assets(
                    prim_hashes={_MATERIAL_HASH}, texture_types=None
                )
            )

            # The missing file is named from that layer's folder, not the project's; resolved textures stay listed.
            self.assertEqual(
                (folder / "textures" / "missing.dds").resolve(),
                Path(textures[f"{_SHADER}.inputs:emissive_mask_texture"]).resolve(),
            )
            self.assertNotIn(f"{_SHADER}.inputs:height_texture", textures)
            self.assertTrue(Path(textures[f"{_SHADER}.inputs:diffuse_texture"]).is_file())


_TRANSACTION_CONTEXT_NAME = "material_replacements_transaction_e2e"


class TestTextureReplacementTransactionsE2E(AsyncTestCase):
    """Verify real USD authoring and transactional Kit command behavior."""

    async def setUp(self):
        """Create a real stage, layer, shader inputs, and replacement files."""
        self.context = omni.usd.get_context(_TRANSACTION_CONTEXT_NAME) or omni.usd.create_context(
            _TRANSACTION_CONTEXT_NAME
        )
        await self.context.new_stage_async()
        self.stage = self.context.get_stage()
        self.layer = self.stage.GetRootLayer()
        self.core = MaterialReplacementsCore(_TRANSACTION_CONTEXT_NAME)
        shader = UsdShade.Shader.Define(self.stage, "/World/Shader")
        self.diffuse_input = shader.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset)
        self.normal_input = shader.CreateInput("normalmap_texture", Sdf.ValueTypeNames.Asset)
        self.diffuse_path = str(self.diffuse_input.GetAttr().GetPath())
        self.normal_path = str(self.normal_input.GetAttr().GetPath())
        self.diffuse_original = "C:/missing/original_diffuse.dds"
        self.normal_original = "C:/missing/original_normal.dds"
        self.diffuse_input.Set(Sdf.AssetPath(self.diffuse_original))
        self.normal_input.Set(Sdf.AssetPath(self.normal_original))
        self.temporary_directory = TemporaryDirectory()  # pylint: disable=consider-using-with
        self.diffuse_replacement = Path(self.temporary_directory.name) / "diffuse.png"
        self.normal_replacement = Path(self.temporary_directory.name) / "normal.png"
        self.diffuse_replacement.touch()
        self.normal_replacement.touch()
        undo.clear_stack()

    async def tearDown(self):
        """Release the stage, files, core, and command history."""
        undo.clear_stack()
        self.core.destroy()
        self.temporary_directory.cleanup()
        if self.context.can_close_stage():
            await self.context.close_stage_async()
        omni.usd.destroy_context(_TRANSACTION_CONTEXT_NAME)

    def _force_replace_from_current_values(self, textures: list[tuple[str, str | Path | None]]) -> None:
        """Force one batch after confirming every current target-layer value."""
        expected = []
        for property_path, _ in textures:
            attribute_spec = self.layer.GetAttributeAtPath(property_path)
            value = attribute_spec.default if attribute_spec is not None else None
            expected.append((property_path, value.path if isinstance(value, Sdf.AssetPath) else value))
        self.core.replace_textures(
            textures,
            force=True,
            target_layer=self.layer,
            expected_current_textures=expected,
        )

    def _run_batch_with_second_mutation_failure(self) -> None:
        """Run two real replacements while injecting a deterministic second-mutation failure.

        Raises:
            RuntimeError: Always, before the second replacement is authored.
        """
        apply_replacement = ReplaceTexturesCommand._apply_replacement
        replacement_count = 0

        def fail_second_replacement(command, target_layer, replacement):
            """Apply the first replacement and fail the second.

            Args:
                command: Active replacement command.
                target_layer: Layer receiving the batch.
                replacement: Prepared replacement to apply.

            Returns:
                The first real mutation result.

            Raises:
                RuntimeError: For the second replacement.
            """
            nonlocal replacement_count
            replacement_count += 1
            if replacement_count == 2:
                raise RuntimeError("Injected second replacement failure")
            return apply_replacement(command, target_layer, replacement)

        with patch.object(
            ReplaceTexturesCommand, "_apply_replacement", autospec=True, side_effect=fail_second_replacement
        ):
            command = ReplaceTexturesCommand(
                replacements=[
                    TextureReplacement(
                        Sdf.Path(self.diffuse_path), str(self.diffuse_replacement), Sdf.ValueTypeNames.Asset
                    ),
                    TextureReplacement(
                        Sdf.Path(self.normal_path), str(self.normal_replacement), Sdf.ValueTypeNames.Asset
                    ),
                ],
                target_layer_identifier=self.layer.identifier,
                expected_replacements=[
                    TextureReplacement(
                        Sdf.Path(self.diffuse_path), self.diffuse_input.Get().path, Sdf.ValueTypeNames.Asset
                    ),
                    TextureReplacement(
                        Sdf.Path(self.normal_path), self.normal_input.Get().path, Sdf.ValueTypeNames.Asset
                    ),
                ],
            )
            command.do()

    async def test_forced_service_replacement_authors_without_shader_registry(self):
        """A forced service request authors a real input without source metadata or shader registry access."""
        # Build the validated service request from a confirmed current layer value.
        self.layer.customLayerData = {"lightspeed_layer_type": "replacement"}
        request = ReplaceTexturesRequestModel.model_construct(
            force=True,
            textures=[(self.diffuse_path, self.diffuse_replacement)],
            expected_current_textures=[(self.diffuse_path, self.diffuse_original)],
        )

        # Execute against the live stage while the shader registry is unavailable.
        with patch(
            "lightspeed.trex.material_replacements.core.shared.data_models.validators.ShaderInfoAPI",
            side_effect=Tf.ErrorException("Shader registry unavailable"),
        ) as shader_info_api:
            self.core.replace_texture_with_data_models(request)

        self.assertEqual(self.diffuse_input.Get().path, str(self.diffuse_replacement))
        self.assertEqual(self.layer.GetAttributeAtPath(self.diffuse_path).default.path, str(self.diffuse_replacement))
        shader_info_api.assert_not_called()

    async def test_successful_replacement_is_one_undoable_user_action(self):
        """One undo restores the real authored value from a successful replacement batch."""
        # Apply through the core, then undo through Kit's real command stack.
        self._force_replace_from_current_values([(self.diffuse_path, self.diffuse_replacement)])

        undo_succeeded = undo.undo()

        self.assertTrue(undo_succeeded)
        self.assertEqual(self.diffuse_input.Get().path, self.diffuse_original)

    async def test_forced_replacement_accepts_resolved_baseline_for_relative_authored_value(self):
        """A discovered resolved path round-trips to the same relative authored opinion."""
        # Author a relative texture path in a file-backed edit layer.
        edit_layer_path = Path(self.temporary_directory.name) / "replacement.usda"
        edit_layer = Sdf.Layer.CreateNew(str(edit_layer_path))
        self.layer.subLayerPaths.append(edit_layer.identifier)
        self.stage.SetEditTarget(edit_layer)
        authored_value = "textures/original.dds"
        self.diffuse_input.Set(Sdf.AssetPath(authored_value))
        resolved_value = Sdf.ComputeAssetPathRelativeToLayer(edit_layer, authored_value)

        # Confirm with the resolved path returned to clients and apply a real replacement.
        self.core.replace_textures(
            [(self.diffuse_path, self.diffuse_replacement)],
            force=True,
            target_layer=edit_layer,
            expected_current_textures=[(self.diffuse_path, resolved_value)],
        )

        authored_replacement = edit_layer.GetAttributeAtPath(self.diffuse_path).default.path
        self.assertEqual(
            Path(Sdf.ComputeAssetPathRelativeToLayer(edit_layer, authored_replacement)),
            self.diffuse_replacement,
        )

    async def test_successful_replacement_redo_reapplies_the_batch(self):
        """Redo reapplies the complete replacement batch after undo."""
        # Apply two replacements as one action and return to their original values.
        self._force_replace_from_current_values(
            [
                (self.diffuse_path, self.diffuse_replacement),
                (self.normal_path, self.normal_replacement),
            ]
        )
        undo.undo()

        # Redo must replay the complete batch rather than only its final mutation.
        redo_succeeded = undo.redo()

        self.assertTrue(redo_succeeded)
        self.assertEqual(self.diffuse_input.Get().path, str(self.diffuse_replacement))
        self.assertEqual(self.normal_input.Get().path, str(self.normal_replacement))

    async def test_successful_replacement_undo_emits_one_change_notification(self):
        """Undo notifies listeners once with only the atomic parent command."""
        notifications = []

        def record_notification(command_names):
            """Record command names emitted by the Kit undo system.

            Args:
                command_names: Names included in one undo change notification.
            """
            notifications.append(tuple(command_names))

        # Observe the real Kit undo stack while a replacement is applied and undone.
        undo.subscribe_on_change(record_notification)
        try:
            self._force_replace_from_current_values([(self.diffuse_path, self.diffuse_replacement)])
            notifications.clear()

            undo_succeeded = undo.undo()
        finally:
            undo.unsubscribe_on_change(record_notification)

        self.assertTrue(undo_succeeded)
        self.assertEqual(notifications, [("ReplaceTexturesCommand",)])

    async def test_failed_batch_restores_every_authored_value(self):
        """A later mutation failure rolls every earlier mutation back to its baseline."""
        # Fail the second mutation after the first has touched the live layer.
        with self.assertRaises(RuntimeError):
            self._run_batch_with_second_mutation_failure()

        self.assertEqual(self.diffuse_input.Get().path, self.diffuse_original)
        self.assertEqual(self.normal_input.Get().path, self.normal_original)

    async def test_undo_reports_and_preserves_a_conflicting_direct_edit(self):
        """Undo reports rather than overwriting a same-property edit authored outside the command stack."""
        # Apply through the command stack, then author an external conflicting value.
        self._force_replace_from_current_values([(self.diffuse_path, self.diffuse_replacement)])
        conflicting_value = Sdf.AssetPath("C:/external/conflicting_diffuse.dds")
        self.diffuse_input.Set(conflicting_value)

        # Undo detects the newer opinion and leaves it untouched.
        with patch.object(carb, "log_error") as log_error:
            undo.undo()

        self.assertEqual(self.diffuse_input.Get(), conflicting_value)
        self.assertIn("Cannot undo texture replacements", log_error.call_args.args[0])

    async def test_redo_reports_and_preserves_a_conflicting_direct_edit(self):
        """Redo reports rather than overwriting a same-property edit authored outside the command stack."""
        # Undo a real replacement, then author a conflict before redo.
        self._force_replace_from_current_values([(self.diffuse_path, self.diffuse_replacement)])
        undo.undo()
        conflicting_value = Sdf.AssetPath("C:/external/conflicting_diffuse.dds")
        self.diffuse_input.Set(conflicting_value)

        # Redo detects the newer opinion and leaves it untouched.
        with patch.object(carb, "log_error") as log_error:
            undo.redo()

        self.assertEqual(self.diffuse_input.Get(), conflicting_value)
        self.assertIn(
            "Cannot redo texture replacements", "\n".join(call_.args[0] for call_ in log_error.call_args_list)
        )

    async def test_failed_batch_preserves_prior_undo_history(self):
        """A failed batch restores itself without disturbing an earlier action."""
        # Commit one successful action before injecting a later batch failure.
        self._force_replace_from_current_values([(self.diffuse_path, self.diffuse_replacement)])

        with self.assertRaises(RuntimeError):
            self._run_batch_with_second_mutation_failure()

        # The failed batch rolls back locally and the earlier action remains undoable.
        self.assertEqual(self.diffuse_input.Get().path, str(self.diffuse_replacement))
        self.assertEqual(self.normal_input.Get().path, self.normal_original)
        self.assertTrue(undo.undo())
        self.assertEqual(self.diffuse_input.Get().path, self.diffuse_original)

    async def test_removed_property_undo_restores_the_original_spec(self):
        """Undo restores a removed property and its original authored value."""
        # Remove a documented shader input through the replacement command.
        documentation = "Original diffuse texture input"
        self.diffuse_input.GetAttr().SetDocumentation(documentation)
        self._force_replace_from_current_values([(self.diffuse_path, None)])

        # Undo restores the complete property spec, including its metadata.
        undo_succeeded = undo.undo()

        self.assertTrue(undo_succeeded)
        self.assertIsNotNone(self.layer.GetAttributeAtPath(self.diffuse_path))
        self.assertEqual(self.diffuse_input.Get().path, self.diffuse_original)
        self.assertEqual(self.diffuse_input.GetAttr().GetDocumentation(), documentation)

    async def test_removal_preserves_a_preexisting_inert_ancestor_spec(self):
        """Removing a property's last opinion does not delete its preexisting ancestor over."""
        # Create an inert prim spec that predates the removable texture property.
        prim_path = Sdf.Path("/World/Unused")
        prim_spec = Sdf.CreatePrimInLayer(self.layer, prim_path)
        property_name = "inputs:diffuse_texture"
        property_path = prim_path.AppendProperty(property_name)
        attribute_spec = Sdf.AttributeSpec(prim_spec, property_name, Sdf.ValueTypeNames.Asset)
        attribute_spec.default = Sdf.AssetPath(self.diffuse_original)

        # Remove the property through the real command without pruning its ancestor.
        succeeded, _ = commands.execute(
            REPLACE_TEXTURES_COMMAND,
            replacements=[TextureReplacement(property_path, None, None)],
            target_layer_identifier=self.layer.identifier,
        )

        self.assertTrue(succeeded)
        self.assertIsNone(self.layer.GetAttributeAtPath(property_path))
        self.assertIsNotNone(self.layer.GetPrimAtPath(prim_path))

    async def test_force_restores_missing_original_path(self):
        """Force restores a recorded original texture opinion after its source disappears."""
        # Simulate an applied replacement whose original source no longer exists on disk.
        self.diffuse_input.Set(Sdf.AssetPath(str(self.diffuse_replacement)))
        undo.clear_stack()

        self.core.replace_textures(
            [(self.diffuse_path, self.diffuse_original)],
            force=True,
            target_layer=self.layer,
            expected_current_textures=[(self.diffuse_path, str(self.diffuse_replacement))],
        )

        self.assertEqual(self.diffuse_input.Get().path, self.diffuse_original)

    async def test_force_rejects_stale_expected_current_value_without_mutating(self):
        """Force cannot overwrite a target layer that differs from its confirmed baseline."""
        # Author a newer value than the stale baseline supplied by the caller.
        current_value = str(self.diffuse_replacement)
        self.diffuse_input.Set(Sdf.AssetPath(current_value))

        with self.assertRaisesRegex(ValueError, "differs from its expected current value"):
            self.core.replace_textures(
                [(self.diffuse_path, self.diffuse_original)],
                force=True,
                target_layer=self.layer,
                expected_current_textures=[(self.diffuse_path, "C:/stale/applied.dds")],
            )

        self.assertEqual(self.diffuse_input.Get().path, current_value)

    async def test_command_rejects_duplicate_targets_without_mutating(self):
        """Direct command dispatch cannot resolve duplicate targets by input order."""
        # Construct an ambiguous batch that addresses the same USD property twice.
        before = self.diffuse_input.Get()
        command = ReplaceTexturesCommand(
            replacements=[
                TextureReplacement(Sdf.Path(self.diffuse_path), "first.dds", Sdf.ValueTypeNames.Asset),
                TextureReplacement(Sdf.Path(self.diffuse_path), "second.dds", Sdf.ValueTypeNames.Asset),
            ],
            target_layer_identifier=self.layer.identifier,
        )

        with self.assertRaisesRegex(RuntimeError, "target paths must be unique"):
            command.do()

        self.assertEqual(self.diffuse_input.Get(), before)

    async def test_default_replacement_rejects_missing_source(self):
        """Normal replacement remains strict when a source texture is unavailable."""
        # Request a non-forced replacement whose source file is missing.
        current_value = str(self.diffuse_replacement)
        self.diffuse_input.Set(Sdf.AssetPath(current_value))

        with self.assertRaises(ValueError):
            self.core.replace_textures(
                [(self.diffuse_path, self.diffuse_original)],
                force=False,
                target_layer=self.layer,
            )

        self.assertEqual(self.diffuse_input.Get().path, current_value)


class TestMaterialInputsE2E(AsyncTestCase):
    """Read and author material inputs through the same material replacements core as the material panel."""

    async def setUp(self):
        """Open a sample project with real shader metadata and ingested textures."""
        self.project = open_test_project(_TEST_STAGE, ext_name=_TEST_DATA_EXTENSION, context_name=_CONTEXT_NAME)
        await self.project.__aenter__()
        self.stage = omni.usd.get_context(_CONTEXT_NAME).get_stage()
        self.mod = Sdf.Layer.FindRelativeToLayer(self.stage.GetRootLayer(), "./replacements.usda")
        self.stage.SetEditTarget(self.mod)
        self.core = MaterialReplacementsCore(_CONTEXT_NAME)
        self.folder = Path(self.stage.GetRootLayer().realPath).parent
        self.texture = str(self.folder / "sources/textures/ingested/16px_Diffuse.dds")
        self.bad_texture = str(self.folder / "sources/textures/not_ingested/16px_Diffuse.dds")
        undo.clear_stack()

    async def tearDown(self):
        """Release command history and the sample project."""
        undo.clear_stack()
        self.core.destroy()
        await self.project.__aexit__(None, None, None)

    async def test_material_and_texture_service_writes_on_a_placement_refuse_without_mutating(self):
        """Placement, malformed and ambiguous targets refuse before any layer or Undo change; an asset-side shader
        under an inst_-named prim is written."""
        shader = (
            "/RootNode/instances/inst_BAC90CAA733B0859_0/"
            "ref_c89e0497f4ff4dc4a7b70b79c85692da/XForms/Looks/CubeMaterial/Shader"
        )
        # A placement shader with no asset counterpart has no asset path to suggest, and is refused as well.
        orphan = UsdShade.Shader.Define(self.stage, "/RootNode/instances/inst_0123456789ABCDEF_0/Looks/M/Shader")
        orphan.CreateInput("reflection_roughness_constant", Sdf.ValueTypeNames.Float).Set(0.5)
        orphan.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset)
        # An asset-side shader whose own name looks like a placement is not one, and is written.
        nested = UsdShade.Shader.Define(
            self.stage, "/RootNode/meshes/mesh_BAC90CAA733B0859/inst_0123456789ABCDEF_0/Looks/M/Shader"
        )
        nested.CreateInput("reflection_roughness_constant", Sdf.ValueTypeNames.Float).Set(0.5)
        nested.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset)
        commands.execute("CreatePrim", prim_type="Xform", prim_path="/RootNode/Earlier", context_name=_CONTEXT_NAME)
        undo.undo()
        before = {
            layer.identifier: layer.ExportToString() for layer in self.stage.GetLayerStack(includeSessionLayers=True)
        }
        history = (list(undo.get_undo_stack()), list(undo.get_redo_stack()))
        for material_input in (True, False):
            name = "reflection_roughness_constant" if material_input else "diffuse_texture"
            placement = f"{shader}.inputs:{name}"
            asset = placement.replace(
                "/RootNode/instances/inst_BAC90CAA733B0859_0", "/RootNode/meshes/mesh_BAC90CAA733B0859"
            )
            path = f"{_SHADER}.inputs:{name}"
            orphan_input = f"{orphan.GetPath()}.inputs:{name}"
            self.assertEqual(Sdf.Path(path), Sdf.Path(f"{path}\n"))
            for paths, reason, syntax in (
                ([placement], f"Cannot override a placement input: {placement}. Use {asset} instead.", False),
                ([orphan_input], f"Cannot override a placement input: {orphan_input}.", False),
                # A placement path outside the inputs namespace is refused as a non-input, with no asset-side hint.
                (
                    [f"{shader}.outputs:out"],
                    f"The property path does not point to a valid USD shader input: {shader}.outputs:out",
                    False,
                ),
                (
                    ["Shader.inputs:x"],
                    "The property path does not point to a valid USD shader input: Shader.inputs:x",
                    True,
                ),
                (["/RootNode/Shader..inputs:x"], "The string is not a valid path: /RootNode/Shader..inputs:x", True),
                (["/RootNode"], "The property path does not point to a valid USD shader input: /RootNode", True),
                ([path, f"{path}\n"], "paths must be unique", False),
            ):
                with (
                    self.subTest(paths=paths, material_input=material_input),
                    Usd.EditContext(self.stage, self.stage.GetRootLayer() if syntax else self.mod),
                ):
                    inputs = [(target, 0.375 if material_input else self.texture) for target in paths]
                    with self.assertRaisesRegex(ValueError, re.escape(reason)):
                        if material_input:
                            self.core.set_material_inputs(inputs)
                        else:
                            self.core.replace_texture_with_data_models(
                                ReplaceTexturesRequestModel.model_construct(textures=inputs)
                            )
                    self.assertEqual(
                        before,
                        {
                            layer.identifier: layer.ExportToString()
                            for layer in self.stage.GetLayerStack(includeSessionLayers=True)
                        },
                    )
                    self.assertEqual(history, (list(undo.get_undo_stack()), list(undo.get_redo_stack())))
                    self.assertEqual(1, len(undo.get_redo_stack()))
        for material_input in (True, False):
            name = "reflection_roughness_constant" if material_input else "diffuse_texture"
            nested_input = f"{nested.GetPath()}.inputs:{name}"
            with self.subTest(asset_side=nested_input):
                if material_input:
                    self.core.set_material_inputs([(nested_input, 0.375)])
                    self.assertEqual(0.375, self.mod.GetAttributeAtPath(nested_input).default)
                else:
                    self.core.replace_texture_with_data_models(
                        ReplaceTexturesRequestModel.model_construct(textures=[(nested_input, self.texture)])
                    )
                    written = self.mod.GetAttributeAtPath(nested_input).default.path
                    self.assertEqual(
                        Path(self.texture).resolve(),
                        Path(Sdf.ComputeAssetPathRelativeToLayer(self.mod, written)).resolve(),
                    )

    async def test_set_material_inputs_valid_value_and_bad_texture_writes_nothing(self):
        """An uningested texture refuses the complete batch before any value is authored."""
        # The valid numeric input must not be written before its bad texture neighbour is refused.
        before = self.mod.ExportToString()

        with self.assertRaisesRegex(ValueError, "The asset was not ingested"):
            self.core.set_material_inputs(
                [
                    (f"{_SHADER}.inputs:reflection_roughness_constant", 0.3),
                    (f"{_SHADER}.inputs:diffuse_texture", self.bad_texture),
                ]
            )

        self.assertEqual(self.mod.ExportToString(), before)

    async def test_set_material_inputs_writes_falsy_values_and_empty_texture(self):
        """False, zero and an empty texture remain explicit opinions rather than removals."""
        # Set the same reset values that the material panel sends.
        self.core.set_material_inputs(
            [
                (f"{_SHADER}.inputs:enable_emission", False),
                (f"{_SHADER}.inputs:metallic_constant", 0.0),
                (f"{_SHADER}.inputs:diffuse_texture", ""),
            ]
        )

        self.assertIs(self.mod.GetAttributeAtPath(f"{_SHADER}.inputs:enable_emission").default, False)
        self.assertEqual(self.mod.GetAttributeAtPath(f"{_SHADER}.inputs:metallic_constant").default, 0.0)
        self.assertEqual(self.mod.GetAttributeAtPath(f"{_SHADER}.inputs:diffuse_texture").default, Sdf.AssetPath(""))

    async def test_set_material_inputs_value_and_texture_undo_removes_first_capture_over(self):
        """One undo restores both inputs and leaves no empty over after a first capture edit."""
        # An empty mod sublayer has no opinion on the captured material before the batch.
        layer = Sdf.Layer.CreateAnonymous("material-inputs.usda")
        self.mod.subLayerPaths.insert(0, layer.identifier)
        self.stage.SetEditTarget(layer)
        before = layer.ExportToString()
        roughness = f"{_SHADER}.inputs:reflection_roughness_constant"
        diffuse = f"{_SHADER}.inputs:diffuse_texture"
        self.core.set_material_inputs([(roughness, 0.3), (diffuse, self.texture)])
        self.assertAlmostEqual(layer.GetAttributeAtPath(roughness).default, 0.3)
        self.assertEqual(layer.GetAttributeAtPath(diffuse).default.path, self.texture)

        # A single native undo removes the entire first override, ancestors included.
        self.assertTrue(undo.undo())

        self.assertEqual(layer.ExportToString(), before)
        self.assertEqual(len(layer.rootPrims), 0)

    async def test_set_material_inputs_refuses_unknown_texture_number_and_duplicate_paths(self):
        """Invalid inputs and ambiguous batches leave the mod unchanged."""
        for inputs, reason in (
            ([(f"{_SHADER}.inputs:does_not_exist", 0.3)], "valid USD shader input"),
            ([(f"{_SHADER}.inputs:diffuse_texture", 1)], "is a texture: send"),
            (
                [(f"{_SHADER}.inputs:metallic_constant", 0), (f"{_SHADER}.inputs:metallic_constant", 1)],
                "Material input paths must be unique",
            ),
        ):
            with self.subTest(inputs=inputs):
                # Each refusal must happen before any property or ancestor is authored.
                before = self.mod.ExportToString()

                with self.assertRaisesRegex(ValueError, reason):
                    self.core.set_material_inputs(inputs)

                self.assertEqual(self.mod.ExportToString(), before)

    async def test_set_material_inputs_refuses_values_outside_hard_range_or_choices(self):
        """A value the material panel cannot set refuses the batch before its valid neighbour is written."""
        for name, value, reason in (
            ("sprite_sheet_cols", 0, re.escape("takes values from 1 to 255, not 0")),
            ("blend_type", 9, r"takes one of 0 \(.*\), 8 \(.*\), not 9"),
            ("diffuse_color_constant", [2, 0, 0], r"takes values from .* to .*, not \[2, 0, 0\]"),
        ):
            with self.subTest(name=name):
                before = self.mod.ExportToString()

                with self.assertRaisesRegex(ValueError, f"{re.escape(f'{_SHADER}.inputs:{name}')} {reason}"):
                    self.core.set_material_inputs(
                        [(f"{_SHADER}.inputs:reflection_roughness_constant", 0.3), (f"{_SHADER}.inputs:{name}", value)]
                    )

                self.assertEqual(self.mod.ExportToString(), before)

    async def test_set_material_inputs_float32_round_trip_keeps_fractional_value(self):
        """The command verifies a float32 value without rolling a valid fractional edit back."""
        path = f"{_SHADER}.inputs:reflection_roughness_constant"

        # USD stores float inputs at float32 precision rather than Python's float64 precision.
        self.core.set_material_inputs([(path, 0.3)])

        self.assertEqual(self.mod.GetAttributeAtPath(path).default, 0.30000001192092896)
        self.assertEqual(self.stage.GetAttributeAtPath(path).Get(), 0.30000001192092896)

    async def test_get_material_inputs_lists_authored_and_default_values(self):
        """Reads expose typed JSON values and defaults, and texture values can be written back unchanged."""
        shader = UsdShade.Shader(self.stage.GetPrimAtPath(_SHADER))
        shader.CreateInput("reflection_roughness_constant", Sdf.ValueTypeNames.Float).Set(0.25)
        typed = (
            ("diffuse_color_constant", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(1, 0.5, 0), [1.0, 0.5, 0.0]),
            ("enable_emission", Sdf.ValueTypeNames.Bool, False, False),
            ("sprite_sheet_fps", Sdf.ValueTypeNames.Int, 7, 7),
            ("emissive_mask_texture", Sdf.ValueTypeNames.Asset, Sdf.AssetPath("missing.dds"), "missing.dds"),
        )
        for name, value_type, value, _ in typed:
            with self.subTest(author=name):
                shader.CreateInput(name, value_type).Set(value)
        path = f"{_SHADER}.inputs:diffuse_texture"
        self.core.set_material_inputs([(path, self.texture)])
        authored = self.mod.GetAttributeAtPath(path).default.path

        inputs = {entry.property_path: entry for entry in self.core.get_material_inputs(_MATERIAL)}

        for name, value, default in (("reflection_roughness_constant", 0.25, 0.5), ("metallic_constant", 0.0, 0.0)):
            with self.subTest(default=name):
                self.assertEqual(
                    inputs[f"{_SHADER}.inputs:{name}"].model_dump(
                        include={"property_path", "type", "value", "default"}
                    ),
                    {"property_path": f"{_SHADER}.inputs:{name}", "type": "float", "value": value, "default": default},
                )
        with self.subTest(mdl_annotations=True):
            roughness = inputs[f"{_SHADER}.inputs:reflection_roughness_constant"]
            self.assertEqual(("Roughness Amount", "Base Material"), (roughness.label, roughness.group))
            self.assertEqual("enable_emission == true", inputs[f"{_SHADER}.inputs:emissive_intensity"].enable_if)
            self.assertEqual(
                "The base albedo color.  (Used if no texture is specified)",
                inputs[f"{_SHADER}.inputs:diffuse_color_constant"].description,
            )
            self.assertNotIn(f"{_SHADER}.inputs:anisotropy_texture", inputs)
        with self.subTest(overridden_by=True):
            # Agents read values without the texture inputs, so a value names the texture that hides it
            values = self.core.get_material_inputs(_MATERIAL, textures=False)
            overridden = {entry.property_path: entry.overridden_by for entry in values}
            # The game loads only DDS files, so the fixture's PNG roughness and metallic maps and the missing emissive
            # mask leave their values in use.
            self.assertEqual(
                {f"{_SHADER}.inputs:diffuse_color_constant": path},
                {name: texture for name, texture in overridden.items() if texture is not None},
            )
            for name in ("reflection_roughness_constant", "metallic_constant", "emissive_color_constant"):
                self.assertIsNone(overridden[f"{_SHADER}.inputs:{name}"], name)
        for name, _, _, expected in typed:
            with self.subTest(value=name):
                value = inputs[f"{_SHADER}.inputs:{name}"].value
                self.assertEqual((expected, type(expected)), (value, type(value)))
        with self.subTest(texture_round_trip=True):
            value = inputs[path].value
            self.assertEqual(Path(self.texture).resolve(), Path(value).resolve())
            self.core.set_material_inputs([(path, value)])
            self.assertEqual(
                Sdf.ComputeAssetPathRelativeToLayer(self.mod, authored),
                Sdf.ComputeAssetPathRelativeToLayer(self.mod, self.mod.GetAttributeAtPath(path).default.path),
            )
