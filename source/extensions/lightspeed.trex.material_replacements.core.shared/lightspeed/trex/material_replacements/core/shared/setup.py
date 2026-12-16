"""
* SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

__all__ = ["MaterialReplacementsCore"]

from pathlib import Path

import omni.kit.undo
import omni.usd
from lightspeed.common import constants
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.tool.material.core import ToolMaterialCore as _ToolMaterialCore
from lightspeed.trex.asset_replacements.core.shared import Setup as _AssetReplacementsCore
from lightspeed.trex.utils.common.asset_utils import TEXTURE_TYPE_INPUT_MAP as _TEXTURE_TYPE_INPUT_MAP
from lightspeed.trex.utils.common.asset_utils import get_ingested_texture_type as _get_ingested_texture_type
from lightspeed.trex.utils.common.asset_utils import get_texture_type_input_name as _get_texture_type_input_name
from lightspeed.trex.utils.common.prim_utils import PrimTypes as _PrimTypes
from lightspeed.trex.utils.common.prim_utils import filter_prims_paths as _filter_prims_paths
from lightspeed.trex.utils.common.prim_utils import get_extended_selection as _get_extended_selection
from lightspeed.trex.utils.common.prim_utils import get_prim_paths as _get_prim_paths
from lightspeed.trex.utils.common.prim_utils import get_prototype as _get_prototype
from lightspeed.trex.utils.common.prim_utils import includes_hash as _includes_hash
from lightspeed.trex.utils.common.prim_utils import is_shader_prototype as _is_shader_prototype
from omni.client.utils import make_relative_url_if_possible as _make_relative_url_if_possible
from omni.flux.asset_importer.core.data_models import SUPPORTED_TEXTURE_EXTENSIONS as _SUPPORTED_TEXTURE_EXTENSIONS
from omni.flux.asset_importer.core.data_models import TextureTypeNames as _TextureTypeNames
from omni.flux.asset_importer.core.data_models import TextureTypes as _TextureTypes
from omni.flux.material_api import ShaderInfoAPI as _ShaderInfoAPI
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.flux.utils.common.materials import get_bound_material as _get_bound_material
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.common.path_utils import get_asset_path_for_attribute
from omni.kit import commands
from omni.usd import get_context
from pxr import Sdf, Usd, UsdGeom, UsdShade

from .commands import REPLACE_TEXTURES_COMMAND
from .constants import VALID_TEXTURE_INPUT_TYPE_NAMES
from .data_models import (
    GetTexturesQueryModel,
    PrimMaterialsResponseModel,
    PrimPathsResponseModel,
    ReplaceTexturesRequestModel,
    TextureMaterialPathParamModel,
    TextureReplacementsValidators,
    TexturesResponseModel,
)
from .data_models.models import (
    MaterialInputModel,
    MaterialSource,
    MaterialValue,
    PrimMaterialModel,
    TextureReplacement,
)
from .data_models.validators import InvalidTextureInputError
from .material_values import coerce, require_declared, to_value

_DUPLICATE_TEXTURE_PATHS_ERROR = "Texture replacement target paths must be unique"
# The material panel's two material types, by their shader's MDL sub-identifier
_TRANSLUCENT_BY_SUB_IDENTIFIER = {
    Path(constants.SHADER_NAME_OPAQUE).stem: False,
    Path(constants.SHADER_NAME_TRANSLUCENT).stem: True,
}
# Values that the game replaces with their texture once it loads, by shader.
# Sources: the `if (<texture>Loaded)` blocks in dxvk-remix's *_surface_material_interaction.slangh.
# Left out: opacity, which thin film and raytraced camera surfaces still read; subsurface measurement distance, which a
# diffusion profile still reads; translucent transmittance color, which the texture blends with by its alpha.
_TEXTURE_BY_VALUE_BY_SHADER = {
    Path(constants.SHADER_NAME_OPAQUE).stem: {
        "inputs:diffuse_color_constant": constants.MATERIAL_INPUTS_DIFFUSE_TEXTURE,
        "inputs:reflection_roughness_constant": constants.MATERIAL_INPUTS_REFLECTIONROUGHNESS_TEXTURE,
        "inputs:metallic_constant": constants.MATERIAL_INPUTS_METALLIC_TEXTURE,
        "inputs:emissive_color_constant": constants.MATERIAL_INPUTS_EMISSIVE_MASK_TEXTURE,
        "inputs:subsurface_transmittance_color": "inputs:subsurface_transmittance_texture",
        "inputs:subsurface_single_scattering_albedo": "inputs:subsurface_single_scattering_texture",
    },
    Path(constants.SHADER_NAME_TRANSLUCENT).stem: {
        "inputs:emissive_color_constant": constants.MATERIAL_INPUTS_EMISSIVE_MASK_TEXTURE,
    },
}


def _get_overriding_textures(shader: UsdShade.Shader) -> dict[str, str]:
    """Map each value input to the texture input that replaces it in the game."""
    texture_by_value = _TEXTURE_BY_VALUE_BY_SHADER.get(shader.GetSourceAssetSubIdentifier("mdl"), {})
    prim = shader.GetPrim()
    overriding = {}
    for value_name, texture_name in texture_by_value.items():
        texture = prim.GetAttribute(texture_name)
        asset = texture.Get() if texture else None
        # The game loads DDS files only
        if isinstance(asset, Sdf.AssetPath) and asset.resolvedPath.lower().endswith(".dds"):
            overriding[value_name] = str(texture.GetPath())
    return overriding


class MaterialReplacementsCore:
    """Query and author materials, their inputs, textures, overrides and conversions, in one USD context."""

    def __init__(self, context_name: str = ""):
        """Initialize material operations for one USD context.

        Args:
            context_name: Name of the USD context, or an empty string for the default context.
        """
        self._default_attr = {
            "_context_name": None,
            "_context": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)

        self._context_name = context_name
        self._context = get_context(context_name)

    # DATA MODEL FUNCTIONS

    def get_texture_prims_assets_with_data_models(self, query: GetTexturesQueryModel) -> TexturesResponseModel:
        return TexturesResponseModel(
            textures=self.get_texture_prims_assets(
                prim_hashes=query.prim_hashes,
                texture_types=query.texture_types,
                return_selection=query.return_selection,
                filter_session_prims=query.filter_session_prims,
                layer_id=query.layer_identifier,
                exists=query.exists,
            )
        )

    def replace_texture_with_data_models(self, body: ReplaceTexturesRequestModel) -> None:
        """Apply replacements from a validated service request.

        Args:
            body: Request containing the texture property and asset path pairs to apply.

        Raises:
            ValueError: If a texture property, asset path or edit target is invalid, or a property is on a placement.
        """
        if not body.textures:
            return
        property_paths = [TextureReplacementsValidators.get_shader_input_path(path) for path, _ in body.textures]
        if len(property_paths) != len(set(property_paths)):
            raise ValueError(_DUPLICATE_TEXTURE_PATHS_ERROR)
        LayerManagerCore(self._context_name).require_replacement_edit_target()
        self._require_prototype_inputs([path for path, _ in body.textures])
        self.replace_textures(
            body.textures,
            force=body.force,
            expected_current_textures=body.expected_current_textures,
        )

    def get_texture_material_with_data_models(self, params: TextureMaterialPathParamModel) -> PrimPathsResponseModel:
        material_prim_path = self.get_texture_material(params.texture_prim_path)
        if material_prim_path is None:
            raise ValueError("Unable to find a material associated to the given texture")
        return PrimPathsResponseModel(prim_paths=[material_prim_path])

    async def get_texture_material_inputs_with_data_models(
        self, params: TextureMaterialPathParamModel
    ) -> PrimPathsResponseModel:
        material_inputs = await self.get_expected_texture_material_inputs(params.texture_prim_path)
        if material_inputs is None:
            raise ValueError("Unable to find a material associated to the given texture")
        return PrimPathsResponseModel(prim_paths=material_inputs)

    async def get_texture_expected_material_inputs_with_data_models(
        self,
        material_params: TextureMaterialPathParamModel,
        texture_type: _TextureTypeNames | str | None = None,
    ) -> PrimPathsResponseModel:
        material_inputs = await self.get_expected_texture_material_inputs(
            material_params.texture_prim_path,
            texture_type=_TextureTypes[
                texture_type.value if isinstance(texture_type, _TextureTypeNames) else str(texture_type)
            ],
        )
        if material_inputs is None:
            raise ValueError("Unable to find a material associated to the given texture")
        return PrimPathsResponseModel(prim_paths=material_inputs)

    def get_prim_materials(self, prim_path: str) -> PrimMaterialsResponseModel:
        """Get the materials a prim draws with, as the material panel finds them, its own material, and the parent
        that covers it.

        All three are read on the prim's asset-side prim, the one create_material_overrides and
        remove_material_overrides act on. A parent covers the prim when its direct binding, stronger than descendants,
        wins over the prim's own. Only a parent's direct binding, the one the material panel authors, counts: a
        collection binding is not reported.

        Args:
            prim_path: The prim, a placement, a part, a mesh or a material.
        """
        prim = self._context.get_stage().GetPrimAtPath(prim_path)
        prototype = _get_prototype(prim)
        if not prototype:
            return PrimMaterialsResponseModel(materials=[], own_material=None, covered_by=None)
        stage = prototype.GetStage()
        found = _ToolMaterialCore.get_materials_from_prim_paths([str(prototype.GetPath())], self._context_name)
        # A shader under a prim that is not a material gives no material
        materials = [
            self._get_material_model(stage.GetPrimAtPath(path))
            for path in dict.fromkeys(material.GetPath() for material in found if material)
        ]
        # A material or its shader is not an object: it has no material of its own and no parent covers it
        if prototype.IsA(UsdShade.Material) or prototype.IsA(UsdShade.Shader):
            return PrimMaterialsResponseModel(materials=materials, own_material=None, covered_by=None)
        # As remove_material_override, the own material is a child material the prim is bound to; a captured prim has
        # none, as the material panel's menu offers it no material of its own
        own_material = None
        relationship = prototype.GetRelationship(constants.MATERIAL_RELATIONSHIP)
        if relationship and not _AssetReplacementsCore.prim_is_from_a_capture_reference(prim):
            own_material = next(
                (
                    self._get_material_model(material.GetPrim())
                    for target in relationship.GetForwardedTargets()
                    # A missing prim or a prim that is not a material is not its own, as remove_material_override reads
                    if target.GetParentPath() == prototype.GetPath()
                    and (material := UsdShade.Material(stage.GetPrimAtPath(target)))
                    and not omni.usd.check_ancestral(material.GetPrim())
                ),
                None,
            )
        _, binding = UsdShade.MaterialBindingAPI(prototype).ComputeBoundMaterial()
        parent = binding.GetPrim() if binding else prototype
        covered = (
            parent != prototype
            and binding == UsdShade.MaterialBindingAPI(parent).GetDirectBindingRel()
            and UsdShade.MaterialBindingAPI.GetMaterialBindingStrength(binding)
            == UsdShade.Tokens.strongerThanDescendants
        )
        return PrimMaterialsResponseModel(
            materials=materials,
            own_material=own_material,
            covered_by=str(parent.GetPath()) if covered else None,
        )

    # TRADITIONAL FUNCTIONS

    def get_texture_prims_assets(
        self,
        prim_hashes: set[str] | None,
        texture_types: set[_TextureTypeNames] | None,
        return_selection: bool = False,
        filter_session_prims: bool = True,
        layer_id: str | None = None,
        exists: bool = True,
    ) -> list[tuple[str, str]]:
        """
        Get the list of (texture property, asset path) filtered by shader input name for the entire stage or the
        current selection

        Args:
            prim_hashes: A set of prim hashes to keep when filtering material asset paths
            texture_types: A set of texture types to keep when filtering textures
            return_selection: Whether to return the current selection or all prims in the stage
            filter_session_prims: Whether to filter prims defined on the session prim or not
            layer_id: Look for assets that exists or not on a given layer. Use the `exists` query parameter to set
                      whether existing or non-existing prims should be returned.
            exists: Filter an asset if it exists or not on a given layer. Use in conjunction with `layer_identifier` to
                    filter on a given layer, otherwise this parameter will be ignored.

        Returns:
            A list of tuples in the format (texture property, asset path) where the texture property will always be
            a shader input and the asset path will be the absolute path to the texture asset
        """
        stage = self._context.get_stage()
        textures = []

        selection = None
        if return_selection:
            selection = _get_extended_selection(self._context_name)

        # Get every asset-type input for every shader and validate that the asset path has a supported texture extension
        for shader_path in _filter_prims_paths(
            lambda prim: bool(_is_shader_prototype(prim) and _includes_hash(prim, prim_hashes)),
            prim_paths=selection,
            filter_session_prims=filter_session_prims,
            layer_id=layer_id,
            exists=exists,
            context_name=self._context_name,
        ):
            shader = UsdShade.Shader(stage.GetPrimAtPath(shader_path))
            for shader_input in shader.GetInputs():
                # Make sure the input matches the filter if set
                if texture_types is not None:
                    texture_type_names = [
                        _get_texture_type_input_name(_TextureTypes[texture_type.value])
                        for texture_type in texture_types
                    ]
                    if shader_input.GetFullName() not in texture_type_names:
                        continue
                # Make sure the input expects an asset
                if shader_input.GetTypeName() != Sdf.ValueTypeNames.Asset:
                    continue
                # Make sure the input is set: an input set nowhere holds no texture
                texture_value = shader_input.Get()
                if texture_value is None or not texture_value.path:
                    continue
                # Keep a texture whose file is missing, anchored to the layer that sets it; skip one nothing anchors
                try:
                    texture_asset_path = get_asset_path_for_attribute(shader_input.GetAttr(), texture_value)
                except ValueError:
                    continue
                # Make sure the asset is a supported texture
                if OmniUrl(texture_asset_path).suffix.lower() not in _SUPPORTED_TEXTURE_EXTENSIONS:
                    continue
                # Build the full property path
                texture_input_path = Sdf.Path(shader_path).AppendProperty(shader_input.GetFullName())
                # Store the texture property and the asset path
                textures.append((str(texture_input_path), str(texture_asset_path)))

        return textures

    def get_material_inputs(
        self, material_path: str, search: str | None = None, textures: bool | None = None
    ) -> list[MaterialInputModel]:
        """Get a material's visible shader inputs, their current values, MDL defaults and MDL annotations.

        A value names the texture input whose DDS file the game uses instead of it once loaded.

        Args:
            material_path: The material.
            search: Words, each of which must be in an input's name, its label or, for a texture, its file's name, in
                any case. None or empty keeps every input.
            textures: True keeps only texture inputs, False only the others, None both.

        Raises:
            ValueError: The material has no shader.
        """
        material = UsdShade.Material(self._context.get_stage().GetPrimAtPath(material_path))
        shader, _, _ = material.ComputeSurfaceSource("mdl")
        if not shader:
            raise ValueError(f"{material_path} has no shader")
        prim = shader.GetPrim()
        overriding = _get_overriding_textures(shader)
        inputs = []
        for field in _ShaderInfoAPI(prim).get_input_properties():
            # The material panel does not show hidden inputs either
            if field.GetHidden():
                continue
            attribute = prim.GetAttribute(field.GetName())
            default = field.GetDefaultValue()
            inputs.append(
                MaterialInputModel(
                    property_path=str(prim.GetPath().AppendProperty(field.GetName())),
                    type=str(field.GetTypeName() or ""),
                    value=to_value(attribute.Get() if attribute and attribute.HasAuthoredValue() else default),
                    default=to_value(default),
                    label=field.GetDisplayName() or None,
                    description=field.GetDocumentation() or None,
                    group=field.GetDisplayGroup().removeprefix(UsdShade.Tokens.inputs.capitalize()) or None,
                    enable_if=field.GetEnableIfCondition() or None,
                    overridden_by=overriding.get(field.GetName()),
                )
            )
        words = (search or "").lower().split()
        return [entry for entry in inputs if self._input_matches(entry, words, textures)]

    def set_material_inputs(self, inputs: list[tuple[str, MaterialValue]]) -> None:
        """Set shader inputs, including textures, in the edit target as one undo step.

        Args:
            inputs: Asset-side shader input paths and their values. Placement paths are refused, with the asset path
                to use instead when there is one. An empty texture string writes the MDL default, an empty texture,
                rather than removing the opinion.

        Raises:
            ValueError: An input, value, texture asset or edit target is invalid, or an input is on a placement. A value
                outside its MDL hard range or not one of its declared choices is invalid.
            RuntimeError: The command failed.
        """
        paths = [path for path, _ in inputs]
        property_paths = [TextureReplacementsValidators.get_shader_input_path(path) for path in paths]
        if len(property_paths) != len(set(property_paths)):
            raise ValueError("Material input paths must be unique")
        LayerManagerCore(self._context_name).require_replacement_edit_target()
        stage = self._context.get_stage()
        edit_layer = stage.GetEditTarget().GetLayer()
        input_types = TextureReplacementsValidators.get_texture_input_types(
            paths, self._context_name, stage=stage, type_names=None
        )
        self._require_prototype_inputs(paths)
        # Each shader's input metadata, read once per call: the MDL hard ranges and declared choices
        shader_inputs = {}
        replacements = []
        for (path, input_value), property_path in zip(inputs, property_paths):
            value = input_value
            value_type = input_types[path]
            if str(value_type) in VALID_TEXTURE_INPUT_TYPE_NAMES:
                if not isinstance(value, str):
                    raise ValueError(f'{path} is a texture: send the path of an ingested file, or "" for none')
                if value:
                    TextureReplacementsValidators.is_valid_texture_asset((path, value), False)
                    if not edit_layer.anonymous:
                        value = _make_relative_url_if_possible(edit_layer.realPath, value) or value
            else:
                value = coerce(property_path, value_type, value)
                shader_path = property_path.GetPrimPath()
                if shader_path not in shader_inputs:
                    fields = _ShaderInfoAPI(stage.GetPrimAtPath(shader_path)).get_input_properties()
                    shader_inputs[shader_path] = {field.GetName(): field.GetAllMetadata() for field in fields}
                require_declared(property_path, input_value, shader_inputs[shader_path].get(property_path.name, {}))
            replacements.append(TextureReplacement(property_path, value, value_type))

        success, _ = commands.execute(
            REPLACE_TEXTURES_COMMAND, replacements=replacements, target_layer_identifier=edit_layer.identifier
        )
        if not success:
            raise RuntimeError("The material input batch failed")

    def replace_textures(
        self,
        textures: list[tuple[str, str | Path | None]],
        force: bool = False,
        target_layer: Sdf.Layer | None = None,
        expected_current_textures: list[tuple[str, str | Path | None]] | None = None,
    ) -> None:
        """Validate and author a batch of texture replacements.

        The complete batch is validated and its input types are resolved before any authoring command executes.

        Args:
            textures: Shader input property paths paired with replacement asset paths, or None to remove a property.
            force: Whether to bypass source availability and ingestion checks after confirming current authored values.
                Force never skips path, shader-input, value-type or texture-suffix validation.
            target_layer: Layer to author edits on, or None to use the current edit target layer.
            expected_current_textures: Exact target-layer values that authorize a forced replacement.

        Raises:
            ValueError: If the batch, force confirmation, property, or asset path is invalid.
        """
        texture_paths = [texture_path for texture_path, _ in textures]
        if len(texture_paths) != len(set(texture_paths)):
            raise ValueError(_DUPLICATE_TEXTURE_PATHS_ERROR)
        if force and expected_current_textures is None:
            raise ValueError("Forced texture replacement requires expected current values")
        if not force and expected_current_textures is not None:
            raise ValueError("Expected current values are only valid for forced texture replacement")

        expected_paths = (
            [texture_path for texture_path, _ in expected_current_textures]
            if expected_current_textures is not None
            else []
        )
        if len(expected_paths) != len(set(expected_paths)):
            raise ValueError("Expected texture target paths must be unique")
        if expected_current_textures is not None and set(expected_paths) != set(texture_paths):
            raise ValueError("Expected texture target paths must match the replacement batch")

        if not textures:
            return

        stage = self._context.get_stage()
        if stage is None:
            raise RuntimeError(f"No USD stage is open for context '{self._context_name}'")
        texture_input_types = TextureReplacementsValidators.get_texture_input_types(
            texture_paths,
            self._context_name,
            stage=stage,
        )
        for texture_batch, allow_unavailable in (
            (textures, force),
            (expected_current_textures or [], True),
        ):
            for texture in texture_batch:
                TextureReplacementsValidators.is_valid_texture_asset(texture, allow_unavailable)

        edit_layer = target_layer or stage.GetEditTarget().GetLayer()
        prepared_batches = []
        for texture_batch, normalize_paths in (
            (textures, True),
            (expected_current_textures or [], False),
        ):
            replacements = []
            for texture_attr_path, texture_asset_path in texture_batch:
                if texture_asset_path:
                    attr_type = texture_input_types[texture_attr_path]
                    relative_texture_path = str(texture_asset_path)
                    if normalize_paths and not edit_layer.anonymous:
                        relative_texture_path = (
                            _make_relative_url_if_possible(edit_layer.realPath, relative_texture_path)
                            or relative_texture_path
                        )
                    replacements.append(
                        TextureReplacement(Sdf.Path(texture_attr_path), relative_texture_path, attr_type)
                    )
                    continue
                replacements.append(TextureReplacement(Sdf.Path(texture_attr_path), None, None))
            prepared_batches.append(replacements)
        replacements, expected_replacements = prepared_batches

        def verify_expected_replacements() -> None:
            for expected in expected_replacements:
                property_path = expected.property_path
                attribute_spec = edit_layer.GetAttributeAtPath(property_path)
                expected_value = expected.value
                if expected_value is not None and expected.value_type == Sdf.ValueTypeNames.Asset:
                    actual_value = attribute_spec.default if attribute_spec is not None else None
                    actual_url = actual_value.path if isinstance(actual_value, Sdf.AssetPath) else None
                    if edit_layer.anonymous:
                        expected_url = expected_value
                    else:
                        expected_url = Sdf.ComputeAssetPathRelativeToLayer(edit_layer, expected_value)
                        actual_url = (
                            Sdf.ComputeAssetPathRelativeToLayer(edit_layer, actual_url)
                            if actual_url is not None
                            else None
                        )
                    matches = actual_url == expected_url
                    if matches:
                        expected.value = actual_value.path
                    if not matches:
                        raise ValueError(f"Texture target differs from its expected current value: {property_path}")
                    continue
                if expected_value is None:
                    matches = attribute_spec is None
                else:
                    matches = attribute_spec is not None and attribute_spec.default == expected_value
                if not matches:
                    raise ValueError(f"Texture target differs from its expected current value: {property_path}")

        verify_expected_replacements()

        success, _ = commands.execute(
            REPLACE_TEXTURES_COMMAND,
            replacements=replacements,
            target_layer_identifier=edit_layer.identifier,
            expected_replacements=expected_replacements if force else None,
        )
        if not success:
            verify_expected_replacements()
            raise RuntimeError("The texture replacement batch failed")

    def get_valid_texture_inputs(self, texture_input_paths: list[str]) -> list[str]:
        """Filter texture input paths through the canonical shader-input validator.

        Args:
            texture_input_paths: Candidate shader input property paths.

        Returns:
            Accepted paths in their original order.
        """
        valid_inputs = []
        for texture_input_path in texture_input_paths:
            try:
                TextureReplacementsValidators.is_valid_texture_prim(
                    (texture_input_path, None),
                    self._context_name,
                )
            except InvalidTextureInputError:
                continue
            valid_inputs.append(texture_input_path)
        return valid_inputs

    def get_texture_material(self, texture_prim_path: str) -> str | None:
        """
        Get a material prim path from a texture prim attribute's path

        Args:
            texture_prim_path: The prim path to a shader input attribute

        Returns:
            the prim path to the associated material or None if no material is found
        """
        stage = self._context.get_stage()

        # Get the prim path for the shader input
        shader_path = Sdf.Path(texture_prim_path).GetPrimPath()
        # Get all materials in the stage. Materials are linked to their shader via their output
        material_paths = _get_prim_paths(prim_type=_PrimTypes.MATERIALS)

        for material_path in material_paths:
            # Get the outputs for the material
            for output in UsdShade.Material(stage.GetPrimAtPath(material_path)).GetOutputs():
                # Get the connection of the output
                for connection_path in output.GetRawConnectedSourcePaths():
                    # Make sure the output connection points to our shader
                    if Sdf.Path(connection_path).GetPrimPath() == shader_path:
                        return material_path

        # No material is connected to our shader
        return None

    async def get_expected_texture_material_inputs(
        self,
        texture_prim_path: str,
        texture_type: _TextureTypes | str | None = None,
    ) -> list[str]:
        stage = self._context.get_stage()

        shader_path = Sdf.Path(texture_prim_path).GetPrimPath()
        shader_prim = stage.GetPrimAtPath(shader_path)

        # If no file path is provided, get all the valid inputs
        if texture_type is None:
            filter_input_names = _TEXTURE_TYPE_INPUT_MAP.values()
        # If forced_texture_type is set, get the input for forced_texture_type
        elif isinstance(texture_type, _TextureTypes):
            filter_input_names = [_get_texture_type_input_name(texture_type)]
        # Otherwise, get the input for the texture type inferred from the texture name
        else:
            texture_type = _get_ingested_texture_type(texture_type)
            filter_input_names = [_get_texture_type_input_name(texture_type)]

        inputs = set()
        for input_property in _ShaderInfoAPI(shader_prim).get_input_properties():
            if input_property.GetName() in filter_input_names:
                inputs.add(str(shader_path.AppendProperty(input_property.GetName())))

        return list(inputs)

    def get_material_layer_stack(self, path: Sdf.Path):
        """Get the layers that hold a spec of the prim at a path, strongest first."""
        stage = self._context.get_stage()
        prim = stage.GetPrimAtPath(path)
        stacks = prim.GetPrimStack()
        return [stack.layer for stack in stacks]

    def get_materials_from_prim(self, prim, from_reference_layer_path: str = None):
        """Get a material prim's own path, or the material a mesh or subset is bound to; None for an invalid prim."""

        def traverse_instanced_children(_prim):
            for child in _prim.GetFilteredChildren(Usd.PrimAllPrimsPredicate):
                if from_reference_layer_path is not None:
                    stacks = child.GetPrimStack()
                    if from_reference_layer_path not in [stack.layer.realPath for stack in stacks]:
                        yield from traverse_instanced_children(child)
                        continue
                yield child
                yield from traverse_instanced_children(child)

        def get_mat_from_geo(_prim):
            _material = _get_bound_material(_prim)
            if _material:
                return _material.GetPath()
            return None

        if not isinstance(prim, Usd.Prim) or not prim.IsValid():
            return None

        result = []
        if prim.IsA(UsdShade.Material):
            return [prim.GetPath()]
        if prim.IsA(UsdGeom.Subset) or prim.IsA(UsdGeom.Mesh):
            mat_prim = get_mat_from_geo(prim)
            if mat_prim:
                result.append(mat_prim)
        return result

    @staticmethod
    def has_material_override(prims: list[Usd.Prim]) -> bool:
        """Get whether one of the prims is bound to a material that is not under an ancestral reference."""
        for prim in prims:
            rel = prim.GetRelationship(constants.MATERIAL_RELATIONSHIP)
            if not rel.IsValid():
                continue
            targets = rel.GetForwardedTargets()
            for target in targets:
                stage = prim.GetStage()
                if targets and not omni.usd.check_ancestral(stage.GetPrimAtPath(target)):
                    return True
        return False

    def remove_material_overrides(self, prims: list[Usd.Prim]):
        """Remove the material overrides of the prims' corresponding prototype prims, as the material panel does."""
        with omni.kit.undo.group():
            for prim in self.__get_meshes_from_instances(prims):
                if self.has_material_override([prim]):
                    _ToolMaterialCore.remove_material_override(self._context_name, prim)

    def create_material_overrides(self, mdl_file_name: str, prims: list[Usd.Prim]):
        """Give the prims' corresponding prototype prims a new material override, as the material panel does."""
        with omni.kit.undo.group():
            for prim in self.__get_meshes_from_instances(prims):
                if self.has_material_override([prim]):
                    self.remove_material_overrides([prim])
                _ToolMaterialCore.create_new_material_override(
                    self._context_name,
                    constants.MATERIAL_OVERRIDE_PATH.format(prim_node=str(prim.GetPath())),
                    mdl_file_name,
                    mdl_file_name.split(".", maxsplit=1)[0],
                    prim,
                )

    def convert_materials(self, mdl_file_name: str, prims: list[Usd.Prim]):
        """Convert the materials of the prims' corresponding prototype prims, as the material panel does."""
        with omni.kit.undo.group():
            _ToolMaterialCore.convert_materials(
                self.__get_meshes_from_instances(prims),
                mdl_file_name,
                context_name=self._context_name,
            )

    def destroy(self):
        _reset_default_attrs(self)

    @staticmethod
    def _get_material_model(material: Usd.Prim) -> PrimMaterialModel:
        """Describe a material: where it comes from, as the lights' source, and its type, as the material panel's
        convert menu reads it.

        The type is the shader's authored MDL sub-identifier, read without awaiting, so a caller can act on it before
        another request changes the stage.
        """
        if _AssetReplacementsCore.prim_is_from_a_capture_reference(material):
            source = MaterialSource.GAME
        elif omni.usd.check_ancestral(material):
            source = MaterialSource.ASSET
        else:
            source = MaterialSource.PROJECT
        shader = omni.usd.get_shader_from_material(material)
        sub_identifier = shader.GetSourceAssetSubIdentifier("mdl") if shader else None
        return PrimMaterialModel(
            prim_path=str(material.GetPath()),
            source=source,
            translucent=_TRANSLUCENT_BY_SUB_IDENTIFIER.get(sub_identifier),
        )

    @staticmethod
    def _input_matches(entry: MaterialInputModel, words: list[str], textures: bool | None) -> bool:
        """Get whether an input is of the wanted kind and holds every word in its name, label or texture file name."""
        texture = entry.type in VALID_TEXTURE_INPUT_TYPE_NAMES
        if textures is not None and texture != textures:
            return False
        text = f"{Sdf.Path(entry.property_path).name.removeprefix(UsdShade.Tokens.inputs)} {entry.label or ''}"
        if texture and entry.value and isinstance(entry.value, str):
            text += f" {OmniUrl(entry.value).name}"
        text = text.lower()
        return all(word in text for word in words)

    def _require_prototype_inputs(self, property_paths: list[str]) -> None:
        """Refuse shader inputs under the instances root, naming the corresponding asset-side property path when there
        is one.

        A path outside the inputs namespace is left to the input check, which refuses it without an asset-side hint.
        """
        stage = self._context.get_stage()
        for property_path in property_paths:
            path = Sdf.Path(property_path)
            # Placements live under the instances root; an inst_ name elsewhere is an asset-side prim
            if not path.HasPrefix(constants.ROOTNODE_INSTANCES) or not path.name.startswith(UsdShade.Tokens.inputs):
                continue
            prim = stage.GetPrimAtPath(path.GetPrimPath())
            prototype = _get_prototype(prim)
            use = f" Use {prototype.GetPath().AppendProperty(path.name)} instead." if prototype else ""
            raise ValueError(f"Cannot override a placement input: {path}.{use}")

    def __get_meshes_from_instances(self, prims: list[Usd.Prim]) -> list[Usd.Prim]:
        """Get the meshes from the instances."""
        return [prototype for prim in prims if (prototype := _get_prototype(prim))]
