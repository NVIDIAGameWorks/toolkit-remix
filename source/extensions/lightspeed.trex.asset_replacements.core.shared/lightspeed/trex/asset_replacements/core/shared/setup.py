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

from __future__ import annotations

import re
import typing
import uuid
from collections.abc import Callable, Sequence
from contextlib import nullcontext

import carb
import omni.client
import omni.kit.clipboard
import omni.kit.commands
import omni.kit.undo
import omni.usd
from lightspeed.common import constants
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core.data_models import LayerType as _LayerType
from lightspeed.tool.material.core import ToolMaterialCore as _ToolMaterialCore
from lightspeed.trex.utils.common.asset_utils import get_texture_type_input_name as _get_texture_type_attribute
from lightspeed.trex.utils.common.asset_utils import is_asset_ingested as _is_asset_ingested
from lightspeed.trex.utils.common.asset_utils import is_layer_from_capture as _is_layer_from_capture
from lightspeed.trex.utils.common.asset_utils import is_mesh_from_capture as _is_mesh_from_capture
from lightspeed.trex.utils.common.asset_utils import is_texture_from_capture as _is_texture_from_capture
from lightspeed.trex.utils.common.prim_utils import filter_prims_paths as _filter_prims_paths
from lightspeed.trex.utils.common.prim_utils import get_children_prims
from lightspeed.trex.utils.common.prim_utils import get_extended_selection as _get_extended_selection
from lightspeed.trex.utils.common.prim_utils import get_prim_paths as _get_prim_paths
from lightspeed.trex.utils.common.prim_utils import get_prototype as _get_prototype
from lightspeed.trex.utils.common.prim_utils import includes_hash as _includes_hash
from lightspeed.trex.utils.common.prim_utils import is_light as _is_light
from lightspeed.trex.utils.common.prim_utils import is_mesh_asset as _is_mesh_asset
from lightspeed.trex.utils.common.camera import compute_world_range as _compute_world_range
from omni.flux.asset_importer.core.data_models import SUPPORTED_ASSET_EXTENSIONS as _SUPPORTED_ASSET_EXTENSIONS
from omni.flux.asset_importer.core.data_models import SUPPORTED_TEXTURE_EXTENSIONS as _SUPPORTED_TEXTURE_EXTENSIONS
from omni.flux.asset_importer.core.data_models import TextureTypes as _TextureTypes
from omni.flux.utils.common import path_utils as _path_utils
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.flux.utils.common.omni_url import OmniUrl as _OmniUrl
from omni.flux.utils.dialog import ErrorPopup
from omni.kit.usd_undo import UsdLayerUndo as _UsdLayerUndo
from omni.usd.commands import remove_prim_spec as _remove_prim_spec
from pxr import Ar, Gf, Sdf, Usd, UsdGeom, UsdShade, UsdSkel
from pydantic import BaseModel, ConfigDict, ValidationError

if typing.TYPE_CHECKING:
    from lightspeed.trex.selection_tree.widget.selection_tree.model import ItemInstance as _ItemInstance
    from lightspeed.trex.selection_tree.widget.selection_tree.model import (
        ItemReferenceFile as _ItemReferenceFile,
    )

from .data_models import (
    AppendReferenceRequestModel,
    AssetReplacementsValidators,
    AssetType,
    DefaultAssetDirectory,
    DirectoryResponseModel,
    FilePathsResponseModel,
    FramePrimsRequestModel,
    GetAvailableAssetsQueryModel,
    GetPrimsQueryModel,
    GetReferencesQueryModel,
    GetTexturesQueryModel,
    PrimInstancesPathParamModel,
    PrimPathsResponseModel,
    ExistingPrimPathParamModel,
    PrimTexturesPathParamModel,
    PrimXformResponseModel,
    ReferenceResponseModel,
    ReplaceReferenceRequestModel,
    SetPrimXformRequestModel,
    SetSelectionPathParamModel,
    SetSelectionRequestModel,
    TexturesResponseModel,
)
from .skeleton import (
    SkeletonAutoRemappingError,
    SkeletonDefinitionError,
    SkeletonReplacementBinding,
    author_binding_to_skel,
    clear_skel_root_type,
    path_names_only,
    repair_skinned_replacement_scale,
)

_DEFAULT_PRIM_TAG = "<Default Prim>"


def _get_reference_file(reference: Sdf.Reference, layer: Sdf.Layer) -> str:
    """Get the file a reference resolves to in the bound resolver context, or its path anchored to the layer if none."""
    anchored = layer.ComputeAbsolutePath(reference.assetPath)
    return str(Ar.GetResolver().Resolve(anchored)) or anchored


