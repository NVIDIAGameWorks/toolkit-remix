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

import asyncio
import functools
import os
import re
import typing
from collections.abc import Callable

import omni.kit.app
import omni.kit.clipboard
import omni.ui as ui
import omni.usd
from lightspeed.common import constants
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.trex.asset_replacements.core.shared.setup import Setup as _AssetReplacementsCoreSetup
from lightspeed.trex.utils.common.prim_utils import get_transferable_prim_specs as _get_transferable_prim_specs
from lightspeed.trex.utils.common.prim_utils import (
    get_transferable_reference_specs as _get_transferable_reference_specs,
)
from lightspeed.trex.utils.widget.dialogs import confirm_remove_prim_overrides as _confirm_remove_prim_overrides
from omni.flux.prim_name.widget import UsdPrimNameField as _UsdPrimNameField
from omni.flux.utils.common import Event as _Event
from omni.flux.utils.common import EventSubscription as _EventSubscription
from omni.flux.utils.common import deferred_destroy_tasks as _deferred_destroy_tasks
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs

from .model import HEADER_DICT
from .model import AnyItemType as _AnyItemType
from .model import ItemAddNewLiveLight as _ItemAddNewLiveLight
from .model import ItemAddNewReferenceFile as _ItemAddNewReferenceFileMesh
from .model import ItemAsset as _ItemAsset
from .model import ItemInstance as _ItemInstance
from .model import ItemInstancesGroup as _ItemInstancesGroup
from .model import ItemLiveLightGroup as _ItemLiveLightGroup
from .model import ItemPrim as _ItemPrim
from .model import ItemReferenceFile as _ItemReferenceFile

if typing.TYPE_CHECKING:
    from pxr import Usd


