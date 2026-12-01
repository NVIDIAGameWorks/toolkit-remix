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

import concurrent.futures
import math
import multiprocessing
import re
from contextlib import contextmanager
from typing import TypeAlias

import omni.kit.commands
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import Event, get_eventdispatcher
from lightspeed.common import constants
from lightspeed.trex.asset_replacements.core.shared import Setup as _AssetReplacementsCore
from lightspeed.trex.utils.common.prim_utils import get_prototype as _get_prototype
from lightspeed.trex.utils.common.prim_utils import get_reference_file_paths as _get_reference_file_paths
from lightspeed.trex.utils.common.prim_utils import is_light as _is_light
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.flux.utils.common.decorators import ignore_function_decorator as _ignore_function_decorator
from omni.flux.utils.widget.usd.prims.string_field import UsdPrimNameField as _UsdPrimNameField
from omni.kit.usd.layers import LayerEventType, get_layers, layer_event_name
from pxr import Sdf, Usd, UsdGeom, UsdShade

from .listener import USDListener as _USDListener

HEADER_DICT = {0: "Path"}


class ItemInstance(ui.AbstractItem):
    """Item of the model that represents an instance"""

    def __init__(self, prim: Usd.Prim, parent: ItemInstancesGroup):
        super().__init__()
        self._parent = parent
        self._prim = prim
        self._path = str(prim.GetPath())
        self._value_model = ui.SimpleStringModel(self._path)
        self._field = None

    @property
    def parent(self):
        return self._parent

    @property
    def prim(self):
        return self._prim

    @property
    def path(self):
        return self._path

    @property
    def value_model(self):
        return self._value_model

    @property
    def field(self):
        return self._field

    @field.setter
    def field(self, value: _UsdPrimNameField):
        self._field = value

    def __repr__(self):
        return f"{self.__class__.__name__}('{self.path}')"


class ItemInstancesGroup(ui.AbstractItem):
    """Item of the model that groups together all instances of the same asset"""

    def __init__(self, instance_prims: list[Usd.Prim], parent: ItemAsset):
        super().__init__()
        self._parent = parent
        self._display = "Instance(s)"
        self._instances = [ItemInstance(instance_prim, self) for instance_prim in instance_prims]
        self._value_model = ui.SimpleStringModel(self._display)

    @property
    def parent(self):
        return self._parent

    @property
    def display(self):
        return self._display

    @property
    def instances(self):
        return self._instances

    @property
    def value_model(self):
        return self._value_model

    def __repr__(self):
        return f'"{self.display}"'


class ItemLiveLightGroup(ui.AbstractItem):
    """Item of the model that groups together lights"""

    def __init__(self, parent: ItemAsset, context_name: str):
        super().__init__()
        self._parent = parent
        self._context_name = context_name
        self._display = "Stage light(s)"
        self._lights = [
            ItemPrim(child, None, self, context_name, from_live_light_group=True) for child in self.get_live_lights()
        ]
        self._value_model = ui.SimpleStringModel(self._display)

    def get_live_lights(self) -> list[Usd.Prim]:
        """Get lights that are not from a ref"""
        core = _AssetReplacementsCore(self._context_name)
        children = core.get_children_from_prim(
            self.parent.prim, only_prim_not_from_ref=True, level=1, skip_remix_ref=True
        )
        return [child for child in children if _is_light(child)]

    @property
    def parent(self):
        return self._parent

    @property
    def display(self):
        return self._display

    @property
    def lights(self):
        return self._lights

    @property
    def value_model(self):
        return self._value_model

    def __repr__(self):
        return f'"{self.display}"'


class ItemAddNewReferenceFile(ui.AbstractItem):
    """Item of the model that represents a button to add a new file reference"""

    def __init__(self, prim: Usd.Prim, parent: ItemAsset):
        super().__init__()
        self._parent = parent
        self._prim = prim
        self._display = "Add new reference..."
        self._value_model = ui.SimpleStringModel(self._display)

    @property
    def parent(self):
        return self._parent

    @property
    def prim(self):
        return self._prim

    @property
    def display(self):
        return self._display

    @property
    def value_model(self):
        return self._value_model

    def __repr__(self):
        return f'"{self.display}"'