class _LightClipboardModel(BaseModel):
    """Represent a serialized copied-light clipboard payload."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    context_name: str
    root_layer_identifier: str
    session_layer_identifier: str
    source_prim_path: str


class Setup:
    def __init__(self, context_name: str):
        self._default_attr = {
            "_context_name": None,
            "_context": None,
            "_layer_manager": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)
        self._context_name = context_name
        self._context = omni.usd.get_context(context_name)
        self._layer_manager = _LayerManagerCore(context_name=context_name)

    def can_copy_light(self, source_prim_path: Sdf.Path | str) -> bool:
        """Return whether a path identifies an added light."""
        return self._get_copyable_light(source_prim_path) is not None

    def copy_light_to_clipboard(self, source_prim_path: Sdf.Path | str) -> bool:
        """Copy an added light path and its stage identity to the clipboard."""
        source_prim = self._get_copyable_light(source_prim_path)
        if not source_prim:
            carb.log_warn(f"Could not copy light '{source_prim_path}': the source is invalid or not an added light.")
            return False

        stage = source_prim.GetStage()
        source_path = str(source_prim.GetPath())
        omni.kit.clipboard.copy(
            _LightClipboardModel(
                context_name=self._context_name,
                root_layer_identifier=stage.GetRootLayer().identifier,
                session_layer_identifier=stage.GetSessionLayer().identifier,
                source_prim_path=source_path,
            ).model_dump_json()
        )
        carb.log_info(f"Copied light '{source_path}' to the clipboard.")
        return True

    def can_paste_light_from_clipboard(self, dest_prim_path: Sdf.Path | str) -> bool:
        """Return whether the copied light can be pasted under a mesh asset."""
        return self._get_light_clipboard_prims(dest_prim_path) is not None

    def paste_light_from_clipboard(self, dest_prim_path: Sdf.Path | str) -> str | None:
        """Duplicate the copied light under a mesh asset."""
        prims = self._get_light_clipboard_prims(dest_prim_path)
        if not prims:
            carb.log_warn(f"Could not paste light to '{dest_prim_path}': the clipboard or destination is invalid.")
            return None
        source_prim, dest_prim = prims
        stage = self._context.get_stage()
        new_path = omni.usd.get_stage_next_free_path(
            stage, str(dest_prim.GetPath().AppendChild(source_prim.GetName())), False
        )
        success, _ = omni.kit.commands.execute(
            "CopyPrimCommand",
            path_from=str(source_prim.GetPath()),
            path_to=new_path,
            combine_layers=True,
            usd_context_name=self._context_name,
        )
        if not success:
            carb.log_warn(f"Failed to paste light '{source_prim.GetPath()}' to '{new_path}'.")
            return None
        carb.log_info(f"Pasted light '{source_prim.GetPath()}' to '{new_path}'.")
        return new_path

    def _get_light_clipboard_prims(self, dest_prim_path: Sdf.Path | str) -> tuple[Usd.Prim, Usd.Prim] | None:
        """Return validated source-light and destination-mesh prims."""
        stage = self._context.get_stage()
        if not stage:
            return None
        try:
            payload = _LightClipboardModel.model_validate_json(omni.kit.clipboard.paste())
        except (TypeError, ValidationError):
            return None

        if (
            payload.context_name != self._context_name
            or payload.root_layer_identifier != stage.GetRootLayer().identifier
            or payload.session_layer_identifier != stage.GetSessionLayer().identifier
        ):
            return None

        source_prim = self._get_copyable_light(payload.source_prim_path)
        dest_prim = stage.GetPrimAtPath(str(dest_prim_path))
        if not source_prim or not dest_prim:
            return None

        source_prim = _get_prototype(source_prim) or source_prim
        dest_mesh_prim = self._get_mesh_asset_prim(dest_prim)
        if not dest_mesh_prim or self._get_mesh_asset_prim(source_prim) == dest_mesh_prim:
            return None
        return source_prim, dest_mesh_prim

    def _get_copyable_light(self, prim_path: Sdf.Path | str) -> Usd.Prim | None:
        """Return an added light prim, if the path identifies one."""
        stage = self._context.get_stage()
        prim = stage.GetPrimAtPath(str(prim_path)) if stage else None
        if not prim or not _is_light(prim) or self.prim_is_from_a_capture_reference(prim):
            return None
        return prim

    @staticmethod
    def _get_mesh_asset_prim(prim: Usd.Prim) -> Usd.Prim | None:
        """Return the prototype mesh asset containing a prim."""
        prim = _get_prototype(prim)
        while prim and prim.IsValid():
            if _is_mesh_asset(prim):
                return prim
            prim = prim.GetParent()
        return None

    # DATA MODEL FUNCTIONS

    def select_prim_paths_with_data_model(self, body: SetSelectionPathParamModel | SetSelectionRequestModel):
        self.select_prim_paths(body.prim_paths)

    def frame_prim_paths_with_data_model(self, body: FramePrimsRequestModel):
        """Frame prims in this context's viewport, through the event that the Focus in Viewport action fires.

        Args:
            body: The prims to frame.

        Raises:
            ValueError: If no viewport shows this context, as in the headless app.
            RuntimeError: If the viewport could not move its camera.
        """
        answers = _get_event_manager_instance().call_global_custom_event(
            constants.GlobalEventNames.VIEWPORT_FRAME_PRIMS_REQUEST.value, body.prim_paths, self._context_name
        )
        # No answer comes from the headless app; None comes from the window when no viewport shows this context.
        frame_results = [framed for framed in answers if framed is not None]
        if not frame_results:
            raise ValueError("Nothing was framed: no viewport shows the project. The headless Toolkit has none.")
        if not any(frame_results):
            raise RuntimeError(
                "Nothing was framed: the viewport could not move its camera. See the Kit log for the cause."
            )

    def get_prim_paths_with_data_model(self, query: GetPrimsQueryModel) -> PrimPathsResponseModel:
        prim_paths = []

        selection = None
        if query.return_selection:
            selection = (
                _get_extended_selection(context_name=self._context_name)
                if query.extended_selection
                else self.get_selected_prim_paths()
            )
            if not query.extended_selection and query.prim_types is None:
                # The type filters below keep only asset-side prims: keep every selected prim, instances included.
                return PrimPathsResponseModel(
                    prim_paths=_filter_prims_paths(
                        lambda prim: _includes_hash(prim, query.prim_hashes),
                        prim_paths=selection,
                        filter_session_prims=query.filter_session_prims,
                        layer_id=query.layer_identifier,
                        exists=query.exists,
                        context_name=self._context_name,
                    )
                )

        for prim_type in query.prim_types if query.prim_types is not None else [None]:
            prim_paths += _get_prim_paths(
                prim_hashes=query.prim_hashes,
                prim_type=prim_type,
                selection=selection,
                filter_session_prims=query.filter_session_prims,
                layer_id=query.layer_identifier,
                exists=query.exists,
                context_name=self._context_name,
            )

        return PrimPathsResponseModel(prim_paths=prim_paths)

    def get_instances_with_data_model(self, params: PrimInstancesPathParamModel) -> PrimPathsResponseModel:
        return PrimPathsResponseModel(prim_paths=list(self.get_instances_from_mesh_path(params.prim_path)))

    def get_textures_with_data_model(
        self, params: PrimTexturesPathParamModel, query: GetTexturesQueryModel
    ) -> TexturesResponseModel:
        return TexturesResponseModel(
            textures=self.get_textures_from_material_path(
                params.prim_path,
                texture_types=(
                    {_TextureTypes[texture_type.value] for texture_type in query.texture_types}
                    if query.texture_types
                    else None
                ),
            )
        )

    def get_reference_with_data_model(
        self, params: ExistingPrimPathParamModel, query: GetReferencesQueryModel | None = None
    ) -> ReferenceResponseModel:
        query = query or GetReferencesQueryModel()
        stage = omni.usd.get_context(self._context_name).get_stage()
        holder, references = AssetReplacementsValidators.get_prim_references(
            params.prim_path, self._context_name, stage=stage
        )
        held = [(holder.GetPath(), references)]
        if query.include_children:
            prim = stage.GetPrimAtPath(params.prim_path)
            # An instance's parts come from its model: an instanceable instance shows none, and its own prims are not parts
            for child in (_get_prototype(prim) or prim).GetChildren():
                if not child.HasAuthoredReferences():
                    continue
                holder, references = AssetReplacementsValidators.get_prim_references(
                    str(child.GetPath()), self._context_name, stage=stage
                )
                part = prim.GetPath().AppendChild(child.GetName())
                # A child whose references did not compose reports the prim above it, which is already listed, and an
                # instance that selects another variant than its model does not compose every child of it
                if holder == child and stage.GetPrimAtPath(part):
                    held.append((part, references))
        # A search path anchors to itself, so only the stage's resolver finds its file
        with Ar.ResolverContextBinder(stage.GetPathResolverContext()):
            return ReferenceResponseModel(
                reference_paths=[
                    (
                        str(holder),
                        (
                            _get_reference_file(ref, layer) if query.absolute_paths else str(ref.assetPath),
                            layer.identifier,
                        ),
                    )
                    for holder, references in held
                    for ref, layer in references
                ]
            )

    def replace_reference_with_data_model(
        self, params: ExistingPrimPathParamModel, body: ReplaceReferenceRequestModel
    ) -> ReferenceResponseModel:
        self._layer_manager.require_replacement_edit_target()
        with omni.kit.undo.group():
            stage = self._context.get_stage()
            edit_target_layer = stage.GetEditTarget().GetLayer()

            introducing_prim, references = AssetReplacementsValidators.get_prim_references(
                params.prim_path, self._context_name
            )
            prim_path = introducing_prim.GetPath()

            if body.existing_asset_layer_id and body.existing_asset_file_path:
                current_layer = Sdf.Layer.FindOrOpen(str(body.existing_asset_layer_id))
                current_ref = Sdf.Reference(
                    assetPath=_OmniUrl(body.existing_asset_file_path).path, primPath=str(params.prim_path)
                )
            else:
                current_ref, current_layer = references[0]

            reference, child_prim_path = self.replace_reference(
                stage,
                prim_path,
                current_ref,
                current_layer,
                self.switch_ref_abs_to_rel_path(stage, str(body.asset_file_path)),
                edit_target_layer,
                remove_if_remix_ref=False,
                create_if_remix_ref=False,
                use_undo_group=False,
            )

        return ReferenceResponseModel(
            reference_paths=[(str(child_prim_path), (str(reference.assetPath), edit_target_layer.identifier))]
        )

    def append_reference_with_data_model(
        self, params: ExistingPrimPathParamModel, body: AppendReferenceRequestModel
    ) -> ReferenceResponseModel:
        self._layer_manager.require_replacement_edit_target()
        with omni.kit.undo.group():
            stage = self._context.get_stage()
            edit_target_layer = stage.GetEditTarget().GetLayer()
            introducing_prim, _ = AssetReplacementsValidators.get_prim_references(params.prim_path, self._context_name)

            reference, child_prim_path = self.add_new_reference(
                stage,
                introducing_prim.GetPath(),
                self.switch_ref_abs_to_rel_path(stage, str(body.asset_file_path)),
                self.get_ref_default_prim_tag(),
                edit_target_layer,
            )

        return ReferenceResponseModel(
            reference_paths=[(str(child_prim_path), (str(reference.assetPath), edit_target_layer.identifier))]
        )

    def get_default_output_directory_with_data_model(
        self, directory: DefaultAssetDirectory = DefaultAssetDirectory.INGESTED
    ) -> DirectoryResponseModel:
        stage = self._context.get_stage()
        if not stage:
            raise ValueError("No stage is currently loaded.")
        root_layer = stage.GetRootLayer()
        if root_layer.anonymous:
            raise ValueError("No project is currently loaded.")

        project_url = _OmniUrl(root_layer.realPath)
        output_directory = _OmniUrl(project_url.parent_url) / directory.value

        return DirectoryResponseModel(directory_path=str(output_directory))

    def get_available_assets_with_data_model(
        self, directory: DefaultAssetDirectory, query: GetAvailableAssetsQueryModel = None
    ) -> FilePathsResponseModel:
        output_directory = self.get_default_output_directory_with_data_model(directory)
        if not output_directory:
            return FilePathsResponseModel(file_paths=[])

        # List of file paths that match the criteria
        file_paths = []

        # Get all files recursively
        def recursive_list_files(dir_path: str) -> list[str]:
            result = []

            for entry in _OmniUrl(dir_path).iterdir():
                if entry.is_directory:
                    # Recursively get files from subdirectories
                    result.extend(recursive_list_files(str(entry)))
                else:
                    # Add file to results
                    result.append(str(entry))

            return result

        all_files = recursive_list_files(str(output_directory.directory_path))

        # Filter files based on directory type and query.asset_type
        if directory == DefaultAssetDirectory.INGESTED:
            if not query or not query.asset_type or query.asset_type == AssetType.ANY:
                # Return models and textures
                file_paths = [f for f in all_files if _OmniUrl(f).suffix.lower() in {".dds", *constants.USD_EXTENSIONS}]
            elif query.asset_type == AssetType.MODELS:
                # Return only USD files
                file_paths = [f for f in all_files if _OmniUrl(f).suffix.lower() in constants.USD_EXTENSIONS]
            elif query.asset_type == AssetType.TEXTURES:
                # Return only DDS files
                file_paths = [f for f in all_files if _OmniUrl(f).suffix.lower() == ".dds"]
        elif directory == DefaultAssetDirectory.MODELS:
            # Return only supported model files
            file_paths = [f for f in all_files if _OmniUrl(f).suffix.lower() in _SUPPORTED_ASSET_EXTENSIONS]
        elif directory == DefaultAssetDirectory.TEXTURES:
            # Return only supported texture files
            file_paths = [f for f in all_files if _OmniUrl(f).suffix.lower() in _SUPPORTED_TEXTURE_EXTENSIONS]

        return FilePathsResponseModel(file_paths=file_paths)

    def get_xform_with_data_model(self, params: ExistingPrimPathParamModel) -> PrimXformResponseModel:
        stage = self._context.get_stage()
        prim = stage.GetPrimAtPath(params.prim_path)
        xformable = UsdGeom.Xformable(prim)
        if not xformable:
            raise ValueError(f"{params.prim_path} has no transform")
        scale, rotate, _, translate = omni.usd.get_local_transform_SRT(prim, Usd.TimeCode.Default())
        bounds = _compute_world_range(stage, [params.prim_path])
        path = prim.GetPath()
        instance = (
            path.GetPrefixes()[2]
            if path.HasPrefix(constants.ROOTNODE_INSTANCES) and path.pathElementCount > 2
            else None
        )
        model = self._get_mesh_asset_prim(stage.GetPrimAtPath(instance) if instance else prim)
        return PrimXformResponseModel(
            translate=list(translate),
            rotate=list(rotate),
            scale=list(scale),
            world_position=list(xformable.ComputeLocalToWorldTransform(Usd.TimeCode.Default()).ExtractTranslation()),
            world_bounds=None
            if bounds is None
            else {"minimum": list(bounds.GetMin()), "maximum": list(bounds.GetMax())},
            instance_path=str(instance) if instance else None,
            model_path=str(model.GetPath()) if model else None,
        )

    def set_xform_with_data_model(
        self, params: ExistingPrimPathParamModel, body: SetPrimXformRequestModel
    ) -> PrimXformResponseModel:
        self.set_prim_xform(params.prim_path, body.translate, body.rotate, body.scale, body.world_space)
        return self.get_xform_with_data_model(params)

    # TRADITIONAL FUNCTIONS

    def get_children_from_prim(
        self,
        prim,
        from_reference_layer_path: str = None,
        level: int | None = None,
        skip_remix_ref: bool = False,
        only_prim_not_from_ref: bool = False,
    ):
        return get_children_prims(
            prim,
            from_reference_layer_path=from_reference_layer_path,
            level=level,
            skip_remix_ref=skip_remix_ref,
            only_prim_not_from_ref=only_prim_not_from_ref,
        )

    def get_instances_from_mesh_path(self, prim_path: str) -> set[str]:
        """Map a mesh path to its capture instances in the stage."""

        def is_capture_instance(prim: Usd.Prim) -> bool:
            if not prim.GetName().startswith(constants.INSTANCE_NAME_PREFIX):
                return False
            path = str(prim.GetPath())
            match = constants.COMPILED_REGEX_MESH_TO_INSTANCE_SUB.match(path)
            return bool(match and match[3] == constants.INSTANCE_NAME_PREFIX and match.end() == len(path))

        instance_paths = _filter_prims_paths(is_capture_instance, context_name=self._context_name)
        return set(self.get_instance_from_mesh([prim_path], instance_paths))

    def get_textures_from_material_path(
        self, prim_path: str, texture_types: set[_TextureTypes] | None
    ) -> list[tuple[str, str]]:
        textures = []

        asset_prim = self._context.get_stage().GetPrimAtPath(prim_path)
        if not asset_prim:
            return textures

        if asset_prim.IsA(UsdShade.Shader):
            shader_prim = asset_prim
        else:
            shader_prim = omni.usd.get_shader_from_material(asset_prim, get_prim=True)
        if not shader_prim:
            return textures

        shader = UsdShade.Shader(shader_prim)
        if not shader:
            return textures

        texture_type_names = None
        if texture_types is not None:
            texture_type_names = [_get_texture_type_attribute(texture_type) for texture_type in texture_types]

        for shader_input in shader.GetInputs():
            # Make sure the input matches the filter if set
            if texture_type_names is not None and shader_input.GetFullName() not in texture_type_names:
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
                texture_asset_path = _path_utils.get_asset_path_for_attribute(shader_input.GetAttr(), texture_value)
            except ValueError:
                continue
            # Make sure the asset is a supported texture
            if _OmniUrl(texture_asset_path).suffix.lower() not in _SUPPORTED_TEXTURE_EXTENSIONS:
                continue
            # Store the texture property and the asset path
            textures.append((str(shader_input.GetAttr().GetPath()), str(texture_asset_path)))

        return textures

    def select_child_from_instance_item_and_ref(
        self,
        stage,
        from_prim,
        from_reference_layer_path,
        instance_items: list[_ItemInstance],
        only_xformable: bool = False,
        only_imageable: bool = False,
        filter_scope_prim_without_imageable: bool = False,
    ):
        """
        Select the first prim of a ref corresponding to the selected instance items
        """
        selection = []
        for item in instance_items:
            prim = stage.GetPrimAtPath(item.path)
            if not prim.IsValid():
                continue

            # it can happen that we added the same reference multiple time. But USD can't do that.
            # As a workaround, we had to create a xform child and add the reference to it.
            # Check the children and find the attribute that define that
            to_break = False
            for child in prim.GetChildren():
                is_remix_ref = child.GetAttribute(constants.IS_REMIX_REF_ATTR)
                if is_remix_ref.IsValid():
                    proto_children = self.get_corresponding_prototype_prims([child])
                    for proto_child in proto_children:
                        if proto_child == str(from_prim.GetPath()):
                            prim = child
                            to_break = True
                            break
                if to_break:
                    break

            children = self.get_children_from_prim(
                prim, from_reference_layer_path=self.switch_ref_rel_to_abs_path(stage, from_reference_layer_path)
            )
            if only_xformable:
                # get the first xformable from the list
                children = self.filter_xformable_prims(children)
            if only_imageable:
                # get the first xformable from the list
                children = self.filter_imageable_prims(children)
            if filter_scope_prim_without_imageable:
                scope_without = self.get_scope_prims_without_imageable_children(children)
                children = [child for child in children if child not in scope_without]
            # select the first children
            if children:
                selection.append(str(children[0].GetPath()))

        if selection:
            self.select_prim_paths(selection)
        return selection

    def get_next_xform_children(self, prim, from_reference_layer_path: str = None) -> list[Usd.Prim]:
        children_prims = prim.GetChildren()
        if not children_prims:
            return []
        if from_reference_layer_path is not None:
            children_prims2 = []
            for child in children_prims:
                stacks = child.GetPrimStack()
                if from_reference_layer_path in [stack.layer.realPath for stack in stacks]:
                    children_prims2.append(child)
        else:
            children_prims2 = list(children_prims)
        if not children_prims2:
            return []
        xformable_prims = self.filter_xformable_prims(children_prims2)
        if xformable_prims:
            return xformable_prims
        # if not children, check if the sub children is a xform
        result = []
        for children_prim in children_prims2:
            result.extend(self.get_next_xform_children(children_prim))
        return result

    @staticmethod
    def prim_is_from_a_capture_reference(
        prim: Usd.Prim,
        capture_layer_cache: dict[str, bool] | None = None,
    ) -> bool:
        """Return whether a prim stack contains a layer from the capture.

        Args:
            prim: Prim whose stack is inspected.
            capture_layer_cache: Optional caller-owned read-through cache keyed by each layer's exact ``realPath``.
                Cache misses are added in place; ``None`` uses uncached traversal.

        Returns:
            Whether the prim stack contains a capture layer.
        """
        stacks = prim.GetPrimStack()
        if stacks:
            for stack in stacks:
                layer_path = stack.layer.realPath
                if capture_layer_cache is None:
                    is_capture_layer = _is_layer_from_capture(layer_path)
                else:
                    is_capture_layer = capture_layer_cache.get(layer_path)
                    if is_capture_layer is None:
                        is_capture_layer = _is_layer_from_capture(layer_path)
                        capture_layer_cache[layer_path] = is_capture_layer
                if is_capture_layer:
                    return True
        return False

    def filter_xformable_prims(self, prims: list[Usd.Prim]) -> list[Usd.Prim]:
        return [prim for prim in prims if UsdGeom.Xformable(prim)]

    def filter_scope_prims(self, prims: list[Usd.Prim]) -> list[Usd.Prim]:
        return [prim for prim in prims if UsdGeom.Scope(prim)]

    def filter_imageable_prims(self, prims: list[Usd.Prim]) -> list[Usd.Prim]:
        return [prim for prim in prims if UsdGeom.Imageable(prim) or prim.IsA(UsdGeom.Subset)]

    @staticmethod
    def get_corresponding_prototype_prims(prims) -> list[str]:
        """Give a list of instance prims (inst_123456789/*), and get the corresponding prims inside the prototypes
        (mesh_123456789/*)"""
        paths = []
        for prim in prims:
            prototype = _get_prototype(prim)
            if prototype:
                paths.append(str(prototype.GetPath()))
        return paths

    def get_corresponding_prototype_prims_from_path(self, paths) -> list[str]:
        """Give a list of instance prims (inst_123456789/*), and get the corresponding prims inside the prototypes
        (mesh_123456789/*)"""
        stage = self._context.get_stage()
        prims = [stage.GetPrimAtPath(path) for path in paths]
        return self.get_corresponding_prototype_prims(prims)

    def remove_prim_overrides(self, prim_path: Sdf.Path | str):
        # Recursively remove prim specs from given layer and all its sublayers
        def remove_prim_specs_recursive(layer, prim_spec_paths):
            for prim_spec_path in prim_spec_paths:
                if layer.GetPrimAtPath(prim_spec_path):
                    omni.kit.commands.execute(
                        "RemovePrimSpecCommand",
                        layer_identifier=layer.identifier,
                        prim_spec_path=prim_spec_path,
                        usd_context=self._context_name,
                    )
            for sublayer_path in layer.subLayerPaths:
                sublayer = Sdf.Layer.FindOrOpen(layer.ComputeAbsolutePath(sublayer_path))
                if sublayer:
                    remove_prim_specs_recursive(sublayer, prim_spec_paths)

        # Get the root-level replacement layer
        replacement_layer = self._layer_manager.get_layer_of_type(_LayerType.replacement)
        if not replacement_layer:
            return

        # Since we're expecting a mesh prim, make sure to grab the related material prims
        material_prims = _ToolMaterialCore.get_materials_from_prim_paths([prim_path], self._context_name) or []
        material_prim_paths = [m.GetPath() for m in material_prims]

        with omni.kit.undo.group():
            remove_prim_specs_recursive(replacement_layer, [prim_path, *material_prim_paths])

            # Select the first child because selecting the prim_path isn't selectable in the UI
            stage = self._context.get_stage()
            prim = stage.GetPrimAtPath(prim_path)
            if not prim:
                return
            children = prim.GetChildren()
            if not children:
                return
            self.select_prim_paths([str(children[0].GetPath())])

    def remove_prim_reference_overrides(self, prim_path: Sdf.Path | str) -> None:
        """Remove only reference arc overrides from replacement layers for the given prim.

        Unlike ``remove_prim_overrides`` which removes the entire prim spec,
        this method preserves attribute opinions, relationships, and metadata
        while clearing reference list edits.
        """
        replacement_layer = self._layer_manager.get_layer_of_type(_LayerType.replacement)
        if not replacement_layer:
            return

        material_prims = _ToolMaterialCore.get_materials_from_prim_paths([prim_path], self._context_name) or []
        material_prim_paths = [m.GetPath() for m in material_prims]
        prim_spec_paths = [prim_path, *material_prim_paths]

        with omni.kit.undo.group():
            stack = [replacement_layer]
            while stack:
                layer = stack.pop()
                for prim_spec_path in prim_spec_paths:
                    omni.kit.commands.execute(
                        "ClearReferenceListEditsCommand",
                        layer_identifier=layer.identifier,
                        prim_spec_path=str(prim_spec_path),
                    )
                for sublayer_path in layer.subLayerPaths:
                    sublayer = Sdf.Layer.FindOrOpen(layer.ComputeAbsolutePath(sublayer_path))
                    if sublayer:
                        stack.append(sublayer)

    def copy_replacement_overrides_to_path(
        self,
        source_prim_path: Sdf.Path | str,
        dest_prim_path: Sdf.Path | str,
    ) -> None:
        """
        Copy replacement-layer override specs for a prim and all its descendants
        from source_prim_path to dest_prim_path, across the replacement layer and
        all its sublayers.

        CopyPrimCommand already handles the root prim's overrides. This method
        fills the gap for child prims whose override specs in the replacement
        layer are not included by the default duplicate_layers=False copy.
        Both attribute overrides and relationship overrides (e.g. material:binding)
        are copied.
        """
        replacement_layer = self._layer_manager.get_layer_of_type(_LayerType.replacement)
        if not replacement_layer:
            return

        source_path = Sdf.Path(str(source_prim_path))
        dest_path = Sdf.Path(str(dest_prim_path))

        stage = self._context.get_stage()
        source_prim = stage.GetPrimAtPath(source_path)
        if not source_prim:
            return

        # GetChildren returns direct children only. For each child, include
        # it and all of its descendants so every override spec is covered.
        prim_paths = [p.GetPath() for child in source_prim.GetChildren() for p in Usd.PrimRange(child)]

        self._copy_overrides_in_layer(
            stage,
            replacement_layer,
            source_path,
            dest_path,
            prim_paths,
        )
        self._copy_material_overrides(
            stage,
            replacement_layer,
            source_path,
            dest_path,
            prim_paths,
        )

    @staticmethod
    def _copy_overrides_in_layer(
        stage: Usd.Stage,
        layer: Sdf.Layer,
        source_path: Sdf.Path,
        dest_path: Sdf.Path,
        prim_paths: list[Sdf.Path],
    ) -> None:
        """
        Copy prim specs for replacement overrides from under *source_path* to under *dest_path*
        within the same physical *layer*, for each path in *prim_paths* that has a prim spec in
        *layer*, then recurse into *layer*'s sublayers.

        For each remapped pair ``old_path`` → ``new_path`` (via ``ReplacePrefix``), requires valid
        source and destination prims on *stage*. Under ``Usd.EditContext(stage)``, ensures each
        attribute on the source prim has a matching attribute definition on the destination prim
        (creating it when missing), then runs ``Sdf.CopySpec(layer, old_path, layer, new_path)`` to
        copy the subtree of specs at *old_path* to *new_path* **in that same layer** (not the stage
        edit target).

        Args:
            stage: Stage used to resolve prims and author attribute values.
            layer: Layer or sublayer to scan for ``GetPrimAtPath`` specs.
            source_path: The source prim path prefix to copy overrides from.
            dest_path: The destination prim path prefix to copy overrides to.
            prim_paths: The prim paths whose specs should be remapped.
        """
        # Find which prim paths have specs in this layer.
        paths_with_specs = [p for p in prim_paths if layer.GetPrimAtPath(p)]
        target_layer = stage.GetEditTarget().GetLayer()

        if paths_with_specs:
            for old_path in paths_with_specs:
                new_path = old_path.ReplacePrefix(source_path, dest_path)
                if old_path == new_path:
                    continue
                old_prim = stage.GetPrimAtPath(old_path)
                new_prim = stage.GetPrimAtPath(new_path)
                if not old_prim or not old_prim.IsValid() or not new_prim or not new_prim.IsValid():
                    continue
                with Usd.EditContext(stage):
                    for attr in old_prim.GetAttributes():
                        if not attr or not attr.IsValid():
                            continue
                        name = attr.GetName()
                        if not name:
                            continue
                        dst_attr = new_prim.GetAttribute(name)
                        if not dst_attr or not dst_attr.IsValid():
                            dst_attr = new_prim.CreateAttribute(
                                name,
                                attr.GetTypeName(),
                                custom=attr.IsCustom(),
                            )
                            dst_attr.SetVariability(attr.GetVariability())
                    Sdf.CopySpec(layer, old_path, target_layer, new_path)

        # Recurse into sublayers
        for sub_path in layer.subLayerPaths:
            sublayer = Sdf.Layer.FindOrOpen(layer.ComputeAbsolutePath(sub_path))
            if sublayer:
                Setup._copy_overrides_in_layer(stage, sublayer, source_path, dest_path, prim_paths)

    @staticmethod
    def _copy_material_overrides(
        stage: Usd.Stage,
        layer: Sdf.Layer,
        source_path: Sdf.Path,
        dest_path: Sdf.Path,
        prim_paths: list[Sdf.Path],
    ) -> None:
        """
        Copy relationship overrides from source_path to dest_path for each path in prim_paths,
        scanning *layer* and recursing into sublayers.

        Only relationships explicitly authored in *layer* are copied — base-file bindings coming
        from referenced assets are not touched.  Targets that live inside the source prim's
        sub-hierarchy are remapped to the dest prefix; targets that point elsewhere (e.g. shared
        Remix materials under ``/RootNode/Looks/``) are copied as-is.

        Only targets authored in *layer*'s own relationship spec are written — not the full
        composed target set from the stage.  ``Sdf.PathListOp.explicitItems`` covers a
        full-replace override; ``prependedItems`` covers an additive override.  Either
        represents what the replacement layer explicitly authored, excluding base-asset bindings
        that were not overridden.

        Args:
            stage: Stage used to check dest prim validity.
            layer: Layer or sublayer to scan for relationship specs.
            source_path: The source prim path prefix to copy overrides from.
            dest_path: The destination prim path prefix to copy overrides to.
            prim_paths: The prim paths whose relationship specs should be remapped.
        """
        for old_path in prim_paths:
            prim_spec = layer.GetPrimAtPath(old_path)
            if not prim_spec:
                continue

            new_path = old_path.ReplacePrefix(source_path, dest_path)
            if new_path == old_path:
                continue

            dest_prim = stage.GetPrimAtPath(new_path)
            if not dest_prim or not dest_prim.IsValid():
                continue

            for rel_spec in prim_spec.relationships:
                rel_name = rel_spec.name

                # Read only the targets authored in this layer's spec, not the full composed set
                # from the stage. explicitItems = full-replace override (takes precedence);
                # prependedItems = additive override. Both represent only what this layer
                # overrides, excluding base-asset bindings the replacement layer did not author.
                target_list = rel_spec.targetPathList
                layer_targets = list(target_list.explicitItems) or list(target_list.prependedItems) + list(
                    target_list.appendedItems
                )
                if not layer_targets:
                    continue

                # Remap targets inside the source sub-hierarchy; leave external paths unchanged.
                remapped_targets = [
                    t.ReplacePrefix(source_path, dest_path) if t.HasPrefix(source_path) else t for t in layer_targets
                ]

                dest_rel = dest_prim.GetRelationship(rel_name)
                if not dest_rel or not dest_rel.IsValid():
                    dest_rel = dest_prim.CreateRelationship(rel_name, custom=False)

                omni.kit.commands.execute(
                    "SetRelationshipTargetsCommand",
                    relationship=dest_rel,
                    targets=remapped_targets,
                )

        # Recurse into sublayers
        for sub_path in layer.subLayerPaths:
            sublayer = Sdf.Layer.FindOrOpen(layer.ComputeAbsolutePath(sub_path))
            if sublayer:
                Setup._copy_material_overrides(stage, sublayer, source_path, dest_path, prim_paths)

    def get_selected_prim_paths(self) -> list[str]:
        return self._context.get_selection().get_selected_prim_paths()

    def select_prim_paths(self, paths: list[str], current_selection: list[str] = None):
        if current_selection is None:
            current_selection = self.get_selected_prim_paths()
        if set(paths) != set(current_selection):
            omni.kit.commands.execute(
                "SelectPrims", old_selected_paths=current_selection, new_selected_paths=paths, expand_in_stage=True
            )

    def get_prim_from_ref_items(
        self,
        ref_items: list[_ItemReferenceFile],
        parent_items: list[_ItemInstance | _ItemReferenceFile],
        only_xformable: bool = False,
        only_imageable: bool = False,
        level: int | None = None,
        skip_remix_ref: bool = False,
    ) -> list[Usd.Prim]:
        """
        Get xformables prim that comes from the reference item and are children of the parent items.
        """
        if not ref_items:
            return []
        selected_prims = [item.prim for item in parent_items]
        if not selected_prims:
            return []
        # TODO: select only the first selection for now, and select the material that match the selected usd ref
        # path
        selected_refs = [item.ref for item in ref_items]
        selected_layers = [item.layer for item in ref_items]
        reference_path = omni.client.normalize_url(selected_layers[0].ComputeAbsolutePath(selected_refs[0].assetPath))
        children_prims = self.get_children_from_prim(
            selected_prims[0], from_reference_layer_path=reference_path, level=level, skip_remix_ref=skip_remix_ref
        )
        if not children_prims:
            return []
        if only_xformable:
            # get the first xformable from the list
            children_prims = self.filter_xformable_prims(children_prims)
        if only_imageable:
            # get the first xformable from the list
            children_prims = self.filter_imageable_prims(children_prims)
        return children_prims

    def get_scope_prims_without_imageable_children(self, prims) -> list[Usd.Prim]:
        """Return scopes without Imageable or Subset descendants."""
        result = []
        for scope in self.filter_scope_prims(prims):
            descendants = iter(Usd.PrimRange(scope, Usd.PrimAllPrimsPredicate))
            next(descendants)
            if not any(UsdGeom.Imageable(child) or child.IsA(UsdGeom.Subset) for child in descendants):
                result.append(scope)
        return result

    @staticmethod
    def texture_path_is_from_capture(path: str) -> bool:
        return _is_texture_from_capture(path)

    @staticmethod
    def ref_path_is_from_capture(path: str) -> bool:
        return _is_mesh_from_capture(path)

    @staticmethod
    def was_the_asset_ingested(path: str, ignore_invalid_paths: bool = True) -> bool:
        return _is_asset_ingested(path, ignore_invalid_paths)

    def asset_is_in_project_dir(self, path: str, layer: Sdf.Layer, include_deps_dir: bool = False) -> bool:
        # get asset, root, and deps urls
        prim_path = layer.ComputeAbsolutePath(path)
        prim_path_url = omni.client.normalize_url(prim_path)
        prim_path_str = prim_path_url.lower()

        root_path_url = _OmniUrl(_OmniUrl(self._context.get_stage_url()).parent_url)
        root_path_str = omni.client.normalize_url(str(root_path_url))
        root_path_str = root_path_str.lower()

        deps_path_url = root_path_url / constants.REMIX_DEPENDENCIES_FOLDER
        deps_path_url = omni.client.normalize_url(str(deps_path_url))
        deps_path_str = deps_path_url.lower()

        # return true if the asset is in proj dir and not in /deps
        result = root_path_str in prim_path_str
        if not include_deps_dir and deps_path_str in prim_path_str:
            result = False
        return result

    @staticmethod
    def switch_ref_abs_to_rel_path(stage: Usd.Stage, path: str) -> str:
        edit_layer = stage.GetEditTarget().GetLayer()
        # make the path relative to current edit target layer
        if not edit_layer.anonymous:
            return omni.client.make_relative_url(edit_layer.realPath, path)
        return path

    @staticmethod
    def switch_ref_rel_to_abs_path(stage: Usd.Stage, path: str) -> str:
        edit_layer = stage.GetEditTarget().GetLayer()
        # make the path relative to current edit target layer
        if not edit_layer.anonymous:
            return omni.client.normalize_url(edit_layer.ComputeAbsolutePath(path))
        return path

    @staticmethod
    def get_reference_prim_path_from_asset_path(
        new_asset_path: str, layer: Sdf.Layer, edit_target_layer: Sdf.Layer, ref: Sdf.Reference, can_return_default=True
    ) -> str:
        abs_new_asset_path = omni.client.normalize_url(edit_target_layer.ComputeAbsolutePath(new_asset_path))
        abs_asset_path = omni.client.normalize_url(layer.ComputeAbsolutePath(ref.assetPath))
        # if the new path is the same that the old one, and there is a prim path, we return the current prim path
        if abs_new_asset_path == abs_asset_path and ref.primPath:
            return str(ref.primPath)
        if abs_new_asset_path == abs_asset_path and not ref.primPath and can_return_default:
            return _DEFAULT_PRIM_TAG

        # Try to see if there is a default prim on the new path
        if can_return_default:
            ref_stage = Usd.Stage.Open(abs_new_asset_path)
            ref_root_prim = ref_stage.GetDefaultPrim()
            if ref_root_prim and ref_root_prim.IsValid():
                return _DEFAULT_PRIM_TAG

        # If there is not a default prim, return the previous one (the UI will check if the mesh exist)
        return str(ref.primPath)

    @staticmethod
    def ref_prim_path_is_default_prim(prim_path: str) -> bool:
        return prim_path == _DEFAULT_PRIM_TAG

    @staticmethod
    def get_ref_default_prim_tag() -> str:
        return _DEFAULT_PRIM_TAG

    @staticmethod
    def is_ref_prim_path_valid(asset_path: str, prim_path: str, layer: Sdf.Layer, log_error=True) -> bool:
        abs_new_asset_path = omni.client.normalize_url(layer.ComputeAbsolutePath(asset_path))
        _, entry = omni.client.stat(abs_new_asset_path)
        if not entry.flags & omni.client.ItemFlags.READABLE_FILE:
            return False
        ref_stage = Usd.Stage.Open(abs_new_asset_path)
        if prim_path == _DEFAULT_PRIM_TAG:
            ref_root_prim = ref_stage.GetDefaultPrim()
            if ref_root_prim and ref_root_prim.IsValid():
                return True
            if log_error:
                carb.log_error(f"No default prim find in {abs_new_asset_path}")
            return False
        iterator = iter(ref_stage.TraverseAll())
        for prim in iterator:
            if str(prim.GetPath()) == prim_path:
                return True
        if log_error:
            carb.log_error(f"{prim_path} can't be find in {abs_new_asset_path}")
        return False

    def add_new_reference(
        self,
        stage: Usd.Stage,
        prim_path: Sdf.Path,
        asset_path: str,
        new_ref_prim_path: str,
        layer: Sdf.Layer,
        create_if_remix_ref: bool = True,
    ) -> tuple[Sdf.Reference, str]:
        detail_message = ""

        # it can happen that we added the same reference multiple time. But USD can't do that.
        # As a workaround, we had to create a xform child and add the reference to it.
        prim = stage.GetPrimAtPath(prim_path)
        child_prim_path = self.__create_child_ref_prim(stage, prim, create_if_remix_ref=create_if_remix_ref)

        asset_path = omni.client.normalize_url(omni.client.make_relative_url(layer.identifier, asset_path))
        new_ref_prim_path = (
            Sdf.Path() if new_ref_prim_path.strip() == _DEFAULT_PRIM_TAG else Sdf.Path(new_ref_prim_path.strip())
        )
        new_ref = Sdf.Reference(assetPath=asset_path.replace("\\", "/"), primPath=new_ref_prim_path)
        omni.kit.commands.execute(
            "AddReference",
            stage=stage,
            prim_path=child_prim_path,
            reference=new_ref,
        )

        child_prim = prim.GetStage().GetPrimAtPath(child_prim_path)

        # Handle Skeleton Replacements
        skeleton_prim = prim.GetStage().GetPrimAtPath(prim_path.AppendPath("skel"))
        skeleton = UsdSkel.Skeleton(skeleton_prim)
        if UsdSkel.Root(prim) and bool(skeleton):
            captured_joints = skeleton.GetJointsAttr().Get()
            # The Joints Attr contains full paths to each bone, we only care about the actual bone's name.
            skel_joint_names = path_names_only(captured_joints)

            for ref_prim in Usd.PrimRange(child_prim):
                # Nested SkelRoot prims cause problems, so override their type to XForm
                root_api = UsdSkel.Root(ref_prim)
                if root_api:
                    clear_skel_root_type(ref_prim)
                    continue

                binding_api = UsdSkel.BindingAPI(ref_prim)
                if not binding_api:
                    continue

                indices_primvar = binding_api.GetJointIndicesPrimvar()
                indices = indices_primvar.Get()
                if not indices:
                    carb.log_warn(
                        f"{ref_prim.GetPath()} contained a skeleton binding API, but is missing "
                        f"`primvars:skel:jointIndices`."
                    )
                    detail_message += (
                        f"{ref_prim.GetPath()}\n"
                        f" - Contains a binding API but no `primvars:skel:jointIndices`.\n"
                        f"   The joints will need to be manually remapped."
                    )
                    continue
                mesh_joints = binding_api.GetJointsAttr().Get()
                if not mesh_joints:
                    carb.log_warn(
                        f"{ref_prim.GetPath()} contained a skeleton binding API, but is missing `skel:joints`."
                    )
                    detail_message += (
                        f"{ref_prim.GetPath()}\n"
                        f" - Contains a binding API but no `skel:joints`.\n"
                        f"   The joints will need to be manually remapped."
                    )
                    continue

                # Force the mesh to bind to the captured skeleton
                author_binding_to_skel(binding_api, skeleton_prim)

                # Check if the joint arrays match
                mesh_joint_names = path_names_only(mesh_joints)
                needs_remapping = not all(m == s for m, s in zip(mesh_joint_names, skel_joint_names))
                if not needs_remapping:
                    # Large replacement bind-space scale still needs a Toolkit viewport repair even when the joint
                    # arrays already match and no remapping is needed.
                    repair_skinned_replacement_scale(ref_prim)
                    continue

                # Now that the new reference is bound, we can try to remap the joints
                carb.log_info(
                    f"Replacement mesh {ref_prim.GetPath()} joint names don't match skeleton.  Attempting to"
                    " automatically remap the joint indices."
                )
                try:
                    skel_replacement = SkeletonReplacementBinding(prim, ref_prim)
                except SkeletonDefinitionError as err:
                    detail_message += f"Could not remap skeleton for bound mesh:{err}\n"
                    continue

                try:
                    joint_map = skel_replacement.generate_joint_map(mesh_joints, captured_joints, fallback=True)
                except SkeletonAutoRemappingError as err:
                    detail_message += f"Could not generate a joint map and remap skeleton for bound mesh:{err}\n"
                    continue

                carb.log_info(f"Automatically remapping joints for {ref_prim.GetPath()} with {joint_map}.")
                # apply() also repairs large replacement bind-space scale after the joint remap is authored.
                skel_replacement.apply(joint_map)

        if detail_message:
            popup = ErrorPopup(
                "Add Reference Errors",
                "Content problem(s) when adding a reference.",
                detail_message,
                window_size=(900, 300),
            )
            popup.show()
        return new_ref, child_prim_path

    def replace_reference(
        self,
        stage: Usd.Stage,
        prim_path: Sdf.Path,
        current_ref: Sdf.Reference,
        current_layer: Sdf.Layer,
        asset_path: str,
        edit_target_layer: Sdf.Layer,
        remove_if_remix_ref: bool = True,
        create_if_remix_ref: bool = True,
        use_undo_group: bool = True,
        preserve_other_references: bool = False,
    ) -> tuple[Sdf.Reference, str]:
        """Remove one authored reference and add a replacement reference.

        Args:
            stage: Stage containing the prim whose reference should be replaced.
            prim_path: Path to the prim where the current reference is authored.
            current_ref: Reference to remove before adding the replacement.
            current_layer: Layer that introduced ``current_ref``.
            asset_path: Replacement asset path, resolved relative to ``edit_target_layer``.
            edit_target_layer: Layer where the replacement reference should be authored.
            remove_if_remix_ref: Whether Remix reference prims should be deleted instead of only unreferenced.
            create_if_remix_ref: Whether replacement references on Remix reference prims should be authored on a new child.
            use_undo_group: Whether to wrap the remove and add operations in one undo group. Disable this when the caller
                already owns the outer undo group.
            preserve_other_references: Whether to preserve the owner and all references except the selected reference.

        Returns:
            The replacement reference and the prim path where it was authored.

        Raises:
            Exception: Propagates errors raised while removing the old reference, resolving the replacement prim path,
                or adding the replacement reference.
        """
        with omni.kit.undo.group() if use_undo_group else nullcontext():
            if preserve_other_references:
                self.remove_selected_reference(stage, prim_path, current_ref, current_layer)
            else:
                self.remove_reference(
                    stage, prim_path, current_ref, current_layer, remove_if_remix_ref=remove_if_remix_ref
                )
            ref_prim_path = self.get_reference_prim_path_from_asset_path(
                asset_path, current_layer, edit_target_layer, current_ref
            )
            return self.add_new_reference(
                stage,
                prim_path,
                asset_path,
                ref_prim_path,
                edit_target_layer,
                create_if_remix_ref=create_if_remix_ref,
            )

    def __anchor_reference_asset_path_to_layer(
        self, ref: Sdf.Reference, intro_layer: Sdf.Layer, anchor_layer: Sdf.Layer
    ) -> Sdf.Reference:
        asset_path = ref.assetPath
        if asset_path:
            asset_path = intro_layer.ComputeAbsolutePath(asset_path)
            if not anchor_layer.anonymous:
                asset_path = omni.client.normalize_url(
                    omni.client.make_relative_url(anchor_layer.identifier, asset_path)
                )

            # make a copy as Reference is immutable
            ref = Sdf.Reference(
                assetPath=asset_path.replace("\\", "/"),
                primPath=ref.primPath,
                layerOffset=ref.layerOffset,
                customData=ref.customData,
            )
        return ref

    def transfer_property_spec_to_layer(
        self,
        property_path: str,
        source_layer_identifiers: Sequence[str],
        target_layer_identifier: str,
    ) -> list[_UsdLayerUndo] | None:
        """
        Flatten a composed property value to a target layer and remove selected source specs.

        Args:
            property_path: USD property path to transfer.
            source_layer_identifiers: Explicit source layers to move; this preserves unrelated definition or
                modification specs that can exist on the same USD path.
            target_layer_identifier: Layer that should receive the flattened property value.

        Returns:
            USD layer undo reservations when the transfer succeeds; ``None`` when validation fails.
        """
        spec_path = Sdf.Path(property_path) if property_path else Sdf.Path.emptyPath
        if not spec_path.IsPropertyPath():
            return None

        transfer_layers = self.__get_spec_transfer_layers(
            spec_path,
            source_layer_identifiers,
            target_layer_identifier,
            lambda layer: layer.GetPropertyAtPath(spec_path) is not None,
        )
        if transfer_layers is None:
            return None
        stage, target_layer, source_layers = transfer_layers

        prop = stage.GetPropertyAtPath(spec_path)
        if not prop or not prop.IsValid():
            return None

        def transfer_property(layer_undos: list[_UsdLayerUndo]) -> bool:
            self.__reserve_layer_prim_path_and_ancestors(layer_undos, target_layer, spec_path.GetPrimPath())
            for layer in source_layers:
                self.__reserve_layer_path(layer_undos, layer, spec_path)
            with Usd.EditContext(stage, stage.GetEditTargetForLocalLayer(target_layer)):
                # FlattenTo authors the currently composed value. Existing target values are preserved when they
                # are strongest, otherwise the strongest selected source value is flattened onto the target.
                if not prop.FlattenTo(prop.GetPrim(), spec_path.name):
                    return False
            for layer in source_layers:
                self.__remove_spec(layer_undos, layer, spec_path)
            return True

        return self.__transfer_specs_with_rollback(transfer_property)

    def transfer_prim_definition_spec_to_layer(
        self,
        prim_path: str,
        source_layer_identifiers: Sequence[str],
        target_layer_identifier: str,
    ) -> list[_UsdLayerUndo] | None:
        """
        Copy selected prim definition specs to a target layer and remove selected source specs.

        Args:
            prim_path: USD prim path to transfer.
            source_layer_identifiers: Explicit source layers whose authored prim specs should be removed.
            target_layer_identifier: Layer that should receive the prim definition.

        Returns:
            USD layer undo reservations when the transfer succeeds; ``None`` when validation fails.
        """
        spec_path = Sdf.Path(prim_path) if prim_path else Sdf.Path.emptyPath
        if not spec_path.IsPrimPath():
            return None

        transfer_layers = self.__get_spec_transfer_layers(
            spec_path,
            source_layer_identifiers,
            target_layer_identifier,
            lambda layer: layer.GetPrimAtPath(spec_path) is not None,
        )
        if transfer_layers is None:
            return None
        stage, target_layer, source_layers = transfer_layers

        prim = stage.GetPrimAtPath(spec_path)
        if not prim or not prim.IsValid():
            return None

        def transfer_prim(layer_undos: list[_UsdLayerUndo]) -> bool:
            self.__reserve_layer_prim_path_and_ancestors(layer_undos, target_layer, spec_path)
            for layer in source_layers:
                self.__reserve_layer_path(layer_undos, layer, spec_path)
            target_spec_paths: set[Sdf.Path] = set()
            target_layer.Traverse(spec_path, target_spec_paths.add)
            # Copy selected prim specs only, not each source layer's sublayer stack. Property overrides authored on
            # other layers stay separate modification transfers.
            for layer in reversed(source_layers):
                # Source layers are strongest-to-weakest, so author weak specs first and let stronger specs win.
                if not self.__copy_prim_spec_to_target(layer, target_layer, spec_path, target_spec_paths):
                    return False
            for layer in source_layers:
                self.__remove_spec(layer_undos, layer, spec_path)
            return True

        return self.__transfer_specs_with_rollback(transfer_prim)

    def transfer_reference_spec_to_layer(
        self,
        prim_path: str,
        reference: Sdf.Reference,
        source_layer_identifiers: Sequence[str],
        target_layer_identifier: str,
    ) -> list[_UsdLayerUndo] | None:
        """
        Copy a selected reference list edit to a target layer and remove selected source edits.

        Args:
            prim_path: USD prim path owning the reference edit.
            reference: Specific reference list edit to transfer; a prim path can author more than one reference.
            source_layer_identifiers: Explicit source layers whose matching reference edits should be removed.
            target_layer_identifier: Layer that should receive the reference edit.

        Returns:
            USD layer undo reservations when the transfer succeeds; ``None`` when validation fails.
        """
        spec_path = Sdf.Path(prim_path) if prim_path else Sdf.Path.emptyPath
        if not source_layer_identifiers or not spec_path.IsPrimPath() or reference is None:
            return None

        transfer_layers = self.__get_spec_transfer_layers(
            spec_path,
            source_layer_identifiers,
            target_layer_identifier,
            lambda layer: self.__has_reference(layer, spec_path, reference),
        )
        if transfer_layers is None:
            return None
        _stage, target_layer, source_layers = transfer_layers
        absolute_asset_paths = {
            source_layer.ComputeAbsolutePath(reference.assetPath).replace("\\", "/")
            for source_layer in source_layers
            if reference.assetPath
        }
        if len(absolute_asset_paths) > 1:
            return None

        def transfer_reference(layer_undos: list[_UsdLayerUndo]) -> bool:
            self.__reserve_layer_prim_path_and_ancestors(layer_undos, target_layer, spec_path)
            for source_layer in source_layers:
                self.__reserve_layer_path(layer_undos, source_layer, spec_path)
            # Reference edits are list operations, not flattenable property values. Merge only sources that resolve
            # to one asset, then re-anchor the reference path relative to the selected target layer.
            target_reference = (
                self.__anchor_reference_asset_path_to_layer(reference, source_layers[0], target_layer)
                if reference.assetPath
                else reference
            )
            if not self.__has_reference(target_layer, spec_path, target_reference):
                Sdf.CreatePrimInLayer(target_layer, spec_path).referenceList.Append(target_reference)
            for source_layer in source_layers:
                prim_spec = source_layer.GetPrimAtPath(spec_path)
                if prim_spec:
                    prim_spec.referenceList.RemoveItemEdits(reference)
            return True

        return self.__transfer_specs_with_rollback(transfer_reference)

    @staticmethod
    def undo_spec_transfer(layer_undos: Sequence[_UsdLayerUndo]) -> None:
        """
        Undo a previous spec transfer.

        Args:
            layer_undos: USD layer undo reservations returned by a transfer method.
        """
        if not layer_undos:
            return
        for layer_undo in reversed(layer_undos):
            layer_undo.undo()

    def __get_spec_transfer_layers(
        self,
        spec_path: Sdf.Path,
        source_layer_identifiers: Sequence[str],
        target_layer_identifier: str,
        has_spec_fn: Callable[[Sdf.Layer], bool],
    ) -> tuple[Usd.Stage, Sdf.Layer, list[Sdf.Layer]] | None:
        stage = self._context.get_stage()
        target_layer = Sdf.Layer.FindOrOpen(target_layer_identifier)
        if not stage or not target_layer or not stage.HasLocalLayer(target_layer):
            return None
        if omni.usd.is_layer_locked(self._context, target_layer.identifier):
            return None
        source_layers = []
        for layer_identifier in dict.fromkeys(source_layer_identifiers or ()):
            if layer_identifier == target_layer.identifier:
                continue
            source_layer = Sdf.Layer.FindOrOpen(layer_identifier)
            if (
                source_layer is None
                or not stage.HasLocalLayer(source_layer)
                or omni.usd.is_layer_locked(self._context, source_layer.identifier)
                or not has_spec_fn(source_layer)
            ):
                return None
            source_layers.append(source_layer)
        return (stage, target_layer, source_layers) if source_layers else None

    def __transfer_specs_with_rollback(
        self, transfer_fn: Callable[[list[_UsdLayerUndo]], bool]
    ) -> list[_UsdLayerUndo] | None:
        layer_undos: list[_UsdLayerUndo] = []
        with Sdf.ChangeBlock():
            if transfer_fn(layer_undos):
                return layer_undos
            self.undo_spec_transfer(layer_undos)
            return None

    @staticmethod
    def __reserve_layer_path(layer_undos: list[_UsdLayerUndo], layer: Sdf.Layer, path: Sdf.Path) -> None:
        layer_undo = _UsdLayerUndo(layer)
        layer_undo.reserve(path)
        layer_undos.append(layer_undo)

    @classmethod
    def __reserve_layer_prim_path_and_ancestors(
        cls, layer_undos: list[_UsdLayerUndo], layer: Sdf.Layer, prim_path: Sdf.Path
    ) -> None:
        while prim_path != Sdf.Path.absoluteRootPath:
            cls.__reserve_layer_path(layer_undos, layer, prim_path)
            prim_path = prim_path.GetParentPath()

    @classmethod
    def __remove_inert_ancestors(cls, layer_undos: list[_UsdLayerUndo], layer: Sdf.Layer, prim_path: Sdf.Path) -> None:
        while prim_path != Sdf.Path.absoluteRootPath:
            prim_spec = layer.GetPrimAtPath(prim_path)
            if not prim_spec or prim_spec.specifier != Sdf.SpecifierOver or not prim_spec.IsInert():
                return
            # Scheduled pruning can remove parents after the change block closes, before they can be reserved.
            cls.__reserve_layer_path(layer_undos, layer, prim_path)
            if not _remove_prim_spec(layer, prim_path):
                return
            prim_path = prim_path.GetParentPath()

    @classmethod
    def __remove_spec(cls, layer_undos: list[_UsdLayerUndo], layer: Sdf.Layer, spec_path: Sdf.Path) -> None:
        if spec_path.IsPropertyPath():
            prim_spec = layer.GetPrimAtPath(spec_path.GetPrimPath())
            property_spec = layer.GetPropertyAtPath(spec_path)
            if prim_spec and property_spec:
                prim_spec.RemoveProperty(property_spec)
            cls.__remove_inert_ancestors(layer_undos, layer, spec_path.GetPrimPath())
            return
        if layer.GetPrimAtPath(spec_path):
            _remove_prim_spec(layer, spec_path)
        cls.__remove_inert_ancestors(layer_undos, layer, spec_path.GetParentPath())

    def __copy_prim_spec_to_target(
        self,
        source_layer: Sdf.Layer,
        target_layer: Sdf.Layer,
        spec_path: Sdf.Path,
        target_spec_paths: set[Sdf.Path],
    ) -> bool:
        # Sdf.CopySpec overwrites destination specs by default. The callbacks merge child lists while keeping
        # target-layer child/property overrides strongest.
        def should_copy_value(  # fmt: off
            _spec_type, _field, _src_layer, _src_path, field_in_src, _dst_layer, dst_path, field_in_dst, *_args
        ):
            return not (
                field_in_dst and (not field_in_src or (dst_path != spec_path and dst_path in target_spec_paths))
            )

        def should_copy_children(  # fmt: off
            children_field, src_layer, src_path, field_in_src, dst_layer, dst_path, field_in_dst, *_args
        ):
            if field_in_dst and not field_in_src:
                return False
            if field_in_src and field_in_dst:
                src_children = list(src_layer.GetObjectAtPath(src_path).GetInfo(children_field))
                dst_children = list(dst_layer.GetObjectAtPath(dst_path).GetInfo(children_field))
                return True, src_children, src_children + [child for child in dst_children if child not in src_children]
            return True

        if spec_path.GetParentPath() != Sdf.Path.absoluteRootPath:
            Sdf.CreatePrimInLayer(target_layer, spec_path.GetParentPath())
        if not Sdf.CopySpec(
            source_layer,
            spec_path,
            target_layer,
            spec_path,
            should_copy_value,
            should_copy_children,
        ):
            return False
        # Target child opinions stay strongest, but transferred child definitions must still author defining specs.
        copied_spec_paths = []
        source_layer.Traverse(spec_path, copied_spec_paths.append)
        for copied_spec_path in copied_spec_paths:
            source_prim_spec = source_layer.GetPrimAtPath(copied_spec_path)
            target_prim_spec = target_layer.GetPrimAtPath(copied_spec_path)
            if source_prim_spec and target_prim_spec and source_prim_spec.specifier == Sdf.SpecifierDef:
                target_prim_spec.specifier = source_prim_spec.specifier
        return True

    @staticmethod
    def __has_reference(layer: Sdf.Layer, prim_path: Sdf.Path, reference: Sdf.Reference) -> bool:
        prim_spec = layer.GetPrimAtPath(prim_path)
        return bool(prim_spec and prim_spec.hasReferences and prim_spec.referenceList.ContainsItemEdit(reference))

    def remove_selected_reference(
        self, stage: Usd.Stage, prim_path: Sdf.Path, ref: Sdf.Reference, intro_layer: Sdf.Layer
    ) -> None:
        """Remove only the selected reference. Preserve the owner, its children, and unrelated references."""
        edit_target_layer = stage.GetEditTarget().GetLayer()
        references = [
            self.__anchor_reference_asset_path_to_layer(reference, layer, edit_target_layer)
            for reference, layer in omni.usd.get_composed_references_from_prim(stage.GetPrimAtPath(prim_path))
            if (reference, layer) != (ref, intro_layer)
        ]
        omni.kit.commands.execute(
            "SetExplicitReferencesCommand",
            stage=stage,
            prim_path=str(prim_path),
            reference=ref,
            to_set=references,
        )

    def remove_reference(
        self,
        stage: Usd.Stage,
        prim_path: Sdf.Path,
        ref: Sdf.Reference,
        intro_layer: Sdf.Layer,
        remove_if_remix_ref: bool = True,
    ):
        edit_target_layer = stage.GetEditTarget().GetLayer()
        # When removing a reference on a different layer, the deleted assetPath should be relative to edit target layer,
        # not introducing layer
        if intro_layer and intro_layer != edit_target_layer:
            ref = self.__anchor_reference_asset_path_to_layer(ref, intro_layer, edit_target_layer)
            prim_spec = edit_target_layer.GetPrimAtPath(prim_path)
            if not prim_spec:
                prim_spec = Sdf.CreatePrimInLayer(edit_target_layer, prim_path)
                prim_spec.specifier = Sdf.SpecifierOver
        # get prim
        prim = stage.GetPrimAtPath(prim_path)
        is_remix_ref = prim.GetAttribute(constants.IS_REMIX_REF_ATTR)
        # if prim_path is mesh_*, we want to get his children and remove overrides later
        # if not, we just remove the ref xform added for duplicated refs
        if is_remix_ref and not remove_if_remix_ref:
            prims = []
            parent_prim = prim.GetParent()
        else:
            prims = [prim]
            if is_remix_ref:
                parent_prim = prim.GetParent()
            else:
                parent_prim = None

        regex_is_mesh = re.compile(constants.REGEX_MESH_PATH)
        if regex_is_mesh.match(str(prim_path)):
            # we grab the children, but we skip remix ref
            prims = [
                _prim for _prim in prim.GetChildren() if not _prim.GetAttribute(constants.IS_REMIX_REF_ATTR).IsValid()
            ]

        omni.kit.commands.execute(
            "SetExplicitReferencesCommand",
            stage=stage,
            prim_path=str(prim_path),
            reference=ref,
            to_set=[],
        )

        # When masking a reference from another layer (e.g. capture), the
        # override alone is sufficient.  Child cleanup must be skipped because
        # the children belong to the introducing layer, and running
        # delete_prim then RemoveOverride on the parent would remove the
        # reference override we just wrote.
        if intro_layer and intro_layer != edit_target_layer:
            return

        # we should never delete /mesh_* or /light_* or /inst_*
        regex_mesh_inst_light = re.compile(constants.REGEX_MESH_INST_LIGHT_PATH)
        prims = [
            str(_prim.GetPath())
            for _prim in prims
            if _prim.IsValid() and not regex_mesh_inst_light.match(str(_prim.GetPath()))
        ]
        if prims:
            self.delete_prim(prims)

        # but if the prim is empty with no override, nothing, we should delete the override
        if parent_prim:
            prim_spec = edit_target_layer.GetPrimAtPath(parent_prim.GetPath())
            if prim_spec and not prim_spec.hasReferences and not prim_spec.nameChildren:
                _remove_prim_spec(edit_target_layer, prim_spec.path)

    def delete_prim(self, paths: list[str]):
        stage = self._context.get_stage()

        parent_prims = []
        for path in paths:
            prim = stage.GetPrimAtPath(path)
            parent_prims.append(prim.GetParent())

        with omni.kit.undo.group():
            omni.kit.commands.execute(
                "DeletePrims",
                paths=paths,
                context_name=self._context_name,
            )

            # Remove any parent prim's overrides if they are empty
            replacement_layer = stage.GetEditTarget().GetLayer()
            for prim in parent_prims:
                omni.kit.commands.execute(
                    "RemoveOverride",
                    prim_path=prim.GetPath(),
                    layer=replacement_layer,
                    context_name=self._context_name,
                    check_up_to_prim=constants.ROOTNODE,
                )

    def __create_child_ref_prim(self, stage: Usd.Stage, prim: Usd.Prim, create_if_remix_ref: bool = True) -> str:
        prim_path = prim.GetPath()
        is_remix_ref = prim.GetAttribute(constants.IS_REMIX_REF_ATTR)
        if is_remix_ref and not create_if_remix_ref:
            return str(prim_path)
        if is_remix_ref:
            prim_path = prim_path.GetParentPath()
        prim_path = omni.usd.get_stage_next_free_path(
            stage, str(prim_path.AppendPath(f"ref_{str(uuid.uuid4()).replace('-', '')}")), False
        )
        omni.kit.commands.execute(
            "CreatePrimCommand",
            prim_path=prim_path,
            prim_type="Xform",
            select_new_prim=False,
            context_name=self._context_name,
        )
        child_prim = prim.GetStage().GetPrimAtPath(prim_path)

        omni.kit.commands.execute(
            "CreateUsdAttributeOnPath",
            attr_path=child_prim.GetPath().AppendProperty(constants.IS_REMIX_REF_ATTR),
            attr_type=Sdf.ValueTypeNames.Bool,
            attr_value=True,
            usd_context_name=self._context_name,
        )

        return prim_path

    def on_reference_edited(
        self,
        stage: Usd.Stage,
        prim_path: Sdf.Path,
        ref: Sdf.Reference,
        new_ref_asset_path: str,
        new_ref_prim_path: str,
        intro_layer: Sdf.Layer,
    ) -> Sdf.Reference:
        new_ref_prim_path = Sdf.Path() if new_ref_prim_path == _DEFAULT_PRIM_TAG else Sdf.Path(new_ref_prim_path)
        new_ref = Sdf.Reference(assetPath=new_ref_asset_path.replace("\\", "/"), primPath=new_ref_prim_path)

        edit_target_layer = stage.GetEditTarget().GetLayer()
        # When replacing a reference on a different layer, the replaced assetPath should be relative to
        # edit target layer, not introducing layer
        if intro_layer != edit_target_layer:
            ref = self.__anchor_reference_asset_path_to_layer(ref, intro_layer, edit_target_layer)

        if ref == new_ref:
            carb.log_info(f"Reference {ref.assetPath} was not replaced")
            return None

        omni.kit.commands.execute(
            "ReplaceReference",
            stage=stage,
            prim_path=prim_path,
            old_reference=ref,
            new_reference=new_ref,
        )
        carb.log_info(f"Reference {new_ref_asset_path} was replaced")
        return new_ref

    @staticmethod
    def is_absolute_path(path: str) -> bool:
        return _path_utils.is_absolute_path(path)

    @staticmethod
    def is_file_path_valid(path: str, layer: Sdf.Layer, log_error: bool = True) -> bool:
        return _path_utils.is_file_path_valid(path, layer=layer, log_error=log_error)

    def filter_transformable_prims(self, paths: list[Sdf.Path] | None) -> list[str]:
        """
        Filter a list of prim paths to those that can be transformed.

        Instanced mesh prim paths will be replaced with their corresponding prototype
        prim paths so that transformations will act on all instances.
        """
        transformable = []
        capture_layer_cache = {}
        regex_in_instance = re.compile(constants.REGEX_IN_INSTANCE_PATH)
        regex_light_pattern = re.compile(constants.REGEX_LIGHT_PATH)
        for path in paths:
            prim = self._context.get_stage().GetPrimAtPath(path)
            if not self.filter_xformable_prims([prim]):
                continue
            if regex_light_pattern.match(prim.GetName()):
                # if this is a light instance, we add it. We can move light instance directly
                transformable.append(str(path))
                continue
            if regex_in_instance.match(str(prim.GetPath())):
                # enable the transform manip only for lights and prim in instances (and light instance)
                # we don't allow moving prim in mesh directly, a prim in an instance has to be selected
                # we don't allow moving an instance directly
                # enable also for live light in mesh
                if self.prim_is_from_a_capture_reference(prim, capture_layer_cache):
                    # in a case we duplicated a captured prim
                    parent = prim.GetParent()
                    if parent and parent.GetAttribute(constants.IS_REMIX_REF_ATTR):
                        pass
                    else:
                        # prim from capture can't be moved
                        continue
                corresponding_paths = self.get_corresponding_prototype_prims([prim])
                if corresponding_paths:
                    transformable.extend(corresponding_paths)
        return transformable

    def set_prim_xform(
        self,
        prim_path: str,
        translate: Sequence[float] | None = None,
        rotate: Sequence[float] | None = None,
        scale: Sequence[float] | None = None,
        world_space: bool = False,
    ) -> list[str]:
        """
        Set a prim's local transform with the rules of the viewport gizmo, in one undo step.

        A prim inside an instance writes its model-side prototype, so every instance of the model changes.

        Args:
            prim_path: The prim to move.
            translate: The new translation, local unless `world_space`. None keeps it.
            rotate: The new local rotation, Euler degrees in the rotation order of the prim. None keeps it.
            scale: The new local scale. None keeps it.
            world_space: Whether `translate` is the world position of the prim's origin.

        Returns:
            The paths the transform was written to.

        Raises:
            ValueError: The viewport cannot move the prim, or the edit target is not a layer the game reads.
            RuntimeError: Kit could not write the transform.
        """
        targets = self.filter_transformable_prims([Sdf.Path(prim_path)])
        if not targets:
            raise ValueError(
                f"{prim_path} cannot be moved in the viewport. Use a prim inside an instance, or replace the model first."
            )
        self._layer_manager.require_replacement_edit_target()
        if translate is not None and world_space:
            # As teleport does: the parent of the given prim, not of its prototype, places the world position.
            prim = self._context.get_stage().GetPrimAtPath(prim_path)
            parent_to_world = UsdGeom.Xformable(prim).ComputeParentToWorldTransform(Usd.TimeCode.Default())
            translate = parent_to_world.GetInverse().Transform(Gf.Vec3d(*translate))
        new_values = (("new_translation", translate), ("new_rotation_euler", rotate), ("new_scale", scale))
        values = {name: Gf.Vec3d(*value) for name, value in new_values if value is not None}
        with omni.kit.undo.group():
            for target in targets:
                success, _ = omni.kit.commands.execute(
                    "TransformPrimSRT", path=target, usd_context_name=self._context_name, **values
                )
                if not success:
                    raise RuntimeError(f"Could not transform {target}. See the Kit log for the cause.")
        return targets

    @staticmethod
    def get_prim_hash(prim_path) -> str:
        return re.match(constants.REGEX_HASH, prim_path).group(3)

    @staticmethod
    def get_instance_from_mesh(mesh_paths: list[str], instance_paths: list[str]) -> list[str]:
        """Map mesh paths to supplied instances of their capture roots."""
        if not mesh_paths or not instance_paths:
            return []

        capture_pattern = constants.COMPILED_REGEX_MESH_TO_INSTANCE_SUB
        instances_by_hash: dict[str, list[str]] = {}
        capture_roots = set()
        for instance_path in instance_paths:
            if match := capture_pattern.match(instance_path):
                instances_by_hash.setdefault(match[4], []).append(instance_path)
                if match.end() == len(instance_path):
                    capture_roots.add(instance_path)

        instances = {}
        for mesh_path in mesh_paths:
            if not (match := capture_pattern.match(mesh_path)):
                continue
            suffix = mesh_path[match.end() :]
            for instance_path in instances_by_hash.get(match[4], ()):
                if instance_path in capture_roots:
                    instances[instance_path + suffix] = None
                elif mesh_path == instance_path or mesh_path.startswith(instance_path + "/"):
                    # A nested light represents itself, not a copy of the capture root.
                    instances[mesh_path] = None
        return list(instances)

    def add_attribute(self, paths: list[str], attribute_name: str, value=None, prev_val=None, val_type=None):
        stage = self._context.get_stage()
        for path in paths:
            attr_path = Sdf.Path(path).AppendProperty(attribute_name)
            prop = stage.GetPropertyAtPath(attr_path)
            prim = stage.GetPrimAtPath(path)

            if prop:
                omni.kit.commands.execute("ChangeProperty", prop_path=prop.GetPath(), value=value, prev=prev_val)
            else:
                omni.kit.commands.execute(
                    "CreateUsdAttribute", prim=prim, attr_name=attribute_name, attr_value=value, attr_type=val_type
                )

    def destroy(self):
        _reset_default_attrs(self)
