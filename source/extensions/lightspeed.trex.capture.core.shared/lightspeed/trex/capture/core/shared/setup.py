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

import functools
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

import carb
import omni.client
import omni.kit.undo
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common import constants
from lightspeed.events_manager import get_instance as _get_event_manager_instance
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core.data_models import LayerType, LayerTypeKeys
from omni.flux.utils.common import async_wrap as _async_wrap
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from PIL import Image
from pxr import Sdf, Tf, Usd, UsdGeom

_CAPTURE_VALIDATION_MAX_WORKERS = 10


class Setup:
    def __init__(self, context_name: str, *, notify_capture_imported: bool = True):
        """Manage captures and optionally notify global listeners after capture reconciliation.

        Args:
            context_name: USD context containing the project.
            notify_capture_imported: Whether this instance publishes capture-import notifications.
        """
        self._default_attr = {
            "_layer_manager": None,
            "_subscription_stage_event": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)
        self.__directory = None
        self._notify_capture_imported = notify_capture_imported
        self._context = omni.usd.get_context(context_name)
        self._layer_manager = _LayerManagerCore(context_name=context_name)

        self._subscription_stage_event = get_eventdispatcher().observe_event(
            event_name=self._context.stage_event_name(omni.usd.StageEventType.OPENED),
            on_event=self.__on_stage_opened,
            observer_name="lightspeed.trex.capture.core.shared:Setup.__on_stage_opened",
        )

    def get_layer(self):
        return self._layer_manager.get_layer_of_type(LayerType.capture)

    def __copy_metadata_from_stage_to_stage(self, stage_source, stage_destination):
        # copy over layer-meta-data from capture layer
        with Usd.EditContext(stage_destination, stage_destination.GetRootLayer()):
            UsdGeom.SetStageUpAxis(stage_destination, UsdGeom.GetStageUpAxis(stage_source))
            UsdGeom.SetStageMetersPerUnit(stage_destination, UsdGeom.GetStageMetersPerUnit(stage_source))
            time_codes = stage_source.GetTimeCodesPerSecond()
            stage_destination.SetTimeCodesPerSecond(time_codes)

    def refresh_capture(self) -> None:
        """Reconcile the loaded capture before notifying subscribers.

        Reconciling first means every subscriber reacts to a stage whose Remix config already
        reflects the capture that was just loaded.
        """
        self._publish_remix_config()
        if self._notify_capture_imported:
            _get_event_manager_instance().call_global_custom_event(
                constants.GlobalEventNames.CAPTURE_LAYER_IMPORTED.value
            )

    def _publish_remix_config(self) -> None:
        """Republish a pre-namespace capture's Remix config under the `remix` namespace.

        Hydra gathers only namespaced attributes off a render settings prim, so the bare
        `remix_config` that pre-namespace captures use never reaches HdRemix and those captures
        render with default `rtx.sceneScale` and `rtx.zUp`. This is a fallback rather than an
        override: it speaks only when no layer states the namespaced attribute itself.
        """
        stage = self._context.get_stage()
        if stage is None:
            return

        # Drop the previous capture's fallback first. It out-composes every other layer, so
        # leaving it would both mask the incoming capture and read below as a project override.
        session_layer = stage.GetSessionLayer()
        session_prim_spec = session_layer.GetPrimAtPath(constants.CAPTURED_REMIX_SETTINGS)
        if session_prim_spec is not None and constants.CAPTURED_REMIX_CONFIG_ATTR in session_prim_spec.properties:
            del session_prim_spec.properties[constants.CAPTURED_REMIX_CONFIG_ATTR]

        prim = stage.GetPrimAtPath(constants.CAPTURED_REMIX_SETTINGS)
        if not prim.IsValid():
            return

        # Whatever still states the namespaced attribute is either the capture itself or a
        # project-wide override in a stronger layer, and both outrank this fallback. The opinion
        # is read off the property stack rather than through HasAuthoredValue(), which reports a
        # value block as absent -- a block states "no config here" and has to be honoured too.
        namespaced_attribute = prim.GetAttribute(constants.CAPTURED_REMIX_CONFIG_ATTR)
        namespaced_specs = namespaced_attribute.GetPropertyStack(Usd.TimeCode.Default()) if namespaced_attribute else []
        if any(spec.HasInfo("default") for spec in namespaced_specs):
            return

        legacy_attribute = prim.GetAttribute(constants.CAPTURED_REMIX_CONFIG_LEGACY_ATTR)
        if not legacy_attribute or not legacy_attribute.HasAuthoredValue():
            return

        # The capture layer is locked, and the config belongs to the capture rather than to the
        # mod, so the fallback goes on the session layer, which is never written to disk.
        with Usd.EditContext(stage, session_layer):
            prim.CreateAttribute(constants.CAPTURED_REMIX_CONFIG_ATTR, legacy_attribute.GetTypeName()).Set(
                legacy_attribute.Get()
            )

    @staticmethod
    def is_path_valid(path: str, error_callback: Callable[[str, str], None] | None = None) -> bool:
        error_title = "Wrong capture directory"
        if not path or not path.strip():
            if error_callback is not None:
                error_callback(error_title, f"{path} is not valid")
            return False
        _, entry = omni.client.stat(path)
        if not (entry.flags & omni.client.ItemFlags.CAN_HAVE_CHILDREN):
            if error_callback is not None:
                error_callback(error_title, f"{path} is not a directory")
            return False
        if str(Path(path).stem) not in {constants.CAPTURE_FOLDER, constants.REMIX_CAPTURE_FOLDER}:
            if error_callback is not None:
                error_callback(error_title, f"{path} is not a 'capture' folder")
            return False
        return True

    @staticmethod
    def get_game_icon_from_folder(folder_path: str) -> str | None:
        icons = list(Path(folder_path).glob("*_icon.bmp"))
        return str(icons[0]) if icons else None

    @staticmethod
    def get_upscaled_game_icon_from_folder(folder_path: str) -> str | None:
        default_icon = Setup.get_game_icon_from_folder(folder_path)
        if not default_icon:
            return None
        # first we convert the bmp to png without alpha
        png_file = default_icon.replace("_icon.bmp", "_icon.png")
        with Image.open(default_icon) as im1:
            converted = im1.convert("RGB")
            converted.save(png_file)
        return str(png_file)

    @omni.usd.handle_exception
    async def deferred_get_upscaled_game_icon_from_folder(self, folder_path: str, callback):
        wrapped_fn = _async_wrap(functools.partial(self.get_upscaled_game_icon_from_folder, folder_path))
        result = await wrapped_fn()
        callback(result)

    def __on_stage_opened(self, _event):
        capture_layer = self._layer_manager.get_layer_of_type(LayerType.capture)
        if capture_layer:
            # Preserve the capture directory from the active capture layer so it remains available
            # even if the layer is later removed (e.g. by validate_project cleanup).
            # Use realPath for on-disk layers; fall back to identifier for anonymous/in-memory layers.
            layer_path = capture_layer.realPath or capture_layer.identifier
            self.__directory = omni.client.normalize_url(layer_path).rsplit("/", 1)[0]

            self.refresh_capture()
        else:
            # Capture layer may have already been removed by validate_project.
            # Derive the expected captures directory from the project structure so the capture
            # tab can still list available files if the user cancels the repair wizard.
            project_layer = self._layer_manager.get_layer_of_type(LayerType.workfile)
            if project_layer:
                project_dir = Path(omni.client.normalize_url(project_layer.realPath)).parent
                captures_dir = project_dir / constants.REMIX_DEPENDENCIES_FOLDER / constants.REMIX_CAPTURE_FOLDER
                if self.is_path_valid(str(captures_dir)):
                    self.__directory = str(captures_dir)

    def import_capture_layer(self, path: str, do_undo: bool = True):
        carb.log_info(f"Import capture layer {path}")
        # copy over layer-meta-data from capture layer
        stage = self._context.get_stage()
        capture_stage = Usd.Stage.Open(path)
        with nullcontext() if do_undo else omni.kit.undo.disabled():
            self.__copy_metadata_from_stage_to_stage(capture_stage, stage)

            # delete existing one if exists
            self._layer_manager.remove_layers_of_type(LayerType.capture, do_undo=do_undo)
            # add the capture layer (layer_type left as None -- the capture file already
            # carries its own lightspeed_layer_type metadata and should not be re-saved)
            self._layer_manager.create_layer(
                path,
                create_or_insert=False,
                set_edit_target=False,
                replace_existing=False,
                sublayer_position=-1,
                do_undo=do_undo,
            )
            self._layer_manager.lock_layers_of_type(LayerType.capture, do_undo=do_undo)
        self.refresh_capture()

    def set_directory(self, path: str):
        self.__directory = path

    def get_directory(self) -> str:
        return self.__directory

    @staticmethod
    def is_capture_file(path: str) -> bool:
        """Return whether the asset metadata identifies a Remix capture.

        Args:
            path: The asset path to inspect.

        Returns:
            Whether the asset is identified as a Remix capture.
        """
        try:
            layer = Sdf.Layer.OpenAsAnonymous(path, metadataOnly=True)
        except Tf.ErrorException:
            return False

        return Setup.is_layer_a_capture_file(layer)

    @staticmethod
    def is_layer_a_capture_file(layer: Sdf.Layer) -> bool:
        if not layer:
            return False
        return layer.customLayerData.get(LayerTypeKeys.layer_type.value) == LayerType.capture.value

    def get_game_name(self, path: str) -> str:
        return self._layer_manager.get_game_name_from_path(path)

    def _check_directory(self) -> bool:
        if not self.__directory:
            carb.log_error("Please set the current directory")
            return False
        stem = Path(self.__directory).name
        if stem not in {constants.CAPTURE_FOLDER, constants.REMIX_CAPTURE_FOLDER}:
            carb.log_error(f"{self.__directory} is not a capture directory")
            return False
        return True

    @omni.usd.handle_exception
    async def deferred_get_capture_files(self, callback):
        wrapped_fn = _async_wrap(self.get_capture_files)
        result = await wrapped_fn()
        await callback(result)

    def get_capture_files_with_thumbnails(self, captures_directory: Path) -> list[tuple[str, str | None]]:
        """Return valid captures and their thumbnails in directory-list order.

        Args:
            captures_directory: Directory containing capture candidates.

        Returns:
            Ordered capture paths paired with optional thumbnail paths.
        """
        result, entries = omni.client.list(str(captures_directory))
        if result != omni.client.Result.OK:
            return []

        candidate_paths = [
            str(captures_directory / entry.relative_path)
            for entry in entries
            if entry.flags & omni.client.ItemFlags.READABLE_FILE
            and Path(entry.relative_path).suffix in constants.USD_EXTENSIONS
        ]

        def _validate_capture(capture_path: str) -> tuple[str, str | None] | None:
            if not self.is_capture_file(capture_path):
                return None
            return capture_path, self.get_capture_image(capture_path)

        with ThreadPoolExecutor(max_workers=_CAPTURE_VALIDATION_MAX_WORKERS) as executor:
            return [capture for capture in executor.map(_validate_capture, candidate_paths) if capture is not None]

    def get_capture_files(self) -> list[str]:
        def _get_files(_file):
            return _file.is_file() and _file.suffix in constants.USD_EXTENSIONS and self.is_capture_file(str(_file))

        if not self._check_directory():
            return []

        try:
            result = [str(path) for path in Path(self.__directory).iterdir() if _get_files(path)]
        except FileNotFoundError:
            return []

        return sorted(result, reverse=True)

    def get_capture_image(self, path: str) -> str | None:
        for folder in [".thumbs", "thumbs"]:
            # Some older capture thumbnails were saved with the .usd extension in the filename
            # so we check for both with and without the extension in the filename.
            image_path_with_extension = Path(path).parent / folder / f"{Path(path).name}.dds"
            image_path_without_extension = Path(path).parent / folder / f"{Path(path).stem}.dds"
            if image_path_with_extension.exists():
                return str(image_path_with_extension)
            if image_path_without_extension.exists():
                return str(image_path_without_extension)
        return None

    @staticmethod
    def get_hashes_from_capture_layer(layer: Sdf.Layer) -> tuple[dict[str, Sdf.Path], dict[str, set[str]]]:
        """
        Faster version that use pre defined prims from a capture layer

        Args:
            layer: The layer to traverse

        Returns:
            A dictionary of the various hashes found and their respective prims
        """
        result = {}
        # for replaced assets, if a prim is a key of this dictionary, we use the list as a value instead.
        # For example, for material, if a material as an override and this materials is assigned to multiple meshes
        # we set all meshes as "replaced".
        result_switch_grouped = {}
        for path in [constants.ROOTNODE_LOOKS, constants.ROOTNODE_MESHES, constants.ROOTNODE_LIGHTS]:
            prim = layer.GetObjectAtPath(path)
            if path == constants.ROOTNODE_MESHES:
                for child in prim.nameChildren:
                    mesh_hash = str(child.path)[-16:]
                    if constants.MATERIAL_RELATIONSHIP in child.relationships:
                        materials = child.relationships[constants.MATERIAL_RELATIONSHIP].targetPathList.explicitItems
                        # Always take the first material as there should never be more than 1 material here
                        mat_hash = str(materials[0])[-16:]
                        result[mat_hash] = materials[0]
                        if mat_hash not in result_switch_grouped:
                            result_switch_grouped[mat_hash] = set()
                        result_switch_grouped[mat_hash].add(mesh_hash)
                    result[mesh_hash] = child.path
            else:
                for child in prim.nameChildren:
                    result[str(child.path)[-16:]] = child.path
        return result, result_switch_grouped

    @omni.usd.handle_exception
    async def async_get_replaced_hashes(self, layer_path: str, replaced_items: list[str]) -> tuple[set[str], set[str]]:
        """
        Get the number of asset replaced from a capture layer and the current replacement layer

        Args:
            layer_path: the capture layer path
            replaced_items: list of hash from the replacement layer

        Returns:
            Replaced hash from the current layer path, all hashes from the current layer path
        """
        wrapped_fn = _async_wrap(functools.partial(Sdf.Layer.FindOrOpen, layer_path))
        _layer = await wrapped_fn()
        if _layer is None:
            return set(), set()
        hashes, grouped_hashes = self.get_captured_hashes(_layer, ignore_capture_check=True)
        captured_items = set()
        if hashes:
            captured_items = set(hashes.keys())
        replaced_result = set()
        for replaced_item in replaced_items:
            if replaced_item in replaced_result:
                continue
            # if this is a material was edited/replaced and the material is from mesh(es), we set the mesh(es)
            # as replaced asset(s) (not the material)
            mesh_from_mat = grouped_hashes.get(replaced_item, set())
            if mesh_from_mat:
                for mesh in mesh_from_mat:
                    replaced_result.add(mesh)
                continue
            if replaced_item in captured_items:
                replaced_result.add(replaced_item)
        all_assets_result = set()
        for captured_item in captured_items:
            if captured_item in all_assets_result or captured_item in grouped_hashes:
                continue
            all_assets_result.add(captured_item)
        return replaced_result, all_assets_result

    def get_captured_hashes(
        self, layer: Sdf.Layer, ignore_capture_check: bool = False
    ) -> tuple[dict[str, Sdf.Path], dict[str, set[str]]]:
        if not ignore_capture_check and not self.is_layer_a_capture_file(layer):
            return {}, {}
        return Setup.get_hashes_from_capture_layer(layer)

    def destroy(self):
        _reset_default_attrs(self)