class ItemAddNewLiveLight(ui.AbstractItem):
    """Item of the model that represents a button to add a new light"""

    def __init__(self, prim: Usd.Prim, parent: ItemAsset):
        super().__init__()
        self._parent = parent
        self._prim = prim
        self._display = "Add new stage light..."
        self._value_model = ui.SimpleStringModel(self._display)

    @property
    def parent(self):
        return self._parent

    @property
    def prim(self):
        return self._prim

    @property
    def display(self):
        return self._display

    @property
    def value_model(self):
        return self._value_model

    def __repr__(self):
        return f'"{self.display}"'


class ItemPrim(ui.AbstractItem):
    """Item of the model that represents a prim"""

    def __init__(
        self,
        prim: Usd.Prim,
        reference_item: ItemReferenceFile | None,
        parent: ItemPrim | ItemReferenceFile,
        context_name: str,
        from_live_light_group: bool = False,
    ):
        super().__init__()
        self._parent = parent
        self._reference_item = reference_item
        self._prim = prim
        self._from_live_light_group = from_live_light_group
        self._path = str(prim.GetPath())
        self._value_model = ui.SimpleStringModel(self._path)
        core = _AssetReplacementsCore(context_name)
        children = core.filter_imageable_prims(core.get_children_from_prim(self._prim, level=1))
        scope_without = core.get_scope_prims_without_imageable_children(children)
        self._child_prim_items = [
            ItemPrim(child, reference_item, self, context_name, from_live_light_group=from_live_light_group)
            for child in children
            if child not in scope_without
        ]
        self._field = None

    @property
    def from_live_light_group(self):
        return self._from_live_light_group

    def is_usd_light(self):
        return _is_light(self._prim)

    @property
    def reference_item(self):
        return self._reference_item

    @property
    def parent(self):
        return self._parent

    @property
    def prim(self):
        return self._prim

    @property
    def path(self):
        return self._path

    @property
    def value_model(self):
        return self._value_model

    @property
    def child_prim_items(self):
        return self._child_prim_items

    @property
    def field(self):
        return self._field

    @field.setter
    def field(self, value: _UsdPrimNameField):
        self._field = value

    def is_mesh(self) -> bool:
        return bool(self.prim.IsA(UsdGeom.Mesh))

    def is_geomsubset(self) -> bool:
        return bool(self.prim.IsA(UsdGeom.Subset))

    def is_xformable(self) -> bool:
        return bool(UsdGeom.Xformable(self.prim))

    def is_scope(self) -> bool:
        return bool(UsdGeom.Scope(self.prim))

    def __repr__(self):
        return f"{self.__class__.__name__}('{self.path}')"


class ItemReferenceFile(ui.AbstractItem):
    """Item of the model that represents an asset file reference"""

    def __init__(
        self,
        prim: Usd.Prim,
        ref: Sdf.Reference,
        layer: Sdf.Layer,
        ref_index: int,
        size_ref_index: int,
        parent: ItemAsset,
        context_name: str,
    ):
        super().__init__()
        self._parent = parent
        self._prim = prim
        self._ref = ref
        self._path = str(ref.assetPath)
        self._absolute_path = layer.ComputeAbsolutePath(self._path)
        self._layer = layer
        self._ref_index = ref_index
        self._size_ref_index = size_ref_index
        self._value_model = ui.SimpleStringModel(self._path)
        core = _AssetReplacementsCore(context_name)
        children = core.get_prim_from_ref_items([self], [self], only_imageable=True, level=1)
        scope_without = core.get_scope_prims_without_imageable_children(children)
        # we ignore Looks scopes
        self._child_prim_items = [
            ItemPrim(child, self, self, context_name)
            for child in children
            if child not in scope_without and not child.GetAttribute(constants.IS_REMIX_REF_ATTR).IsValid()
        ]

    @property
    def parent(self):
        return self._parent

    @property
    def prim(self):
        return self._prim

    @property
    def ref(self):
        return self._ref

    @property
    def path(self):
        return self._path

    @property
    def absolute_path(self):
        return self._absolute_path

    @property
    def layer(self):
        return self._layer

    @property
    def ref_index(self):
        return self._ref_index

    @property
    def value_model(self):
        return self._value_model

    @property
    def size_ref_index(self):
        return self._size_ref_index

    @property
    def child_prim_items(self):
        return self._child_prim_items

    def __repr__(self):
        return f"{self.__class__.__name__}('{self.path}')"


