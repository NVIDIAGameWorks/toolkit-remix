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

__all__ = ["AssetReplacementsService"]

import asyncio
from collections import defaultdict
from http import HTTPStatus
from os import R_OK, access
from pathlib import Path
from uuid import UUID, uuid4

import omni.usd
from lightspeed.common import constants
from lightspeed.common.constants import GlobalEventNames, LayoutFiles
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.layer_manager.core.data_models import LayerType
from lightspeed.trex.asset_pipeline.core.constants import BASE_HASH_KEY, VALIDATION_PASSED_KEY
from lightspeed.trex.asset_pipeline.core.jobs import build_asset_optimization_graph, build_texture_optimization_graph
from lightspeed.trex.asset_pipeline.core.jobs.models import (
    MeshOptimizationRequest,
    TextureOptimizationItem,
    TextureOptimizationRequest,
)
from lightspeed.trex.asset_pipeline.core.worker import run_in_worker_thread
from lightspeed.trex.asset_replacements.core.shared import Setup as AssetReplacementsCore
from lightspeed.trex.asset_replacements.core.shared.data_models import (
    AssetReplacementsValidators,
    AssetType,
    DefaultAssetDirectory,
    FramePrimsRequestModel,
    GetPrimsQueryModel,
    PrimPathsResponseModel,
    PrimTypes,
    SetSelectionPathParamModel,
    SetSelectionRequestModel,
)
from lightspeed.trex.asset_replacements.core.shared.data_models.models import (
    AppendReferenceRequestModel,
    DirectoryResponseModel,
    ExistingPrimPathParamModel,
    FilePathsResponseModel,
    GetAvailableAssetsQueryModel,
    GetReferencesQueryModel,
    GetTexturesQueryModel,
    PrimInstancesPathParamModel,
    PrimTexturesPathParamModel,
    PrimXformResponseModel,
    ReferenceResponseModel,
    ReplaceReferenceRequestModel,
    SetPrimXformRequestModel,
    TexturesResponseModel,
)
from lightspeed.trex.material_replacements.core.shared import MaterialReplacementsCore
from lightspeed.trex.material_replacements.core.shared.data_models import (
    MaterialTypeRequestModel,
    PrimMaterialsResponseModel,
)
from omni.flux.asset_importer.core.data_models import (
    SUPPORTED_ASSET_EXTENSIONS,
    SUPPORTED_TEXTURE_EXTENSIONS,
    TextureTypeNames,
    TextureTypes,
)
from omni.flux.job_queue.core import get_job_queue
from omni.flux.nvtt.core import is_openexr
from omni.flux.service.factory import ServiceBase
from omni.flux.utils.common.path_utils import get_udim_sequence, hash_match_metadata, read_metadata
from pxr import Usd

from ....saving import auto_save_after
from .data_models import ImportAssetsRequestModel, ImportedAssetJobModel, ImportTextureItemModel