class Delegate(ui.AbstractItemDelegate):
    """Delegate of the action lister"""

    DEFAULT_IMAGE_ICON_SIZE = 24
    _ICON_SIZE = ui.Pixel(16)
    _SPACING_MD = ui.Pixel(8)

    def __init__(self, context_name: str = ""):
        """Create the selection-tree delegate.

        Args:
            context_name: USD context name used for layer-transfer eligibility checks.
        """
        super().__init__()

        self._default_attr = {
            "_primary_selection": None,
            "_secondary_selection": None,
            "_background_rectangle": None,
            "_context_name": None,
            "_layer_manager": None,
            "_valid_transfer_layer_identifiers": None,
            "_clear_valid_transfer_layer_identifiers_task": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)

        self._primary_selection = []
        self._secondary_selection = []
        self._background_rectangle = {}
        self._context_name = context_name
        self._layer_manager = _LayerManagerCore(context_name)
        self._valid_transfer_layer_identifiers = None
        self._clear_valid_transfer_layer_identifiers_task = None

        # Populated during a right click event within `_show_copy_menu` to avoid garbage collection
        self._context_menu: ui.Menu | None = None

        self.__on_delete_reference = _Event()
        self.__on_delete_prim = _Event()
        self.__on_duplicate_reference = _Event()
        self.__on_duplicate_prim = _Event()
        self.__on_frame_prim = _Event()
        self.__on_item_expanded = _Event()
        self.__on_transfer_reference = _Event()
        self.__on_transfer_prim = _Event()

        self._asset_core = _AssetReplacementsCoreSetup(context_name)

    def _duplicate_reference(self, item: _ItemReferenceFile):
        """Call the event object that has the list of functions"""
        self.__on_duplicate_reference(item)

    def subscribe_duplicate_reference(self, function: Callable[[_ItemReferenceFile], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_duplicate_reference, function)

    def _duplicate_prim(self, item: _ItemPrim):
        """Call the event object that has the list of functions"""
        self.__on_duplicate_prim(item)

    def subscribe_duplicate_prim(self, function: Callable[[_ItemPrim], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_duplicate_prim, function)

    def _delete_reference(self, item: _ItemReferenceFile):
        """Call the event object that has the list of functions"""
        self.__on_delete_reference(item)

    def subscribe_delete_reference(self, function: Callable[[_ItemReferenceFile], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_delete_reference, function)

    def _delete_prim(self, item: _ItemPrim):
        """Call the event object that has the list of functions"""
        self.__on_delete_prim(item)

    def subscribe_delete_prim(self, function: Callable[[_ItemPrim], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_delete_prim, function)

    def _frame_prim(self, prim: Usd.Prim):
        """Call the event object that has the list of functions"""
        self.__on_frame_prim(prim)

    def subscribe_frame_prim(self, function: Callable[[Usd.Prim], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_frame_prim, function)

    def subscribe_item_expanded(self, function: Callable[[_AnyItemType, bool], None]):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_item_expanded, function)

    def _transfer_reference(self, item: _ItemReferenceFile):
        """Call the event object that has the list of functions."""
        self.__on_transfer_reference(item)

    def subscribe_transfer_reference(self, function: Callable[[_ItemReferenceFile], None]):
        """Subscribe to reference transfer requests.

        Args:
            function: Callback invoked with the reference-file item to transfer.

        Returns:
            Subscription object that automatically unsubscribes when destroyed.
        """
        return _EventSubscription(self.__on_transfer_reference, function)

    def _transfer_prim(self, item: _ItemPrim):
        """Call the event object that has the list of functions."""
        self.__on_transfer_prim(item)

    def subscribe_transfer_prim(self, function: Callable[[_ItemPrim], None]):
        """Subscribe to prim transfer requests.

        Args:
            function: Callback invoked with the prim item to transfer.

        Returns:
            Subscription object that automatically unsubscribes when destroyed.
        """
        return _EventSubscription(self.__on_transfer_prim, function)

    def reset(self):
        self._primary_selection = []
        self._secondary_selection = []
        self._background_rectangle = {}
        self._valid_transfer_layer_identifiers = None

        self._context_menu = None

    @omni.usd.handle_exception
    async def _clear_valid_transfer_layer_identifiers_after_update(self):
        await omni.kit.app.get_app().next_update_async()
        self._valid_transfer_layer_identifiers = None
        self._clear_valid_transfer_layer_identifiers_task = None

    def _get_valid_transfer_layer_identifiers(self) -> set[str]:
        if self._valid_transfer_layer_identifiers is None:
            self._valid_transfer_layer_identifiers = {
                layer.identifier for layer in self._layer_manager.get_valid_transfer_target_layers()
            }
            if self._clear_valid_transfer_layer_identifiers_task is None:
                self._clear_valid_transfer_layer_identifiers_task = asyncio.ensure_future(
                    self._clear_valid_transfer_layer_identifiers_after_update()
                )
        return self._valid_transfer_layer_identifiers

    @staticmethod
    def get_item_expansion_key(item: _AnyItemType) -> str | None:
        """Return a stable, rebuild-safe key for tracking this item's expansion state.

        The key format varies by item type:

        - ``_ItemAsset``: the USD prim path of the asset (e.g. ``/RootNode/meshes/mesh_ABC/mesh``).
        - ``_ItemReferenceFile``: the relative asset file path stored on the item
          (e.g. ``./assets/model.fbx``). Note this is a file path, not a USD prim path.
        - ``_ItemPrim``: the USD prim path of the prim (e.g. ``/RootNode/meshes/mesh_ABC/mesh``).
        - ``_ItemLiveLightGroup``: a synthetic sentinel of the form
          ``<parent_prim_path>/__live_lights__``.
        - ``_ItemInstancesGroup``: a synthetic sentinel of the form
          ``<parent_prim_path>/__instances__``.

        These key spaces are heterogeneous; keys from different item types must not be
        compared against each other. Returns ``None`` for item types that are not
        expandable or do not need expansion tracking.
        """
        if isinstance(item, (_ItemAsset, _ItemReferenceFile, _ItemPrim)):
            return item.path
        if isinstance(item, _ItemLiveLightGroup):
            return f"{item.parent.path}/__live_lights__"
        if isinstance(item, _ItemInstancesGroup):
            return f"{item.parent.path}/__instances__"
        return None

    def __generate_tool_tip(self, item: _AnyItemType) -> str:
        if isinstance(item, _ItemAsset):
            return item.path
        if isinstance(item, _ItemReferenceFile):
            return f"Reference: {item.path}"
        if isinstance(
            item, (_ItemAddNewReferenceFileMesh, _ItemAddNewLiveLight, _ItemLiveLightGroup, _ItemInstancesGroup)
        ):
            return item.display
        if isinstance(item, _ItemInstance):
            return f"Instance: {item.path}"
        if isinstance(item, _ItemPrim):
            return f"Prim: {item.path}"
        return f"{item.__class__.__name__}: "

    def _show_transfer_menu(self, button: int, label: str, triggered_fn: Callable[[], None]) -> None:
        if button != 0:
            return
        if self._context_menu is not None:
            self._context_menu.destroy()
        self._context_menu = ui.Menu("Transfer Menu")
        with self._context_menu:
            ui.MenuItem(label, triggered_fn=triggered_fn)
        self._context_menu.show()

    def _build_transfer_button(
        self,
        *,
        enabled: bool,
        tooltip: str,
        menu_label: str,
        triggered_fn: Callable[[], None],
        identifier: str,
    ) -> None:
        with ui.VStack(width=self._ICON_SIZE, height=self._ICON_SIZE):
            ui.Spacer()
            ui.Image(
                "",
                height=self._ICON_SIZE,
                width=self._ICON_SIZE,
                name="More" if enabled else "MoreDisabled",
                tooltip=tooltip,
                enabled=True,
                opaque_for_mouse_events=enabled,
                mouse_pressed_fn=(
                    (lambda _x, _y, b, _m: self._show_transfer_menu(b, menu_label, triggered_fn)) if enabled else None
                ),
                identifier=identifier,
            )
            ui.Spacer()

    def _on_expand_clicked(self, button, item, expanded):
        if button != 0:
            return
        self.__on_item_expanded(item, expanded)

    def build_branch(self, model, item, column_id, level, expanded):
        """Create a branch widget that opens or closes subtree"""
        if column_id == 0:
            with ui.ZStack(mouse_hovered_fn=lambda hovered: self._on_item_hovered(hovered, item)):
                if id(item) not in self._background_rectangle:
                    self._background_rectangle[id(item)] = []
                self._background_rectangle[id(item)].append(
                    ui.Rectangle(
                        height=self.DEFAULT_IMAGE_ICON_SIZE,
                        style_type_name_override=self.__get_item_background_style(item),
                    )
                )
                with ui.VStack():
                    ui.Spacer()
                    with ui.HStack(width=16 * (level + 2), height=self.DEFAULT_IMAGE_ICON_SIZE):
                        ui.Spacer(width=ui.Pixel(16 * (level + 1)))
                        if model.can_item_have_children(item):
                            # Draw the +/- icon; fire the expansion event only on click, not on render
                            style_type_name_override = "TreeView.Item.Minus" if expanded else "TreeView.Item.Plus"
                            with ui.VStack(
                                width=ui.Pixel(16),
                                mouse_pressed_fn=lambda x, y, b, m: self._on_expand_clicked(b, item, not expanded),
                            ):
                                ui.Spacer(width=0)
                                ui.Image(
                                    "",
                                    width=10,
                                    height=10,
                                    style_type_name_override=style_type_name_override,
                                    identifier="Expand",
                                )
                                ui.Spacer(width=0)
                        else:
                            ui.Spacer(width=ui.Pixel(16))
                    ui.Spacer()

    # noinspection PyUnusedLocal
    def build_widget(self, model, item, column_id, level, expanded):
        """Create a widget per item"""
        if item is None:
            return
        if column_id == 0:
            with ui.HStack(mouse_hovered_fn=lambda hovered: self._on_item_hovered(hovered, item)):
                with ui.ZStack():
                    if id(item) not in self._background_rectangle:
                        self._background_rectangle[id(item)] = []
                    self._background_rectangle[id(item)].append(
                        ui.Rectangle(style_type_name_override=self.__get_item_background_style(item))
                    )
                    with ui.HStack():
                        if isinstance(
                            item,
                            (
                                _ItemAsset,
                                _ItemReferenceFile,
                                _ItemAddNewReferenceFileMesh,
                                _ItemAddNewLiveLight,
                                _ItemLiveLightGroup,
                                _ItemInstancesGroup,
                                _ItemPrim,
                            ),
                        ):
                            with ui.HStack():
                                ui.Spacer(height=0, width=ui.Pixel(8))
                                with ui.VStack(width=ui.Pixel(16)):
                                    ui.Spacer(width=0)
                                    if isinstance(item, _ItemReferenceFile):
                                        ui.Image("", height=ui.Pixel(16), name="Collection")
                                    elif isinstance(item, _ItemAsset):
                                        ui.Image("", height=ui.Pixel(16), name="Mesh")
                                    elif isinstance(item, (_ItemAddNewReferenceFileMesh, _ItemAddNewLiveLight)):
                                        ui.Image("", height=ui.Pixel(16), name="Add")
                                    elif isinstance(item, _ItemInstancesGroup):
                                        ui.Image(
                                            "",
                                            height=ui.Pixel(16),
                                            name="FolderClosed",
                                            identifier="branch_instance_group",
                                        )
                                    elif isinstance(item, _ItemLiveLightGroup):
                                        ui.Image("", height=ui.Pixel(16), name="Light")
                                    elif isinstance(item, _ItemPrim):
                                        icon = ""
                                        if item.is_geomsubset():
                                            icon = "GeomSubset"
                                        elif item.is_mesh():
                                            icon = "Mesh"
                                        elif item.is_usd_light():
                                            icon = f"{item.prim.GetTypeName()}Static"
                                        elif item.is_xformable():
                                            icon = "Xform"
                                        elif item.is_scope():
                                            icon = "Scope"
                                        ui.Image("", height=ui.Pixel(16), name=icon)
                                    ui.Spacer(width=0)
                        else:
                            ui.Spacer(width=ui.Pixel(24))
                        ui.Spacer(height=0, width=ui.Pixel(8))
                        with ui.HStack():
                            tooltip = self.__generate_tool_tip(item)
                            with ui.ZStack(
                                height=ui.Pixel(self.DEFAULT_IMAGE_ICON_SIZE),
                                mouse_pressed_fn=lambda x, y, b, m: self._on_item_mouse_pressed(b, item),
                            ):
                                # A parent tooltip hides the tooltips of its children. Put the row tooltip
                                # behind the name so that the name field shows its own tooltips.
                                ui.Rectangle(name="TransparentBackground", identifier="item_row", tooltip=tooltip)
                                with ui.Frame(horizontal_clipping=True):
                                    if isinstance(item, _ItemAsset):
                                        _UsdPrimNameField(
                                            prim_path=item.prim.GetPath(),
                                            context_name=self._context_name,
                                            identifier="item_asset",
                                        )
                                    elif isinstance(item, _ItemPrim):
                                        _UsdPrimNameField(
                                            prim_path=item.prim.GetPath(),
                                            context_name=self._context_name,
                                            identifier="item_prim",
                                        )
                                    elif isinstance(item, _ItemReferenceFile):
                                        # The row shows the referenced file, not the prim name.
                                        asset_path = item.path
                                        _UsdPrimNameField(
                                            prim_path=item.prim.GetPath(),
                                            context_name=self._context_name,
                                            identifier="item_prim",
                                            display_text_fn=lambda _prim_path: os.path.basename(asset_path),
                                        )
                                    elif isinstance(item, (_ItemAddNewReferenceFileMesh, _ItemAddNewLiveLight)):
                                        ui.Label(
                                            item.display,
                                            name="PropertiesPaneSelectionTreeItem60",
                                            identifier="item_add_button",
                                        )
                                    elif isinstance(item, (_ItemInstancesGroup, _ItemLiveLightGroup)):
                                        ui.Label(
                                            item.display,
                                            name="PropertiesPaneSectionTreeItem",
                                            identifier="item_group",
                                        )
                                    elif isinstance(item, _ItemInstance):
                                        _UsdPrimNameField(
                                            prim_path=item.prim.GetPath(),
                                            context_name=self._context_name,
                                            identifier="item_instance",
                                        )
                            if isinstance(item, _ItemAsset):
                                ui.Spacer(height=0, width=self._SPACING_MD)
                                with ui.VStack(width=self._ICON_SIZE, content_clipping=True):
                                    ui.Spacer(width=0)
                                    ui.Image(
                                        "",
                                        height=self._ICON_SIZE,
                                        name="Restore",
                                        tooltip="Revert all modifications",
                                        mouse_released_fn=lambda x, y, b, m: self._on_reset_mouse_released(b, item),
                                        identifier="restore",
                                    )
                                    ui.Spacer(width=0)
                            elif isinstance(item, _ItemReferenceFile):
                                valid_layer_identifiers = self._get_valid_transfer_layer_identifiers()
                                reference_transfer_specs = _get_transferable_reference_specs(
                                    item.prim, item.ref, valid_layer_identifiers
                                )
                                can_transfer_reference = self._layer_manager.can_transfer_from_layers(
                                    (prim_spec.layer.identifier for prim_spec in reference_transfer_specs),
                                    valid_layer_identifiers,
                                )
                                reference_transfer_tooltip = (
                                    "Transfer this reference modification to another layer."
                                    if can_transfer_reference
                                    else (
                                        "No writable target layer is available."
                                        if reference_transfer_specs
                                        else "Captured references cannot be transferred."
                                    )
                                )
                                ui.Spacer(width=self._SPACING_MD)
                                with ui.VStack(
                                    width=0,
                                    content_clipping=True,
                                ):
                                    ui.Spacer(width=0)
                                    with ui.HStack(width=0, height=self._ICON_SIZE, spacing=self._SPACING_MD):
                                        self._build_transfer_button(
                                            enabled=can_transfer_reference,
                                            tooltip=reference_transfer_tooltip,
                                            menu_label="Transfer modification to...",
                                            triggered_fn=functools.partial(self._transfer_reference, item),
                                            identifier="reference_transfer_overrides",
                                        )
                                        ui.Image(
                                            "",
                                            height=self._ICON_SIZE,
                                            width=self._ICON_SIZE,
                                            name="TrashCan",
                                            tooltip="Delete the asset",
                                            mouse_released_fn=lambda x, y, b, m: self._on_delete_ref_mouse_released(
                                                b, item
                                            ),
                                            identifier="delete_reference",
                                        )
                                        ui.Image(
                                            "",
                                            height=self._ICON_SIZE,
                                            width=self._ICON_SIZE,
                                            name="Duplicate",
                                            tooltip="Duplicate the asset",
                                            mouse_released_fn=lambda x, y, b, m: self._on_duplicate_ref_mouse_released(
                                                b, item
                                            ),
                                            identifier="duplicate_reference",
                                        )
                                    ui.Spacer(width=0)
                            elif isinstance(item, _ItemInstance):
                                ui.Spacer(height=0, width=ui.Pixel(8))
                                with ui.VStack(
                                    width=ui.Pixel(16),
                                    content_clipping=True,
                                ):
                                    ui.Spacer(width=0)
                                    ui.Image(
                                        "",
                                        height=ui.Pixel(16),
                                        name="Frame",
                                        tooltip="Frame instance in the viewport",
                                        mouse_released_fn=lambda x, y, b, m: self._on_frame_mouse_released(b, item),
                                    )
                                    ui.Spacer(width=0)
                            elif isinstance(item, _ItemPrim) and item.is_usd_light() and item.from_live_light_group:
                                valid_layer_identifiers = self._get_valid_transfer_layer_identifiers()
                                prim_transfer_specs = _get_transferable_prim_specs(item.prim, valid_layer_identifiers)
                                can_transfer_prim = self._layer_manager.can_transfer_from_layers(
                                    (prim_spec.layer.identifier for prim_spec in prim_transfer_specs),
                                    valid_layer_identifiers,
                                )
                                ui.Spacer(width=self._SPACING_MD)
                                with ui.VStack(
                                    width=0,
                                    content_clipping=True,
                                ):
                                    ui.Spacer(width=0)
                                    with ui.HStack(width=0, height=self._ICON_SIZE, spacing=self._SPACING_MD):
                                        self._build_transfer_button(
                                            enabled=can_transfer_prim,
                                            tooltip="Transfer this stage light definition to another layer."
                                            if can_transfer_prim
                                            else "No writable target layer is available.",
                                            menu_label="Transfer definition to...",
                                            triggered_fn=functools.partial(self._transfer_prim, item),
                                            identifier="stage_light_transfer_overrides",
                                        )
                                        ui.Image(
                                            "",
                                            height=self._ICON_SIZE,
                                            width=self._ICON_SIZE,
                                            name="TrashCan",
                                            tooltip="Delete the prim",
                                            mouse_released_fn=lambda x, y, b, m: self._on_delete_prim_released(b, item),
                                            identifier="delete_prim",
                                        )
                                        ui.Image(
                                            "",
                                            height=self._ICON_SIZE,
                                            width=self._ICON_SIZE,
                                            name="Duplicate",
                                            tooltip="Duplicate the asset",
                                            mouse_released_fn=lambda x, y, b, m: self._on_duplicate_prim_mouse_released(
                                                b, item
                                            ),
                                            identifier="duplicate_prim",
                                        )
                                    ui.Spacer(width=0)
                            elif isinstance(item, _ItemPrim) and item.from_live_light_group:
                                valid_layer_identifiers = self._get_valid_transfer_layer_identifiers()
                                prim_transfer_specs = _get_transferable_prim_specs(item.prim, valid_layer_identifiers)
                                can_transfer_prim = self._layer_manager.can_transfer_from_layers(
                                    (prim_spec.layer.identifier for prim_spec in prim_transfer_specs),
                                    valid_layer_identifiers,
                                )
                                ui.Spacer(width=self._SPACING_MD)
                                with ui.VStack(
                                    width=0,
                                    content_clipping=True,
                                ):
                                    ui.Spacer(width=0)
                                    with ui.HStack(width=0, height=self._ICON_SIZE, spacing=self._SPACING_MD):
                                        self._build_transfer_button(
                                            enabled=can_transfer_prim,
                                            tooltip="Transfer this stage light definition to another layer."
                                            if can_transfer_prim
                                            else "No writable target layer is available.",
                                            menu_label="Transfer definition to...",
                                            triggered_fn=functools.partial(self._transfer_prim, item),
                                            identifier="stage_light_transfer_overrides",
                                        )
                                        ui.Image(
                                            "",
                                            height=self._ICON_SIZE,
                                            width=self._ICON_SIZE,
                                            name="TrashCan",
                                            tooltip="Delete the prim",
                                            mouse_released_fn=lambda x, y, b, m: self._on_delete_prim_released(b, item),
                                            identifier="delete_prim",
                                        )
                                    ui.Spacer(width=0)
                        ui.Spacer(height=0, width=ui.Pixel(8))

    def _on_item_hovered(self, hovered, item):
        if isinstance(item, _ItemAsset):
            return  # don't highlight top item because it can't be selected
        for rectangle in self._background_rectangle.get(id(item), []):
            rectangle.style_type_name_override = self.__get_item_background_style(item, hovered)

    def _on_reset_mouse_released(self, button, item):
        if button != 0:
            return
        _confirm_remove_prim_overrides([item.prim.GetPath()])

    def _on_delete_ref_mouse_released(self, button, item):
        if button != 0:
            return
        self._delete_reference(item)

    def _on_delete_prim_released(self, button, item):
        if button != 0:
            return
        self._delete_prim(item)

    def _on_duplicate_ref_mouse_released(self, button, item):
        if button != 0:
            return
        self._duplicate_reference(item)

    def _on_duplicate_prim_mouse_released(self, button, item):
        if button != 0:
            return
        self._duplicate_prim(item)

    def _on_frame_mouse_released(self, button, item):
        if button != 0:
            return
        self._frame_prim(item.prim)

    def _on_item_mouse_pressed(self, button, item):
        if button == 1:
            self._show_copy_menu(item)

    def _show_copy_menu(self, item):
        """
        Display a menu if the item was right-clicked to show clipboard copy options.
        """
        # Avoid menu if the item is not an applicable type
        if not isinstance(item, (_ItemInstance, _ItemAsset, _ItemPrim, _ItemReferenceFile)):
            return

        # NOTE: This menu is stored on the object to avoid garbage collection and being prematurely destroyed
        if self._context_menu is not None:
            self._context_menu.destroy()
        self._context_menu = ui.Menu("Context Menu")

        hash_match = re.match(constants.COMPILED_REGEX_HASH, str(item.prim.GetPath()))
        can_copy_light = (
            isinstance(item, _ItemPrim) and item.from_live_light_group and self._asset_core.can_copy_light(item.path)
        )
        can_paste_light = self._asset_core.can_paste_light_from_clipboard(item.path)
        with self._context_menu:
            ui.MenuItem(
                "Copy Prim Name",
                identifier="copy_prim_name",
                triggered_fn=lambda: omni.kit.clipboard.copy(item.prim.GetName()),
            )
            ui.MenuItem(
                "Copy Prim Path",
                identifier="copy_prim_path",
                triggered_fn=lambda: omni.kit.clipboard.copy(str(item.prim.GetPath())),
            )
            ui.MenuItem(
                "Copy Reference Path",
                identifier="copy_reference_path",
                enabled=isinstance(item, _ItemReferenceFile),
                triggered_fn=lambda: omni.kit.clipboard.copy(item.absolute_path),
            )
            ui.MenuItem(
                "Copy Hash",
                enabled=hash_match is not None,
                identifier="copy_hash",
                triggered_fn=lambda: omni.kit.clipboard.copy(hash_match.group(3)),
            )
            ui.Separator()
            ui.MenuItem(
                "Copy Light",
                enabled=can_copy_light,
                identifier="copy_light",
                triggered_fn=functools.partial(self._asset_core.copy_light_to_clipboard, item.path),
            )
            ui.MenuItem(
                "Paste Light",
                enabled=can_paste_light,
                identifier="paste_light_to_mesh",
                triggered_fn=functools.partial(self._asset_core.paste_light_from_clipboard, item.path),
            )

        self._context_menu.show()

    def on_item_selected(self, primary_items, secondary_items, all_items):
        self._primary_selection = primary_items
        self._secondary_selection = secondary_items
        for item in all_items:
            for rectangle in self._background_rectangle.get(id(item), []):
                rectangle.style_type_name_override = self.__get_item_background_style(item)

    def __get_item_background_style(self, item, hovered=False):
        if item in self._primary_selection:
            if isinstance(item, _ItemReferenceFile):
                # make these less bright since they can't actually be selected on stage
                return "TreeView.Item.semi_selected"
            return "TreeView.Item.selected"
        if item in self._secondary_selection:
            return "TreeView.Item.semi_selected"
        if hovered:
            return "TreeView.Item.IsHovered"
        return "TreeView.Item"

    def build_header(self, column_id: int = 0):
        """Build the header"""
        style_type_name = "TreeView.Header"
        with ui.HStack():
            ui.Label(HEADER_DICT[column_id], style_type_name_override=style_type_name)

    def destroy(self):
        asyncio.ensure_future(self._deferred_destroy())

    @omni.usd.handle_exception
    async def _deferred_destroy(self):
        await _deferred_destroy_tasks([self._clear_valid_transfer_layer_identifiers_task])
        if self._layer_manager is not None:
            self._layer_manager.destroy()
        _reset_default_attrs(self)