class ItemAsset(ui.AbstractItem):
    """Item of the model that represents a captured asset prototype"""

    def __init__(self, prim: Usd.Prim, instance_prims: list[Usd.Prim], context_name: str):
        super().__init__()
        # top prototype prim that references the original captured asset file
        self._prim = prim
        self._path = str(prim.GetPath())
        self._value_model = ui.SimpleStringModel(self._path)

        self._add_new_reference_item = ItemAddNewReferenceFile(self._prim, self)
        self._add_new_live_light = ItemAddNewLiveLight(self._prim, self)
        self._live_light_group = ItemLiveLightGroup(self, context_name)
        # instance also for light, to have a selected item to show properties
        self._instance_group_item = ItemInstancesGroup(instance_prims, self)
        prim_paths, total_ref = _get_reference_file_paths(self._prim)
        self._reference_items = [
            ItemReferenceFile(_prim, ref, layer, i, total_ref, self, context_name)
            for _prim, ref, layer, i in prim_paths
        ]
        self._field = None

    def is_light(self) -> bool:
        regex_pattern = re.compile(constants.REGEX_LIGHT_PATH)
        return bool(regex_pattern.match(self._path))

    def is_mesh(self) -> bool:
        regex_pattern = re.compile(constants.REGEX_MESH_PATH)
        return bool(regex_pattern.match(self._path))

    @property
    def prim(self):
        return self._prim

    @property
    def path(self):
        return self._path

    @property
    def value_model(self):
        return self._value_model

    @property
    def add_new_reference_item(self):
        return self._add_new_reference_item

    @property
    def add_new_live_light(self):
        return self._add_new_live_light

    @property
    def live_light_group(self):
        return self._live_light_group

    @property
    def instance_group_item(self):
        return self._instance_group_item

    @property
    def reference_items(self):
        return self._reference_items

    @property
    def field(self):
        return self._field

    @field.setter
    def field(self, value: _UsdPrimNameField):
        self._field = value

    def __repr__(self):
        return f"{self.__class__.__name__}('{self.path}')"


# list of concrete item types
AnyItemType: TypeAlias = (
    ItemAsset
    | ItemReferenceFile
    | ItemAddNewReferenceFile
    | ItemAddNewLiveLight
    | ItemLiveLightGroup
    | ItemInstancesGroup
    | ItemInstance
    | ItemPrim
)