class AssetReplacementsService(ServiceBase):
    def __init__(self, context_name: str = ""):
        """
        A service class that provides access to asset replacement functionality in a RestAPI.

        Args:
            context_name: The USD context name
        """

        self.__context_name = context_name
        self.__asset_core = AssetReplacementsCore(context_name=context_name)
        self.__material_core = MaterialReplacementsCore(context_name=context_name)

        super().__init__()

    @classmethod
    @property
    def prefix(cls) -> str:
        return "/assets"

    def register_endpoints(self):
        self.__register_import()
        context_name = self.__context_name
        prim_path_description = "The prim path to the asset that will be inspected for {0}"

        @self.router.get(
            path="/default-directory/models/available",
            operation_id="get_available_model_assets",
            description=(
                "Get the list of available non-ingested model assets. "
                "This will use the default output directory for non-ingested model assets to list the available assets."
            ),
            response_model=FilePathsResponseModel,
        )
        async def get_available_model_assets() -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_available_assets_with_data_model(directory=DefaultAssetDirectory.MODELS)
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/default-directory/textures/available",
            operation_id="get_available_texture_assets",
            description=(
                "Get the list of available non-ingested texture assets. "
                "This will use the default output directory for non-ingested texture assets to list the available "
                "assets."
            ),
            response_model=FilePathsResponseModel,
        )
        # Keep this definition before "/{prim_path:path}/textures" or the router will not work
        async def get_available_texture_assets() -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_available_assets_with_data_model(directory=DefaultAssetDirectory.TEXTURES)
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/default-directory/available",
            operation_id="get_available_ingested_assets",
            description=(
                "Get the list of available ingested assets. "
                "This will use the default output directory for ingested assets to list the available assets."
            ),
            response_model=FilePathsResponseModel,
        )
        async def get_available_ingested_assets(
            asset_type: AssetType | None = ServiceBase.describe_query_param(
                None, "A type of asset to filter the results by ('textures' or 'models')"
            ),
        ) -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_available_assets_with_data_model(
                    directory=DefaultAssetDirectory.INGESTED,
                    query=GetAvailableAssetsQueryModel(asset_type=asset_type),
                )
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/default-directory/models",
            operation_id="get_default_model_asset_directory",
            description="Get the default output directory for non-ingested model assets.",
            response_model=DirectoryResponseModel,
        )
        async def get_default_model_asset_directory() -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_default_output_directory_with_data_model(
                    directory=DefaultAssetDirectory.MODELS
                )
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/default-directory/textures",
            operation_id="get_default_texture_asset_directory",
            description="Get the default output directory for non-ingested texture assets.",
            response_model=DirectoryResponseModel,
        )
        # Keep this definition before "/{prim_path:path}/textures" or the router will not work
        async def get_default_texture_asset_directory() -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_default_output_directory_with_data_model(
                    directory=DefaultAssetDirectory.TEXTURES
                )
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/default-directory",
            operation_id="get_default_ingested_asset_directory",
            description="Get the default output directory for ingested assets.",
            response_model=DirectoryResponseModel,
        )
        async def get_default_ingested_asset_directory() -> DirectoryResponseModel:
            try:
                return self.__asset_core.get_default_output_directory_with_data_model(
                    directory=DefaultAssetDirectory.INGESTED
                )
            except ValueError as e:
                ServiceBase.raise_error(404, e)

        @self.router.get(
            path="/",
            operation_id="get_prim_paths",
            description="Get the prim paths in the current stage.",
            response_model=PrimPathsResponseModel,
        )
        async def get_prim_paths(
            prim_hashes: set[str] | None = ServiceBase.describe_query_param(
                None, "Filter prim paths to keep specific hashes"
            ),
            prim_types: set[PrimTypes] | None = ServiceBase.describe_query_param(
                None, "Filter prim paths to keep specific types of prims"
            ),
            selection: bool = ServiceBase.describe_query_param(
                False, "Return the prims selected in the viewport (True), or all the prims in the stage (False)"
            ),
            extended_selection: bool = ServiceBase.describe_query_param(
                True,
                "Used only with selection=True. True also returns the related prims of each selected prim: its child "
                "meshes, materials, shaders and lights, and the mesh of a selected instance. False returns only the "
                "selected paths.",
            ),
            filter_session_prims: bool = ServiceBase.describe_query_param(
                False, "Filter out the prims that exist on the session layer or not"
            ),
            layer_identifier: str | None = ServiceBase.describe_query_param(
                None,
                "Look for prims that exists or not on a given layer. "
                "Use the `exists` query parameter to set whether existing or non-existing prims should be "
                "returned.",
            ),
            exists: bool = ServiceBase.describe_query_param(
                True,
                "Filter an prim if it exists or not on a given layer. Use in conjunction with `layer_identifier` "
                "to filter on a given layer, otherwise this parameter will be ignored.",
            ),
        ) -> PrimPathsResponseModel:
            try:
                return self.__asset_core.get_prim_paths_with_data_model(
                    GetPrimsQueryModel(
                        prim_hashes=prim_hashes,
                        prim_types=prim_types,
                        return_selection=selection,
                        extended_selection=extended_selection,
                        filter_session_prims=filter_session_prims,
                        layer_identifier=layer_identifier,
                        exists=exists,
                        context_name=context_name,
                    )
                )
            except ValueError as e:
                ServiceBase.raise_error(422, e)

        @self.router.put(
            path="/selection",
            operation_id="set_selection",
            description="Set the selection in the current stage.",
        )
        @self.router.set_api_version((2, 0), replaces=("set_selection_in_path",))
        async def set_selection(
            body: ServiceBase.inject_hidden_fields(SetSelectionRequestModel, context_name=context_name),
        ) -> str:
            return self.__asset_core.select_prim_paths_with_data_model(body) or "OK"

        @self.router.put(
            path="/selection/{prim_paths:path}",
            operation_id="set_selection_in_path",
            description="Set the selection in the current stage.",
        )
        # Keep this definition before "/{prim_path:path}/xform" or the router will not work
        async def set_selection_in_path(
            prim_paths: str = ServiceBase.validate_path_param(
                SetSelectionPathParamModel,
                description="Comma-separated list of prim paths to select",
                validate_list=True,
                context_name=context_name,
            ),
        ) -> str:
            return self.__asset_core.select_prim_paths_with_data_model(prim_paths) or "OK"

        @self.router.put(
            path="/focus",
            operation_id="focus_in_viewport",
            description=(
                "Frame prims in the Remix window's viewport, as Focus in Viewport does. Moves only the camera, as one "
                "undo step; no viewport when headless."
            ),
        )
        async def focus_in_viewport(
            body: ServiceBase.inject_hidden_fields(FramePrimsRequestModel, context_name=context_name),
        ) -> str:
            """Frame the prims in the window's viewport, showing its Modding tab first when no viewport shows."""
            # The window answers with the layout it loads to show a viewport; the headless app does not answer. The
            # window owns the load, so a cancelled request leaves it to finish.
            layout_loads = _get_event_manager_instance().call_global_custom_event(
                GlobalEventNames.OPEN_WORKSPACE.value, LayoutFiles.WORKSPACE_PAGE, context_name
            )
            await asyncio.gather(*(asyncio.shield(load) for load in layout_loads if load))
            try:
                self.__asset_core.frame_prim_paths_with_data_model(body)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)
            return "OK"

        @self.router.get(
            path="/{prim_path:path}/instances",
            operation_id="get_model_instances",
            description="Get the instances of a model. A prim in an instance gives the same prim in every instance.",
            response_model=PrimPathsResponseModel,
        )
        async def get_model_instances(
            prim_path: str = ServiceBase.validate_path_param(
                PrimInstancesPathParamModel,
                description=prim_path_description.format("instances"),
                context_name=context_name,
            ),
        ) -> PrimPathsResponseModel:
            return self.__asset_core.get_instances_with_data_model(prim_path)

        @self.router.get(
            path="/{prim_path:path}/xform",
            operation_id="get_prim_xform",
            description=(
                "Get a prim's local translate, rotate (Euler degrees) and scale, as the Properties pane shows them, "
                "and its world position and world bounding box."
            ),
            response_model=PrimXformResponseModel,
        )
        async def get_prim_xform(
            prim_path: str = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description=prim_path_description.format("transform"),
                context_name=context_name,
            ),
        ) -> PrimXformResponseModel:
            try:
                return self.__asset_core.get_xform_with_data_model(prim_path)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)

        @self.router.put(
            path="/{prim_path:path}/xform",
            operation_id="set_prim_xform",
            description=(
                "Set a prim's local translate, rotate or scale, in one undo step. world_space makes translate a world "
                "position. Refuses instance roots, models, captured meshes, and an edit target outside the mod layer."
            ),
            response_model=PrimXformResponseModel,
        )
        @auto_save_after(context_name)
        async def set_prim_xform(
            body: SetPrimXformRequestModel,
            prim_path: str = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The prim path to transform. A prim in an instance changes every instance of its model.",
                context_name=context_name,
            ),
        ) -> PrimXformResponseModel:
            try:
                return self.__asset_core.set_xform_with_data_model(prim_path, body)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)

        @self.router.get(
            path="/{prim_path:path}/textures",
            operation_id="get_material_textures",
            description="Get a given material's textures. The prim must be a material.",
            response_model=TexturesResponseModel,
        )
        async def get_material_textures(
            prim_path: str = ServiceBase.validate_path_param(
                PrimTexturesPathParamModel,
                description=prim_path_description.format("textures"),
                context_name=context_name,
            ),
            texture_types: set[TextureTypeNames] | None = ServiceBase.describe_query_param(
                None, "The type of textures to look for in the given material."
            ),
        ) -> TexturesResponseModel:
            return self.__asset_core.get_textures_with_data_model(
                prim_path, GetTexturesQueryModel(texture_types=texture_types)
            )

        @self.router.get(
            path="/{prim_path:path}/materials",
            operation_id="get_prim_materials",
            description=(
                "Get the materials an object draws with, as the material panel finds them, each with its source "
                "(game: captured, shared by every object the game drew with that texture; asset; project) and type; "
                "the object's own material, the one the material panel gives it; and covered_by, the parent whose "
                "direct binding, stronger than its descendants, the object draws with instead of one of its own. A "
                "material gives itself."
            ),
            response_model=PrimMaterialsResponseModel,
        )
        async def get_prim_materials(
            params: ExistingPrimPathParamModel = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The prim path to the asset that will be inspected for materials",
                context_name=context_name,
            ),
        ) -> PrimMaterialsResponseModel:
            """Read the materials the material panel finds for a prim, its own material and what covers it."""
            try:
                return self.__material_core.get_prim_materials(params.prim_path)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)

        @self.router.post(
            path="/{prim_path:path}/material",
            operation_id="create_prim_material",
            description=(
                "Give a mod object a new opaque or translucent material of its own, as the material panel's Create "
                "Material Override does. A material of its own it already has is deleted first, with its edits, and "
                "another material the mod had assigned to it is replaced. The "
                "material is set on the object in its asset, so every placement of the asset shows it. When "
                "remix_get_prim_materials gives the object a covered_by parent, the new material does not show. A "
                "prim from the capture is refused: convert a captured object's shared materials with "
                "set_material_type; a replaced model takes a material of its own on its ref_ child or a mesh below it."
            ),
        )
        @auto_save_after(context_name)
        async def create_prim_material(
            body: MaterialTypeRequestModel,
            params: ExistingPrimPathParamModel = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The mod object to give a material of its own",
                context_name=context_name,
            ),
        ):
            """Give a mod object a new material of its own."""
            try:
                prims = _get_material_action_prims(context_name, params.prim_path, convert=False)
                self.__material_core.create_material_overrides(_get_mdl_file_name(body), prims)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)

        @self.router.delete(
            path="/{prim_path:path}/material",
            operation_id="remove_prim_material",
            description=(
                "Delete a mod object's own material, the one create_prim_material or the material panel gives it, "
                "unless another object is assigned it, and the object's material assignment in every project layer: "
                "whatever assignment remains, such as its asset file's or a parent's, then takes effect, if any does, "
                "and an assignment that creating the material overwrote is not brought back. An object the mod "
                "assigned no material to is left as it is. Every placement of the asset changes. A prim from the "
                "capture is refused."
            ),
        )
        @auto_save_after(context_name)
        async def remove_prim_material(
            params: ExistingPrimPathParamModel = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The mod object whose own material to delete",
                context_name=context_name,
            ),
        ):
            """Delete a mod object's own material."""
            try:
                prims = _get_material_action_prims(context_name, params.prim_path, convert=False, suggest=False)
                self.__material_core.remove_material_overrides(prims)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)

        @self.router.put(
            path="/{prim_path:path}/material-type",
            operation_id="set_material_type",
            description=(
                "Convert a captured object's materials to opaque or translucent, as the material panel does: its "
                "materials of the other type that are defined with a material file of their own change, and every "
                "object drawing with them changes. A prim with none is refused, and a prim not from the capture is "
                "refused: use create_prim_material."
            ),
        )
        @auto_save_after(context_name)
        async def set_material_type(
            body: MaterialTypeRequestModel,
            params: ExistingPrimPathParamModel = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The captured object whose shared material to convert",
                context_name=context_name,
            ),
        ):
            """Convert the shared materials of a captured object that have the other type."""
            try:
                materials = _get_materials_to_convert(
                    context_name, self.__material_core, params.prim_path, body.translucent
                )
                self.__material_core.convert_materials(_get_mdl_file_name(body), materials)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)

        @self.router.get(
            path="/{prim_path:path}/file-paths",
            operation_id="get_prim_reference_file_paths",
            description=(
                "Get a given prim's reference file paths. Each entry is [the prim that holds the reference, [the "
                "reference's path, the layer that authors it]]. A relative path is relative to that layer's folder, "
                "not the project's; absolute_paths gives the file on disk instead. include_children adds the "
                "references the children of the prim's model hold, as children of the prim, such as an instance's "
                "replaced parts."
            ),
            response_model=ReferenceResponseModel,
        )
        async def get_prim_reference_file_paths(
            prim_path: str = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description=prim_path_description.format("file paths"),
                context_name=context_name,
            ),
            include_children: bool = ServiceBase.describe_query_param(
                False,
                "Also list the references the children of the prim's model hold, as children of the prim, such as an "
                "instance's replaced parts",
            ),
            absolute_paths: bool = ServiceBase.describe_query_param(
                False, "Give each reference's file on disk instead of the path its layer authors"
            ),
        ) -> ReferenceResponseModel:
            return self.__asset_core.get_reference_with_data_model(
                prim_path, GetReferencesQueryModel(include_children=include_children, absolute_paths=absolute_paths)
            )

        @self.router.post(
            path="/{prim_path:path}/file-paths",
            operation_id="append_prim_reference_file_path",
            description=(
                "Append a new reference to a given prim. Returns the new reference as [the prim that holds it, [its "
                "path, the layer that authors it]]; a relative path is relative to that layer's folder, not the "
                "project's. Refuses an edit target outside the mod layer."
            ),
            response_model=ReferenceResponseModel,
        )
        @auto_save_after(context_name)
        async def append_prim_reference_file_path(
            body: ServiceBase.inject_hidden_fields(AppendReferenceRequestModel, context_name=context_name),
            prim_path: str = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The prim path to append a reference to",
                context_name=context_name,
            ),
        ) -> ReferenceResponseModel:
            try:
                return self.__asset_core.append_reference_with_data_model(prim_path, body)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)

        @self.router.put(
            path="/{prim_path:path}/file-paths",
            operation_id="replace_prim_reference_file_path",
            description=(
                "Replace a prim's reference file path. "
                "If no existing file path is provided, the first reference will be replaced. Returns the new reference "
                "as [the prim that holds it, [its path, the layer that authors it]]; a relative path is relative to "
                "that layer's folder, not the project's. Refuses an edit target outside the mod layer."
            ),
            response_model=ReferenceResponseModel,
        )
        @auto_save_after(context_name)
        async def replace_prim_reference_file_path(
            body: ServiceBase.inject_hidden_fields(ReplaceReferenceRequestModel, context_name=context_name),
            prim_path: str = ServiceBase.validate_path_param(
                ExistingPrimPathParamModel,
                description="The prim path for which to replace a reference",
                context_name=context_name,
            ),
        ) -> ReferenceResponseModel:
            # Extra validation is required in the endpoint since we need both the path param and the body
            try:
                if body.existing_asset_file_path or body.existing_asset_layer_id:
                    AssetReplacementsValidators.ref_exists_in_prim(
                        body.existing_asset_file_path,
                        body.existing_asset_layer_id,
                        prim_path.prim_path,
                        context_name,
                    )
                else:
                    AssetReplacementsValidators.has_at_least_one_ref(prim_path.prim_path, context_name)
                return self.__asset_core.replace_reference_with_data_model(prim_path, body)
            except ValueError as e:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, e)

    def __register_import(self) -> None:
        """Register the standalone asset import route."""

        @self.router.post(
            path="/import",
            operation_id="import_assets",
            response_model=list[ImportedAssetJobModel],
            description=(
                "Queue one conversion graph per file. Open a local Remix project first. "
                "Use absolute paths. Specify texture_type for each texture. "
                "Follow each output_job_id with remix_get_job. Use output_files[0].path only when "
                "apply_state.disposition is applied and output_files[0].validation_passed is true."
            ),
        )
        @self.router.set_api_version((2, 0), replaces=("ingest_model_asset", "ingest_material_asset"))
        async def import_assets(body: ImportAssetsRequestModel) -> list[ImportedAssetJobModel]:
            """Queue file conversion without a stage change."""
            try:
                return await self.__queue_imports(body)
            except ValueError as error:
                ServiceBase.raise_error(HTTPStatus.UNPROCESSABLE_ENTITY, error)
            except RuntimeError as error:
                ServiceBase.raise_error(HTTPStatus.INTERNAL_SERVER_ERROR, error)

    async def __queue_imports(self, body: ImportAssetsRequestModel) -> list[ImportedAssetJobModel]:
        """Build and submit one conversion graph per file in request order."""
        workfile = LayerManagerCore(self.__context_name).get_layer_of_type(LayerType.workfile, find_muted_layers=False)
        if workfile is None or workfile.anonymous:
            raise ValueError("Nothing was queued: open a local Remix project first.")
        project_path = Path(workfile.realPath)
        if not project_path.is_absolute():
            raise ValueError("Nothing was queued: open a project saved on this computer first.")

        output_base, sources = await run_in_worker_thread(self.__check_import_files, body, project_path)
        graphs = []
        output_job_ids = []
        for item, path in zip(body.items, sources, strict=True):
            output_url = str(output_base / uuid4().hex)
            if isinstance(item, ImportTextureItemModel):
                graph, terminal = build_texture_optimization_graph(
                    TextureOptimizationRequest(
                        items=(TextureOptimizationItem(path.stem, path, TextureTypes[item.texture_type.value]),),
                        source_root=path.parent,
                        output_url=output_url,
                    ),
                    name=f"Import {path.name}",
                )
            else:
                graph, terminal = build_asset_optimization_graph(
                    MeshOptimizationRequest(
                        source_path=path,
                        source_root=path.parent,
                        output_url=output_url,
                        skip_operations=tuple(item.skip_operations),
                        replace_udim_textures_by_empty=item.replace_udim_textures_by_empty,
                    ),
                    name=f"Import {path.name}",
                )
            graphs.append(graph)
            output_job_ids.append(terminal.job_id)

        submitted_jobs = await run_in_worker_thread(get_job_queue().submit_graphs, graphs)
        jobs_by_graph: dict[UUID, list[UUID]] = defaultdict(list)
        for job in submitted_jobs:
            jobs_by_graph[job.graph_id].append(job.job_id)
        return [
            ImportedAssetJobModel(
                input_path=item.path,
                graph_id=graph.graph_id,
                job_ids=jobs_by_graph[graph.graph_id],
                output_job_id=output_job_id,
            )
            for item, graph, output_job_id in zip(body.items, graphs, output_job_ids, strict=True)
        ]

    @staticmethod
    def __check_import_files(body: ImportAssetsRequestModel, project_path: Path) -> tuple[Path, list[Path]]:
        """Check all paths before the service submits the batch.

        Returns:
            The resolved output directory and the source paths in request order. Tile patterns stay unexpanded.

        Raises:
            ValueError: The output directory or one or more sources are invalid. The message lists all problems.
        """
        problems = []
        output_base = (
            Path(body.output_directory)
            if body.output_directory is not None
            else project_path.parent / DefaultAssetDirectory.INGESTED.value
        )
        project_directory = None
        try:
            project_directory = project_path.parent.resolve()
            if not output_base.is_absolute():
                problems.append("output_directory: not an absolute path")
            else:
                output_base = output_base.resolve()
                deps = project_directory / constants.REMIX_DEPENDENCIES_FOLDER
                if not output_base.is_relative_to(project_directory):
                    problems.append("output_directory: not inside the project directory")
                elif output_base.is_relative_to(deps) or output_base.is_relative_to(deps.resolve()):
                    problems.append("output_directory: inside the project deps directory")
                else:
                    ancestor = output_base
                    while not ancestor.exists() and ancestor != ancestor.parent:
                        ancestor = ancestor.parent
                    if not ancestor.is_dir():
                        problems.append("output_directory: not a directory")
        except NotADirectoryError:
            problems.append("output_directory: not a directory")
        except (OSError, RuntimeError, ValueError):
            problems.append("output_directory: not a valid directory path")

        sources = []
        for item in body.items:
            source = item.path
            path = Path(source)
            if not path.is_absolute():
                problems.append(f"{source}: not an absolute path")
                continue
            if item.asset_type == "texture" and ("<UVTILE0>" in source or "<UVTILE1>" in source):
                problems.append(f"{source}: use <UDIM> with numeric tiles instead of <UVTILE0> or <UVTILE1>")
                continue
            is_udim = item.asset_type == "texture" and "<UDIM>" in source
            try:
                files = [Path(tile) for tile in get_udim_sequence(path)] if is_udim else [path]
                readable = bool(files) and all(file.is_file() and access(file, R_OK) for file in files)
            except (OSError, ValueError):
                readable = False
            if not readable:
                problem = "no readable UDIM tiles" if is_udim else "not a readable file"
                problems.append(f"{source}: {problem}")
                continue
            if item.asset_type == "model":
                if path.suffix.lower() not in SUPPORTED_ASSET_EXTENSIONS:
                    problems.append(f"{source}: not a model format the importer reads")
                    continue
                try:
                    # The mesh job returns a model with current validation metadata in place.
                    if (
                        project_directory is not None
                        and not path.resolve().is_relative_to(project_directory)
                        and read_metadata(str(path), VALIDATION_PASSED_KEY)
                        and hash_match_metadata(str(path), key=BASE_HASH_KEY)
                    ):
                        problems.append(
                            f"{source}: this model is already ingested outside the project. "
                            "Use it at its current path or copy it and its dependencies into the project first"
                        )
                        continue
                except (OSError, RuntimeError, ValueError) as error:
                    problems.append(f"{source}: cannot check the model's ingestion status: {error}")
                    continue
            elif any(
                file.suffix.lower() not in SUPPORTED_TEXTURE_EXTENSIONS and not is_openexr(file) for file in files
            ):
                problems.append(f"{source}: not a texture format the importer reads")
                continue
            sources.append(path)
        if problems:
            raise ValueError(f"Nothing was queued: {'. '.join(problems)}.")
        return output_base, sources