class ListModel(ui.AbstractItemModel):
    """List model of actions"""

    def __init__(self, context_name):
        super().__init__()
        self.default_attr = {
            "_stage": None,
            "_ignore_refresh": None,
            "_stage_event": None,
            "_layer_event": None,
            "_usd_listener": None,
        }
        for attr, value in self.default_attr.items():
            setattr(self, attr, value)
        self.__children: list[ItemAsset] = []
        self.__children_last_get_all_items: list[ItemAsset] = []
        self.__children_last_get_all_items_last_result: list[AnyItemType] = []
        self.__children_last_get_all_items_by_type: list[ItemAsset] = []
        self.__children_last_get_all_items_by_type_result: dict[type[AnyItemType], list[AnyItemType]] = {}
        self._stage: Usd.Stage | None = None
        self._ignore_refresh = False
        self._context_name = context_name
        self._context = omni.usd.get_context(context_name)
        self._stage_event = None
        self._layer_event = None
        self._usd_listener = _USDListener()

    def set_ignore_refresh(self, value):
        self._ignore_refresh = value

    @contextmanager
    def disable_refresh(self):
        """
        Disable refresh temporarily
        """
        self._ignore_refresh = True
        try:
            yield
        finally:
            self._ignore_refresh = False

    @contextmanager
    def refresh_only_at_the_end(self):
        """
        Disable refresh temporarily
        """
        self._ignore_refresh = True
        try:
            yield
        finally:
            self._ignore_refresh = False
            omni.kit.commands.execute(
                "LightspeedRefreshSelectionTree",
                model=self,
            )

    @property
    def stage(self):
        return self._context.get_stage()

    def enable_listeners(self, value):
        if value:
            self._usd_listener.add_model(self)
            self._stage_event = [
                get_eventdispatcher().observe_event(
                    event_name=self._context.stage_event_name(omni.usd.StageEventType.OPENED),
                    on_event=self._on_stage_opened,
                    observer_name="lightspeed.trex.selection_tree.widget:ListModel._on_stage_opened",
                ),
                get_eventdispatcher().observe_event(
                    event_name=self._context.stage_event_name(omni.usd.StageEventType.SELECTION_CHANGED),
                    on_event=self._on_selection_changed,
                    observer_name="lightspeed.trex.selection_tree.widget:ListModel._on_selection_changed",
                ),
            ]
            layers = get_layers()
            self._layer_event = [
                get_eventdispatcher().observe_event(
                    event_name=layer_event_name(event_type),
                    on_event=self._on_layer_event,
                    filter=layers.get_event_key(),
                    observer_name="lightspeed.trex.selection_tree.widget:ListModel._on_layer_event",
                )
                for event_type in (
                    LayerEventType.SUBLAYERS_CHANGED,
                    LayerEventType.MUTENESS_STATE_CHANGED,
                    LayerEventType.MUTENESS_SCOPE_CHANGED,
                )
            ]
        else:
            self._usd_listener.remove_model(self)
            self._stage_event = None

    def _on_layer_event(self, _event: Event):
        self.refresh()
        if self._ignore_refresh:
            self._ignore_refresh = False

    def _on_stage_opened(self, _event):
        """Register the model with the USD listener again when a stage exists.

        Args:
            _event: Unused stage open event.
        """
        # Register the USD listener again when a new stage opens.
        self._usd_listener.remove_model(self)
        if self.stage:
            self._usd_listener.add_model(self)

    def _on_selection_changed(self, _event):
        """Refresh the model and clear the refresh suppression flag after a selection change.

        Args:
            _event: Unused selection change event.
        """
        self.refresh()
        if self._ignore_refresh:
            self._ignore_refresh = False

    def __get_prototype_from_path(self, path) -> str | None:
        if path.startswith(constants.MESH_PATH) or path.startswith(constants.LIGHT_PATH):
            return path
        prim = self.stage.GetPrimAtPath(path)
        if not prim.IsValid():
            return None

        root_node = prim.GetPrimIndex().rootNode
        if root_node and root_node.children:
            return str(root_node.children[0].path)

        # Fallback to regex-based instance-to-prototype substitution for USD structures
        # where PrimIndex composition arc resolution fails (e.g., certain Composer exports)
        prototype_prim = _get_prototype(prim)
        if prototype_prim is not None:
            return str(prototype_prim.GetPath())

        return None

    @staticmethod
    def __get_reference_prims(prims) -> dict[Usd.Prim, list[Sdf.Path]]:
        prim_paths = {}
        regex_pattern = re.compile(constants.REGEX_LIGHT_PATH)
        for prim in prims:
            if regex_pattern.match(str(prim.GetPath())):
                prim_paths[prim] = [prim.GetPath()]
            else:
                for prim_spec in prim.GetPrimStack():
                    items = prim_spec.referenceList.prependedItems
                    for item in items:
                        if not item.primPath:
                            continue
                        if prim in prim_paths:
                            prim_paths[prim].append(item.primPath)
                        else:
                            prim_paths[prim] = [item.primPath]

        return prim_paths

    def __get_model_from_prototype_path(self, path: str, roots_by_path: dict[str, str | None]) -> str | None:
        visited_paths = []
        root = None
        while True:
            if path in roots_by_path:
                root = roots_by_path[path]
                break
            visited_paths.append(path)
            if not path.startswith(constants.MESH_PATH) and not path.startswith(constants.LIGHT_PATH):
                break

            prim = self.stage.GetPrimAtPath(path)
            if not prim.IsValid():
                break
            if prim.IsA(UsdShade.Material):
                break

            regex_pattern = re.compile(constants.REGEX_MESH_PATH)
            if regex_pattern.match(path) and str(prim.GetPath().GetParentPath()) == constants.ROOTNODE_MESHES:
                root = path
                break
            regex_pattern = re.compile(constants.REGEX_LIGHT_PATH)
            if path.startswith(constants.LIGHT_PATH) and regex_pattern.match(prim.GetName()):
                root = path
                break

            parent = prim.GetParent()
            if not parent or not parent.IsValid():
                break
            path = str(parent.GetPath())

        for visited_path in visited_paths:
            roots_by_path[visited_path] = root
        return root

    def __get_instances_by_mesh(self, paths: list[str]) -> dict[Sdf.Path, list[Usd.Prim]]:
        if not self.stage:
            return {}

        iterator = list(iter(Usd.PrimRange.Stage(self.stage, Usd.PrimIsActive & Usd.PrimIsDefined & Usd.PrimIsLoaded)))

        # extract hashes from paths
        hashes = set()
        regex_inst_pattern = re.compile(constants.REGEX_HASH)
        for path in paths:
            match = regex_inst_pattern.match(path)
            if not match:
                continue
            hashes.add(match.groups()[2])

        result = {}
        futures = []
        cpu_count = multiprocessing.cpu_count()
        # we can use threadpool here because we are just reading the stage
        # Use exact number of cpu count as max worker: this is faster that letting Python doing it
        # Divide the iter by group that fit the  max worker
        with concurrent.futures.ThreadPoolExecutor(max_workers=cpu_count) as executor:
            to_send = []
            size_iter = len(iterator)
            group_size = math.ceil(size_iter / cpu_count)
            for i, prim in enumerate(iterator):
                match = regex_inst_pattern.match(prim.GetName())
                if not match or match.groups()[2] not in hashes:
                    if i == size_iter - 1 and to_send:
                        futures.append(executor.submit(self.__get_reference_prims, to_send))
                    continue
                if i == size_iter - 1 and to_send:
                    futures.append(executor.submit(self.__get_reference_prims, to_send))
                    continue
                to_send.append(prim)
                if len(to_send) == group_size:
                    futures.append(executor.submit(self.__get_reference_prims, to_send))
                    to_send = []

            regex_pattern = re.compile(constants.REGEX_LIGHT_PATH)
            for future in concurrent.futures.as_completed(futures):
                refs = future.result()
                for prim, ref in refs.items():
                    if ref and ref[0] == prim.GetPath() and not regex_pattern.match(str(prim.GetPath())):
                        continue
                    if ref and ref[0] in result and prim not in result[ref[0]]:
                        result[ref[0]].append(prim)
                    elif ref and ref[0] not in result:
                        result[ref[0]] = [prim]
        return result

    def select_prim_paths(self, paths: list[str]):
        current_selection = self._context.get_selection().get_selected_prim_paths()
        if sorted(paths) != sorted(current_selection):
            self._ignore_refresh = True
            self._context.get_selection().set_selected_prim_paths(paths, True)

    @_ignore_function_decorator(attrs=["_ignore_refresh"])
    def refresh(self):
        """Refresh the list"""

        split_re = re.compile(r"(\d+)")

        # analyze the selected path
        def atoi(text):
            return int(text) if text.isdigit() else text

        def natural_keys(text):
            """
            Sort item with number inside

            Args:
                text: the text to sort

            Returns:
                Sorted items
            """
            return [atoi(c) for c in split_re.split(text)]

        asset_items: list[ItemAsset] = []
        if self.stage:
            paths = self._context.get_selection().get_selected_prim_paths()
            if paths:
                meshes = []
                seen_meshes = set()
                roots_by_path = {}
                for path in paths:
                    # first, we try to find the mesh_ from the selection
                    mesh = self.__get_prototype_from_path(path)
                    if not mesh or mesh in seen_meshes:
                        continue
                    mesh_model = self.__get_model_from_prototype_path(mesh, roots_by_path)
                    if not mesh_model or mesh_model in seen_meshes:
                        continue
                    meshes.append(mesh_model)
                    seen_meshes.add(mesh_model)
                instances_data = self.__get_instances_by_mesh(meshes) if meshes else {}
                for mesh in meshes:
                    mesh_prim = self.stage.GetPrimAtPath(mesh)
                    sdf_mesh_path = mesh_prim.GetPath()
                    asset_items.append(
                        ItemAsset(
                            mesh_prim,
                            sorted(instances_data.get(sdf_mesh_path, []), key=lambda x: natural_keys(x.GetName())),
                            self._context_name,
                        )
                    )
        self.__children = asset_items
        self._item_changed(None)

    def get_item_children_type(
        self,
        item_type: type[AnyItemType],
    ) -> list[AnyItemType]:
        result = []

        def get_children(_items):
            for item in _items:
                if isinstance(item, item_type):
                    result.append(item)
                get_children(self.get_item_children(item))

        get_children(self.__children)
        return result

    @staticmethod
    def __get_item_parent(item: AnyItemType | None) -> AnyItemType | None:
        if item is None or isinstance(item, ItemAsset):
            return None
        return item.parent

    def get_first_item_parent_type(
        self,
        item: AnyItemType,
        item_type: type[AnyItemType],
    ) -> AnyItemType | None:
        def get_parent(_item):
            if isinstance(_item, item_type):
                return _item
            parent = self.__get_item_parent(_item)
            if parent:
                return get_parent(parent)
            return None

        return get_parent(item)

    def get_all_items(self):
        # opti cache
        if self.__children == self.__children_last_get_all_items:
            return self.__children_last_get_all_items_last_result
        result = []

        def get_children(_items):
            for item in _items:
                result.append(item)
                get_children(self.get_item_children(item))

        get_children(self.__children)
        self.__children_last_get_all_items = self.__children
        self.__children_last_get_all_items_last_result = result
        return result

    def get_all_items_by_type(self) -> dict[type[AnyItemType], list[AnyItemType]]:
        """Recursively get all items by type"""
        # opti cache
        if self.__children == self.__children_last_get_all_items_by_type:
            return self.__children_last_get_all_items_by_type_result
        result = {}

        def get_children(_items: list[AnyItemType]):
            for item in _items:
                typ = type(item)
                if typ not in result:
                    result[typ] = []
                result[typ].append(item)
                get_children(self.get_item_children(item))

        get_children(self.__children)
        self.__children_last_get_all_items_by_type = self.__children
        self.__children_last_get_all_items_by_type_result = result
        return result

    def get_parent_item(self, item):
        """Get the parent item of the given item."""
        parent = self.__get_item_parent(item)
        if not parent:
            return None
        if isinstance(parent, (ItemAsset, ItemPrim)):
            return parent
        if isinstance(parent, ItemLiveLightGroup):
            lights = parent.lights
            if lights:
                remaining_lights = [light for light in lights if light != item]
                if remaining_lights:
                    return remaining_lights[0]
        return self.get_parent_item(parent)

    def get_root_asset_item(self, item):
        """Get the root asset item parent of the given item."""
        parent = self.__get_item_parent(item)
        if not parent:
            return None
        if isinstance(parent, ItemAsset):
            return parent
        return self.get_root_asset_item(parent)

    def get_item_children(self, item: AnyItemType = None) -> list[AnyItemType]:
        """Returns all the children when the widget asks it."""
        if item is None:
            return self.__children
        if isinstance(item, ItemAsset):
            result = []
            if not item.is_light():
                result = item.reference_items + [item.add_new_reference_item]
            if item.live_light_group and item.live_light_group.lights:
                result.append(item.live_light_group)
            result.append(item.add_new_live_light)
            # instance also for light, to have a selected itme to show properties
            result.append(item.instance_group_item)
            return result
        if isinstance(item, ItemLiveLightGroup):
            return item.lights
        if isinstance(item, ItemInstancesGroup):
            return item.instances
        if isinstance(item, (ItemReferenceFile, ItemPrim)):
            return item.child_prim_items
        return []

    def get_item_value_model_count(self, item):
        """The number of columns"""
        return len(HEADER_DICT.keys())

    def get_item_value_model(self, item, column_id):
        """
        Return value model.
        It's the object that tracks the specific value.
        In our case we use ui.SimpleStringModel.
        """
        if column_id == 0:
            return item.value_model
        return None

    def destroy(self):
        _reset_default_attrs(self)

    def notify_item_changed(self, item):
        """Notify the TreeView that a single item needs to be redrawn."""
        self._item_changed(item)


class LightspeedRefreshSelectionTree(omni.kit.commands.Command):
    def __init__(self, model: ListModel):
        self._model = model

    def do(self):
        self._model.refresh()

    def undo(self):
        self._model.refresh()