def _get_material_action_prims(
    context_name: str, prim_path: str, convert: bool, suggest: bool = True
) -> list[Usd.Prim]:
    """Get the prim of a REST material action, refused where the material panel's menu would not offer that action.

    Args:
        suggest: Whether a refusal names the action to use instead; removal has none.

    Raises:
        ValueError: The edit target is not in the mod, or the menu sends the prim to the other action: a prim from the
            capture to conversion, any other prim to a material of its own.
    """
    LayerManagerCore(context_name).require_replacement_edit_target()
    prim = omni.usd.get_context(context_name).get_stage().GetPrimAtPath(prim_path)
    if AssetReplacementsCore.prim_is_from_a_capture_reference(prim) != convert:
        if convert:
            raise ValueError(f"{prim_path} is not from the capture: use create_prim_material")
        if not suggest:
            raise ValueError(f"{prim_path} is from the capture")
        raise ValueError(
            f"{prim_path} is from the capture: convert a captured object's shared materials with set_material_type; "
            "a replaced model takes a material of its own on its ref_ child or a mesh below it"
        )
    return [prim]


def _get_materials_to_convert(
    context_name: str, material_core: MaterialReplacementsCore, prim_path: str, translucent: bool
) -> list[Usd.Prim]:
    """Get the materials of a captured prim that a conversion changes: those of the other type with a reference of
    their own.

    The material panel's menu offers a conversion only to the type a material does not have, as converting a material
    to its own type replaces the reference that brings its captured textures. The menu tells the type of the first
    material it recognizes; the route tells each material's, so a prim with both types converts only the other one.
    The conversion replaces a material's own reference, so a material without one would leave an empty undo step.
    The type is the shader's authored MDL sub-identifier, read without awaiting, so no other request can change the
    stage or edit target between the check and the conversion.

    Raises:
        ValueError: As _get_material_action_prims, or no material of the prim has the other type and a reference.
    """
    _get_material_action_prims(context_name, prim_path, convert=True)
    wanted, other = ("translucent", "opaque") if translucent else ("opaque", "translucent")
    stage = omni.usd.get_context(context_name).get_stage()
    materials = [
        stage.GetPrimAtPath(found.prim_path)
        for found in material_core.get_prim_materials(prim_path).materials
        if found.translucent is (not translucent)
    ]
    # Mirrors ToolMaterialCore.set_new_mdl_to_shaders, which converts only a material's own references
    materials = [material for material in materials if omni.usd.get_composed_references_from_prim(material)]
    if not materials:
        raise ValueError(
            f"{prim_path} has no {other} material with a material file of its own to convert: its materials are "
            f"already {wanted}, of another type, or defined without a file of their own"
        )
    return materials


def _get_mdl_file_name(body: MaterialTypeRequestModel) -> str:
    """Get the MDL file of the material type the material panel's menu entry names."""
    return constants.SHADER_NAME_TRANSLUCENT if body.translucent else constants.SHADER_NAME_OPAQUE
