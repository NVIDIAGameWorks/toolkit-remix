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

__all__ = ["AssetReplacementsPane", "CollapsiblePanels"]

import asyncio
import functools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import omni.client
import omni.kit.app
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common.constants import GAME_READY_ASSETS_FOLDER as _GAME_READY_ASSETS_FOLDER
from lightspeed.common.constants import OMNI_GRAPH_NODE_TYPE
from lightspeed.common.constants import PROPERTIES_NAMES_COLUMN_WIDTH as _PROPERTIES_NAMES_COLUMN_WIDTH
from lightspeed.common.constants import REMIX_CAPTURE_FOLDER as _REMIX_CAPTURE_FOLDER
from lightspeed.layer_manager.core import LayerManagerCore as _LayerManagerCore
from lightspeed.layer_manager.core import LayerType as _LayerType
from lightspeed.trex.logic.core.graphs import LogicGraphCore
from lightspeed.trex.material.core.shared import Setup as _MaterialCore
from lightspeed.trex.properties_pane.logic.widget import LogicPropertyWidget as _LogicPropertyWidget
from lightspeed.trex.properties_pane.material.widget import SetupUI as _MaterialPropertiesWidget
from lightspeed.trex.properties_pane.mesh.widget import SetupUI as _MeshPropertiesWidget
from lightspeed.trex.properties_pane.particle.widget import (
    ParticleSystemPropertyWidget as _ParticleSystemPropertyWidget,
)
from lightspeed.trex.utils.common.particle_utils import resolve_particle_selection
from lightspeed.trex.property_transfer.widget import PropertyTransferWindow as _PropertyTransferWindow
from lightspeed.trex.replacement.core.shared import Setup as _AssetReplacementCore
from lightspeed.trex.replacement.core.shared.layers import AssetReplacementLayersCore as _AssetReplacementLayersCore
from lightspeed.trex.selection_tree.widget import SetupUI as _SelectionTreeWidget
from lightspeed.trex.utils.common.prim_utils import get_transferable_prim_specs as _get_transferable_prim_specs
from lightspeed.trex.utils.common.prim_utils import get_transferable_property_specs
from lightspeed.trex.utils.common.prim_utils import (
    get_transferable_reference_specs as _get_transferable_reference_specs,
)
from lightspeed.trex.utils.widget import TrexMessageDialog as _TrexMessageDialog
from lightspeed.trex.utils.widget import WorkspaceWidget as _WorkspaceWidget
from lightspeed.trex.viewports.shared.widget import get_active_viewport as _get_active_viewport
from omni import ui
from omni.flux.bookmark_tree.model.usd import UsdBookmarkCollectionModel as _UsdBookmarkCollectionModel
from omni.flux.bookmark_tree.widget import BookmarkTreeWidget as _BookmarkTreeWidget
from omni.flux.layer_tree.usd.widget import LayerModel as _LayerModel
from omni.flux.layer_tree.usd.widget import LayerTreeWidget as _LayerTreeWidget
from omni.flux.utils.common import Event as _Event
from omni.flux.utils.common import EventSubscription as _EventSubscription
from omni.flux.utils.common.prims import unique_prim_sequence as _unique_prim_sequence
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from omni.flux.utils.widget.collapsable_frame import (
    PropertyCollapsableFrameAction as _PropertyCollapsableFrameAction,
    PropertyCollapsableFrameWithInfoPopup as _PropertyCollapsableFrameWithInfoPopup,
)
from omni.kit.usd.layers import LayerUtils
from pxr import Sdf, Tf, Usd

if TYPE_CHECKING:
    from omni.flux.property_widget_builder.model.usd import (
        PropertyGroupExpansionWidget as _PropertyGroupExpansionWidget,
    )


_MORE_ACTION_TOOLTIP = "Show more actions..."


class _PropertyGroupMenuTarget(Enum):
    OBJECT = 0
    MATERIAL = 1
    PARTICLE = 2
    LOGIC = 3


@dataclass(frozen=True)
class _PropertyGroupMenuConfig:
    title: str
    target: _PropertyGroupMenuTarget
    action_identifier: str
    expand_identifier: str
    collapse_identifier: str
    include_particle_transfer_menu: bool = False


class CollapsiblePanels(Enum):
    BOOKMARKS = 0
    HISTORY = 1
    LAYERS = 2
    MATERIAL_PROPERTIES = 3
    MESH_PROPERTIES = 4
    SELECTION = 5
    PARTICLE_PROPERTIES = 6
    LOGIC_PROPERTIES = 7


_OBJECT_PROPERTIES_MENU_CONFIG = _PropertyGroupMenuConfig(
    title="Object Properties Menu",
    target=_PropertyGroupMenuTarget.OBJECT,
    action_identifier="object_properties_group_menu",
    expand_identifier="object_properties_expand_all",
    collapse_identifier="object_properties_collapse_all",
)
_MATERIAL_PROPERTIES_MENU_CONFIG = _PropertyGroupMenuConfig(
    title="Material Properties Menu",
    target=_PropertyGroupMenuTarget.MATERIAL,
    action_identifier="material_properties_group_menu",
    expand_identifier="material_properties_expand_all",
    collapse_identifier="material_properties_collapse_all",
)
_PARTICLE_PROPERTIES_MENU_CONFIG = _PropertyGroupMenuConfig(
    title="Particle Properties Menu",
    target=_PropertyGroupMenuTarget.PARTICLE,
    action_identifier="particle_properties_transfer_overrides",
    expand_identifier="particle_properties_expand_all",
    collapse_identifier="particle_properties_collapse_all",
    include_particle_transfer_menu=True,
)
_LOGIC_PROPERTIES_MENU_CONFIG = _PropertyGroupMenuConfig(
    title="Logic Properties Menu",
    target=_PropertyGroupMenuTarget.LOGIC,
    action_identifier="logic_properties_group_menu",
    expand_identifier="logic_properties_expand_all",
    collapse_identifier="logic_properties_collapse_all",
)


class AssetReplacementsPane(_WorkspaceWidget):
    def __init__(self, context_name: str):
        """Nvidia StageCraft Properties Pane"""
        super().__init__()

        self._default_attr = {
            "_replacement_core": None,
            "_layers_core": None,
            "_layer_manager": None,
            "root_widget": None,
            "_root_scrolling_frame": None,
            "_layer_tree_widget": None,
            "_bookmark_tree_widget": None,
            "_selection_history_widget": None,
            "_selection_tree_widget": None,
            "_mesh_properties_widget": None,
            "_material_converted_sub": None,
            "_material_properties_widget": None,
            "_particle_properties_widget": None,
            "_logic_properties_widget": None,
            "_layer_collapsable_frame": None,
            "_bookmarks_collapsable_frame": None,
            "_selection_history_collapsable_frame": None,
            "_selection_collapsable_frame": None,
            "_mesh_properties_collapsable_frame": None,
            "_material_properties_collapsable_frame": None,
            "_particle_properties_collapsable_frame": None,
            "_logic_graph_properties_collapsable_frame": None,
            "_sub_tree_selection_changed": None,
            "_sub_transfer_reference": None,
            "_sub_transfer_prim": None,
            "_sub_frame_prim": None,
            "_sub_go_to_ingest_tab1": None,
            "_sub_go_to_ingest_tab2": None,
            "_sub_go_to_ingest_tab3": None,
            "_sub_stage_event": None,
            "_usd_context": None,
            "_layer_validation_error_msg": None,
            "_collapsible_frame_states": None,
            "_property_transfer_window": None,
            "_context_menu": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)

        self._context_name = context_name
        self._layer_reveal_task = None
        self._usd_context = omni.usd.get_context(context_name)
        self._replacement_core = _AssetReplacementCore(context_name)
        self._layers_core = _AssetReplacementLayersCore(context_name)
        self._layer_manager = _LayerManagerCore(context_name)
        self._material_core = _MaterialCore(context_name)

        self._material_converted_sub = None

        self._layer_validation_error_msg = ""

        self._collapsible_frame_states = {}
        self._property_group_menu_task: asyncio.Task | None = None

        self.__create_ui()
        self._sub_stage_event = get_eventdispatcher().observe_event(
            event_name=self._usd_context.stage_event_name(omni.usd.StageEventType.CLOSED),
            on_event=self._on_stage_closed,
            observer_name="lightspeed.trex.properties_pane.widget:AssetReplacementsPane._on_stage_closed",
        )

        self.__on_go_to_ingest_tab = _Event()

    def _go_to_ingest_tab(self):
        """Call the event object that has the list of functions"""
        if not self._window_visible:
            return
        self.__on_go_to_ingest_tab()

    def _build_layer_transfer_menu(
        self,
        model,
        item,
        property_stacks_by_row: dict[Any, tuple[list[Sdf.PropertySpec], ...]],
        sub_layers: set[str],
        enabled: bool,
    ) -> None:
        """Add the transfer action for the clicked row or selected property rows.

        Args:
            model: Property model owning the rows.
            item: Row whose modification menu was opened.
            property_stacks_by_row: Separate composed property stacks owned by each eligible row.
            sub_layers: Layer identifiers allowed as transfer sources.
            enabled: Whether the clicked row supports layer transfers.
        """
        if not enabled or not property_stacks_by_row:
            return

        transfer_stack = self._get_transferable_properties(
            (stack for row_stacks in property_stacks_by_row.values() for stack in row_stacks), sub_layers
        )
        if not transfer_stack:
            return

        multiple_properties = False
        if len(property_stacks_by_row) > 1:
            clicked_spec_keys = {
                (spec.layer.identifier, spec.path) for stack in property_stacks_by_row.get(item, ()) for spec in stack
            }
            multiple_properties = any(
                (spec.layer.identifier, spec.path) not in clicked_spec_keys for spec in transfer_stack
            )
        ui.Separator()
        ui.MenuItem(
            "Transfer Selected Property Modifications to Layer..."
            if multiple_properties
            else "Transfer This Property Modification to Layer...",
            identifier="property_modifications_transfer",
            triggered_fn=functools.partial(
                self._show_transfer_window,
                transfer_stack,
                display_name="Selected Properties"
                if multiple_properties
                else item.name_models[0].get_value_as_string()
                if item.name_models
                else "",
            ),
        )

    def _get_transferable_properties(
        self, property_stacks: Iterable[Sequence[Sdf.PropertySpec]], sub_layers: set[str]
    ) -> tuple[Sdf.PropertySpec, ...]:
        """Return property specs that can be moved to another layer.

        Args:
            property_stacks: Authored spec stacks for the composed properties.
            sub_layers: Layer identifiers allowed as transfer sources.

        Returns:
            Transferable property specs, or an empty tuple when transfer validation fails.
        """
        stacks = iter(property_stacks)
        first_stack = next(stacks, None)
        if first_stack is None:
            return ()
        valid_layer_identifiers = {layer.identifier for layer in self._layer_manager.get_valid_transfer_target_layers()}
        transfer_stack = get_transferable_property_specs(
            first_stack, valid_layer_identifiers, sub_layers, additional_stacks=stacks
        )
        if not transfer_stack or not self._layer_manager.can_transfer_from_layers(
            (spec.layer.identifier for spec in transfer_stack), valid_layer_identifiers
        ):
            return ()
        return transfer_stack

    def _build_property_group_transfer_menu_item(self, target: _PropertyGroupMenuTarget, property_items: list) -> None:
        """Add a bulk property transfer action to an object or material section menu.

        Args:
            target: Properties section whose authored modifications should be transferred.
            property_items: Rows for the section's current or pinned targets.
        """
        if target is _PropertyGroupMenuTarget.OBJECT:
            display_name = "Object Properties"
            identifier = "object_properties_transfer_all"
        elif target is _PropertyGroupMenuTarget.MATERIAL:
            display_name = "Material Properties"
            identifier = "material_properties_transfer_all"
        else:
            return
        stage = self._usd_context.get_stage()
        if stage is None:
            return
        sub_layers = set(
            LayerUtils.get_all_sublayers(stage, include_session_layers=True, include_anonymous_layers=False)
        )
        transfer_stack = self._get_transferable_properties(
            (
                stack
                for item in property_items
                if item.get_row_state().is_overriden
                for stack in item.get_property_stacks()
            ),
            sub_layers,
        )
        if not transfer_stack and target is not _PropertyGroupMenuTarget.MATERIAL:
            return
        ui.Separator()
        ui.MenuItem(
            "Transfer All Property Modifications to Layer...",
            identifier=identifier,
            enabled=bool(transfer_stack),
            triggered_fn=functools.partial(self._show_transfer_window, transfer_stack, display_name=display_name),
        )

    def _show_transfer_window(
        self,
        transfer_stack: Sequence[Sdf.Spec],
        transfer_kind: str = "property",
        reference_to_transfer: Sdf.Reference | None = None,
        display_name: str = "",
    ) -> None:
        if not transfer_stack:
            return
        if self._property_transfer_window is not None:
            self._property_transfer_window.destroy()
        self._property_transfer_window = _PropertyTransferWindow(
            self._context_name,
            transfer_stack,
            transfer_kind=transfer_kind,
            reference_to_transfer=reference_to_transfer,
            display_name=display_name,
        )

    def _show_layer_transfer_window(self, item) -> None:
        layer = item.data["layer"] if item and item.data else None
        if not layer:
            return
        self._show_transfer_window(
            tuple(layer.rootPrims.values()),
            transfer_kind="layer",
            display_name=item.title,
        )

    def _show_prim_transfer_window(self, item) -> None:
        prim = item if isinstance(item, Usd.Prim) else item.prim
        valid_layer_identifiers = {layer.identifier for layer in self._layer_manager.get_valid_transfer_target_layers()}
        transfer_stack = _get_transferable_prim_specs(prim, valid_layer_identifiers)
        self._show_transfer_window(transfer_stack, transfer_kind="prim", display_name=prim.GetName())

    def _build_particle_system_transfer_menu_item(self) -> None:
        transfer_stack = self._get_transferable_particle_system_specs()
        if not transfer_stack:
            return
        ui.Separator()
        ui.MenuItem(
            "Transfer definition to...",
            triggered_fn=functools.partial(
                self._show_transfer_window,
                transfer_stack,
                transfer_kind="prim",
                display_name="Particle System",
            ),
        )

    def _build_property_group_menu_action(
        self, config: _PropertyGroupMenuConfig
    ) -> list[_PropertyCollapsableFrameAction]:
        return [
            _PropertyCollapsableFrameAction(
                name="More",
                disabled_name="MoreDisabled",
                clicked_fn=functools.partial(self._show_property_group_menu, config),
                tooltip=_MORE_ACTION_TOOLTIP,
                identifier=config.action_identifier,
            )
        ]

    def _get_property_group_menu_widget(self, target: _PropertyGroupMenuTarget) -> _PropertyGroupExpansionWidget | None:
        if target is _PropertyGroupMenuTarget.OBJECT:
            return self._mesh_properties_widget
        if target is _PropertyGroupMenuTarget.MATERIAL:
            return self._material_properties_widget
        if target is _PropertyGroupMenuTarget.PARTICLE:
            return self._particle_properties_widget
        if target is _PropertyGroupMenuTarget.LOGIC:
            return self._logic_properties_widget
        return None

    def _show_property_group_menu(self, config: _PropertyGroupMenuConfig) -> None:
        """Resolve current property targets before opening the section menu."""
        if self._property_group_menu_task is not None:
            self._property_group_menu_task.cancel()
            self._property_group_menu_task = None
        if config.target is _PropertyGroupMenuTarget.MATERIAL:
            self._property_group_menu_task = asyncio.ensure_future(self.__show_material_property_group_menu(config))
            return

        property_items = []
        if config.target is _PropertyGroupMenuTarget.OBJECT:
            collapsed = self._mesh_properties_collapsable_frame.root.collapsed
            try:
                self._refresh_mesh_properties_widget()
                property_items = self._mesh_properties_widget.get_property_items()
            finally:
                if collapsed:
                    self._mesh_properties_widget.show(False)
        self._build_property_group_menu(config, property_items)

    @omni.usd.handle_exception
    async def __show_material_property_group_menu(self, config: _PropertyGroupMenuConfig) -> None:
        frame = self._material_properties_collapsable_frame
        widget = self._material_properties_widget
        stage = self._usd_context.get_stage()
        selected_prims = None if frame.pinned else self._get_prims_from_selection()
        try:
            property_items = await widget.get_property_items(selected_prims, refresh=frame.root.collapsed)
            if (
                self._window_visible
                and self._usd_context.get_stage() == stage
                and (frame.pinned if selected_prims is None else selected_prims == self._get_prims_from_selection())
            ):
                self._build_property_group_menu(config, property_items)
        finally:
            if self._material_properties_widget is widget and (not self._window_visible or frame.root.collapsed):
                widget.show(False)

    def _build_property_group_menu(self, config: _PropertyGroupMenuConfig, property_items: list) -> None:
        """Build a section menu using the resolved property rows."""
        property_widget = self._get_property_group_menu_widget(config.target)
        if property_widget is None:
            return
        if self._context_menu is not None:
            self._context_menu.destroy()
        self._context_menu = ui.Menu(config.title)
        with self._context_menu:
            ui.MenuItem(
                "Expand All",
                identifier=config.expand_identifier,
                triggered_fn=property_widget.expand_all_groups,
            )
            ui.MenuItem(
                "Collapse All",
                identifier=config.collapse_identifier,
                triggered_fn=property_widget.collapse_all_groups,
            )
            self._build_property_group_transfer_menu_item(config.target, property_items)
            if config.include_particle_transfer_menu:
                self._build_particle_system_transfer_menu_item()
        self._context_menu.show()

    def _get_particle_system_transfer_data(self) -> tuple[tuple[Sdf.PrimSpec, ...], set[str]]:
        prim_specs = {}
        particle_system_prims, _ = self._get_particle_selection_prims()
        if not particle_system_prims:
            return (), set()
        valid_layer_identifiers = {layer.identifier for layer in self._layer_manager.get_valid_transfer_target_layers()}
        if not valid_layer_identifiers:
            return (), valid_layer_identifiers
        for prim in particle_system_prims:
            for prim_spec in _get_transferable_prim_specs(prim, valid_layer_identifiers):
                prim_specs.setdefault((prim_spec.layer.identifier, prim_spec.path), prim_spec)
        return tuple(prim_specs.values()), valid_layer_identifiers

    def _get_transferable_particle_system_specs(self) -> tuple[Sdf.PrimSpec, ...]:
        transfer_stack, valid_layer_identifiers = self._get_particle_system_transfer_data()
        if not transfer_stack:
            return ()
        if not self._layer_manager.can_transfer_from_layers(
            (spec.layer.identifier for spec in transfer_stack), valid_layer_identifiers
        ):
            return ()
        return transfer_stack

    def _show_reference_transfer_window(self, item) -> None:
        valid_layer_identifiers = {layer.identifier for layer in self._layer_manager.get_valid_transfer_target_layers()}
        transfer_stack = _get_transferable_reference_specs(item.prim, item.ref, valid_layer_identifiers)
        self._show_transfer_window(
            transfer_stack,
            transfer_kind="reference",
            reference_to_transfer=item.ref,
            display_name=item.path,
        )

    def subscribe_go_to_ingest_tab(self, func):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__on_go_to_ingest_tab, func)

    def __create_ui(self):
        self.root_widget = ui.Frame(horizontal_clipping=True)
        with self.root_widget:
            self._root_scrolling_frame = ui.ScrollingFrame(
                name="WorkspaceBackground",
                horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF,
                horizontal_clipping=True,
                scroll_x=0,
                scroll_x_max=0,
            )
            with self._root_scrolling_frame:
                with ui.VStack(width=ui.Fraction(1), content_clipping=True):
                    ui.Spacer(height=ui.Pixel(5))
                    with ui.HStack(width=ui.Fraction(1), content_clipping=True):
                        ui.Spacer(width=ui.Pixel(5))
                        with ui.VStack(width=ui.Fraction(1), content_clipping=True):
                            self._layer_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "LAYERS",
                                info_text="Visual representation of the USD layers in the mod.\n\n"
                                "NOTE: USD parent layers aggregate children layers so they have stronger opinions.\n\n"
                                "- Layers can be drag/dropped to change the hierarchy\n"
                                "- The active edit target can be changed by clicking the layer icon aligned "
                                "with the layer\n"
                                "- Layers can be deleted by clicking the Delete button aligned with the "
                                "layer\n"
                                "- Layers can be locked by clicking the Lock button aligned with the layer\n"
                                "- Layers can be muted by clicking the Mute button aligned with the layer\n"
                                "- Layers can be saved by clicking the Save button if they are not locked "
                                "and muted\n"
                                "- New layers can be created by clicking the Create button at the bottom of "
                                "the widget\n"
                                "- Existing layers can be imported by clicking the Import button at the "
                                "bottom of the widget",
                                collapsed=False,
                            )
                            self._collapsible_frame_states[CollapsiblePanels.LAYERS] = True
                            with self._layer_collapsable_frame:
                                model = _LayerModel(
                                    self._context_name,
                                    layer_creation_validation_fn=functools.partial(self.__validate_file_path, False),
                                    layer_creation_validation_failed_callback=functools.partial(
                                        self.__validation_error_callback, False
                                    ),
                                    layer_import_validation_fn=functools.partial(self.__validate_file_path, True),
                                    layer_import_validation_failed_callback=functools.partial(
                                        self.__validation_error_callback, True
                                    ),
                                    exclude_remove_fn=self._layers_core.get_layers_exclude_remove,
                                    exclude_lock_fn=self._layers_core.get_layers_exclude_lock,
                                    exclude_mute_fn=self._layers_core.get_layers_exclude_mute,
                                    exclude_edit_target_fn=self._layers_core.get_layers_exclude_edit_target,
                                    exclude_add_child_fn=self._layers_core.get_layers_exclude_add_child,
                                    exclude_move_fn=self._layers_core.get_layers_exclude_move,
                                    exclude_rename_fn=self._layers_core.get_layers_exclude_rename,
                                )
                                self._layer_tree_widget = _LayerTreeWidget(
                                    model=model,
                                    project_layer_transfer_fn=self._show_layer_transfer_window,
                                )
                            self._layer_collapsable_frame.root.set_collapsed_changed_fn(
                                self.__on_layers_section_collapsed_changed
                            )

                            ui.Spacer(height=ui.Pixel(16))

                            self._bookmarks_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "BOOKMARKS",
                                info_text="A tree of all the bookmark collections and bookmarked items.\n\n"
                                "- Creating a bookmark will automatically parent the new item to the "
                                "currently selected collection.\n"
                                "- Both Collections and Items are sorted alphabetically.\n"
                                "- Both Items and Collections can be drag/dropped to change the hierarchy.\n"
                                "- Collections can be renamed by double-clicking on them.\n"
                                "- Items can be added or removed from collections by using the add/remove "
                                "buttons aligned with the desired collection.\n"
                                "- Selecting an item in the viewport will change the bookmark selection if "
                                "the item was bookmarked.\n"
                                "- Selecting an item in the bookmarks will select the associated item in the "
                                "viewport.\n",
                                collapsed=True,
                            )
                            self._collapsible_frame_states[CollapsiblePanels.BOOKMARKS] = False
                            with self._bookmarks_collapsable_frame:
                                model = _UsdBookmarkCollectionModel(self._context_name)
                                self._bookmark_tree_widget = _BookmarkTreeWidget(model=model)
                            self._bookmarks_collapsable_frame.root.set_collapsed_changed_fn(
                                functools.partial(
                                    self.__on_collapsable_frame_changed,
                                    CollapsiblePanels.BOOKMARKS,
                                    self._bookmark_tree_widget,
                                )
                            )

                            # TODO REMIX-4102: Re-enable after reworking the selection history
                            # ui.Spacer(height=ui.Pixel(16))
                            #
                            # self._selection_history_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                            #     "SELECTION HISTORY",
                            #     info_text=f"- The history has a maximum length of "
                            #     f"{_UsdSelectionHistoryModel.MAX_LIST_LENGTH}.\n"
                            #     "- Clicking on an item will select it in the viewport.\n",
                            #     collapsed=True,
                            # )
                            # self._collapsible_frame_states[CollapsiblePanels.HISTORY] = False
                            # with self._selection_history_collapsable_frame:
                            #     model = _UsdSelectionHistoryModel(self._context_name)
                            #     self._selection_history_widget = _SelectionHistoryWidget(model=model)
                            # self._selection_history_collapsable_frame.root.set_collapsed_changed_fn(
                            #     functools.partial(
                            #         self.__on_collapsable_frame_changed,
                            #         CollapsiblePanels.HISTORY,
                            #         self._selection_history_widget,
                            #     )
                            # )

                            ui.Spacer(height=ui.Pixel(16))

                            self._selection_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "SELECTION",
                                info_text="Tree that will shows your current viewport selection.\n\n"
                                "- The top item is the 'prototype'. A prototype is what represent the asset\n"
                                "- The prototype contains USD reference(s) (linked USD file(s)).\n"
                                "- Multiple USD reference(s) can be added or removed.\n"
                                "- USD prim hierarchy of each reference can be seen.\n"
                                "- Clicking on a prim in the hierarchy will select the prin in the viewport.\n"
                                "- 'Instances' item shows where the asset is instanced in your stage.\n"
                                "- Clicking on an instance (with a prim item selected in the hierarchy) will select "
                                "it in the viewport.\n",
                                collapsed=False,
                            )
                            self._collapsible_frame_states[CollapsiblePanels.SELECTION] = True
                            with self._selection_collapsable_frame:
                                self._selection_tree_widget = _SelectionTreeWidget(self._context_name)

                            ui.Spacer(height=ui.Pixel(16))

                            self._mesh_properties_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "OBJECT PROPERTIES",
                                info_text="Mesh properties of the selected mesh(es).\n\n"
                                "- Will show different property depending of the selection from the "
                                "selection panel above. If the selection panel is hiding, it will show nothing.\n"
                                "- A blue circle tells that the property has a different value than the default one.\n"
                                "- A darker background tells that the property has modification(s) from layer(s).\n"
                                "- Modification(s) can be removed. The list shows the stronger layer (top) to "
                                "the weaker layer (bottom).\n",
                                collapsed=False,
                                pinnable=True,
                                pinned_text_fn=self._get_default_selection_pin_name,
                                unpinned_fn=self._refresh_mesh_properties_widget,
                                actions=self._build_property_group_menu_action(_OBJECT_PROPERTIES_MENU_CONFIG),
                            )
                            self._collapsible_frame_states[CollapsiblePanels.MESH_PROPERTIES] = True
                            with self._mesh_properties_collapsable_frame:
                                self._mesh_properties_widget = _MeshPropertiesWidget(
                                    self._context_name,
                                    layer_transfer_menu_fn=self._build_layer_transfer_menu,
                                )
                            self._mesh_properties_collapsable_frame.root.set_collapsed_changed_fn(
                                functools.partial(
                                    self.__on_collapsable_frame_changed,
                                    CollapsiblePanels.MESH_PROPERTIES,
                                    self._mesh_properties_widget,
                                    refresh_fn=self._refresh_mesh_properties_widget,
                                )
                            )

                            ui.Spacer(height=ui.Pixel(16))

                            self._material_properties_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "MATERIAL PROPERTIES",
                                info_text="Material properties of the selected mesh(es).\n\n"
                                "- Will show material properties depending of the selection from the "
                                "selection panel above. If the selection panel is hiding, it will show nothing.\n"
                                "- A blue circle tells that the property has a different value than the default one.\n"
                                "- A darker background tells that the property has modification(s) from layer(s).\n"
                                "- Modification(s) can be removed. The list shows the stronger layer (top) to "
                                "the weaker layer (bottom).\n",
                                collapsed=False,
                                pinnable=True,
                                pinned_text_fn=self._get_material_selection_pin_name,
                                unpinned_fn=self._refresh_material_properties_widget,
                                actions=self._build_property_group_menu_action(_MATERIAL_PROPERTIES_MENU_CONFIG),
                            )
                            self._collapsible_frame_states[CollapsiblePanels.MATERIAL_PROPERTIES] = True
                            with self._material_properties_collapsable_frame:
                                self._material_properties_widget = _MaterialPropertiesWidget(
                                    self._context_name,
                                    layer_transfer_menu_fn=self._build_layer_transfer_menu,
                                )
                                self._material_converted_sub = (
                                    self._material_properties_widget.subscribe_on_material_changed(
                                        self._refresh_material_properties_widget
                                    )
                                )
                            self._material_properties_collapsable_frame.root.set_collapsed_changed_fn(
                                functools.partial(
                                    self.__on_collapsable_frame_changed,
                                    CollapsiblePanels.MATERIAL_PROPERTIES,
                                    self._material_properties_widget,
                                    refresh_fn=self._refresh_material_properties_widget,
                                )
                            )

                            ui.Spacer(height=ui.Pixel(16))

                            self._particle_properties_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "PARTICLE PROPERTIES",
                                info_text="Properties of selected particle prims.\n\n"
                                "- Shows particle system attributes like gravity, speed, and turbulence\n"
                                "- Properties are organized into logical groups\n"
                                "- Changes are applied in real-time",
                                collapsed=False,
                                pinnable=True,
                                pinned_text_fn=self._get_particle_selection_pin_name,
                                unpinned_fn=self._refresh_particle_properties_widget,
                                actions=self._build_property_group_menu_action(_PARTICLE_PROPERTIES_MENU_CONFIG),
                            )
                            self._collapsible_frame_states[CollapsiblePanels.PARTICLE_PROPERTIES] = True
                            with self._particle_properties_collapsable_frame:
                                self._particle_properties_widget = _ParticleSystemPropertyWidget(
                                    self._context_name,
                                    tree_column_widths=[
                                        _PROPERTIES_NAMES_COLUMN_WIDTH,
                                        ui.Fraction(1),
                                    ],
                                    right_aligned_labels=False,
                                    columns_resizable=True,
                                    layer_transfer_menu_fn=self._build_layer_transfer_menu,
                                )

                            self._particle_properties_collapsable_frame.root.set_collapsed_changed_fn(
                                functools.partial(
                                    self.__on_collapsable_frame_changed,
                                    CollapsiblePanels.PARTICLE_PROPERTIES,
                                    self._particle_properties_widget,
                                    refresh_fn=self._refresh_particle_properties_widget,
                                )
                            )

                            ui.Spacer(height=ui.Pixel(16))

                            self._logic_properties_collapsable_frame = _PropertyCollapsableFrameWithInfoPopup(
                                "LOGIC PROPERTIES",
                                info_text="Property editor for Remix Logic Graphs and Nodes.\n\n"
                                "- Lists logic graphs on selected asset(s).\n"
                                "- Shows logic node attributes if a node is selected.\n"
                                "- Shows a create button if a graph can be created on selected asset\n",
                                collapsed=False,
                                pinnable=True,
                                pinned_text_fn=self._get_logic_selection_pin_name,
                                unpinned_fn=self._refresh_logic_properties_widget,
                                actions=self._build_property_group_menu_action(_LOGIC_PROPERTIES_MENU_CONFIG),
                            )
                            self._collapsible_frame_states[CollapsiblePanels.LOGIC_PROPERTIES] = True
                            with self._logic_properties_collapsable_frame:
                                self._logic_properties_widget = _LogicPropertyWidget(
                                    self._context_name,
                                    tree_column_widths=[
                                        _PROPERTIES_NAMES_COLUMN_WIDTH,
                                        ui.Fraction(1),
                                    ],
                                    right_aligned_labels=False,
                                    columns_resizable=True,
                                    layer_transfer_menu_fn=self._build_layer_transfer_menu,
                                    logic_graph_transfer_fn=self._show_prim_transfer_window,
                                )

                            self._logic_properties_collapsable_frame.root.set_collapsed_changed_fn(
                                functools.partial(
                                    self.__on_collapsable_frame_changed,
                                    CollapsiblePanels.LOGIC_PROPERTIES,
                                    self._logic_properties_widget,
                                    refresh_fn=self._refresh_logic_properties_widget,
                                )
                            )

                            ui.Spacer(height=ui.Pixel(5))
                    ui.Spacer(height=ui.Pixel(5))

        self._sub_tree_selection_changed = self._selection_tree_widget.subscribe_tree_selection_changed(
            self._on_tree_selection_changed
        )
        self._sub_transfer_reference = self._selection_tree_widget.subscribe_transfer_reference(
            self._show_reference_transfer_window
        )
        self._sub_transfer_prim = self._selection_tree_widget.subscribe_transfer_prim(self._show_prim_transfer_window)
        self._sub_frame_prim = self._selection_tree_widget.subscribe_frame_prim(self._on_frame_prim)

        self._sub_go_to_ingest_tab1 = self._mesh_properties_widget.subscribe_go_to_ingest_tab(self._go_to_ingest_tab)
        self._sub_go_to_ingest_tab2 = self._selection_tree_widget.subscribe_go_to_ingest_tab(self._go_to_ingest_tab)
        self._sub_go_to_ingest_tab3 = self._material_properties_widget.subscribe_go_to_ingest_tab(
            self._go_to_ingest_tab
        )

        self._refresh_mesh_properties_widget()
        self._refresh_material_properties_widget()
        self._refresh_particle_properties_widget()

    def __on_layers_section_collapsed_changed(self, collapsed: bool):
        self._collapsible_frame_states[CollapsiblePanels.LAYERS] = not collapsed
        self.update_layer_manager_visibility()

    def __on_collapsable_frame_changed(
        self,
        collapsible_panel_type,
        widget,
        collapsed,
        refresh_fn: Callable[[], Any] = None,
    ):
        value = not collapsed
        self._collapsible_frame_states[collapsible_panel_type] = value
        widget.show(value)
        if refresh_fn is not None and value:
            refresh_fn()

    @property
    def selection_tree_widget(self):
        return self._selection_tree_widget

    def _get_prims_from_selection(self, prototypes_only: bool = False) -> list[Usd.Prim]:
        """Get selected prims with a consistent dedupe and prototype policy.

        Args:
            prototypes_only: Whether to normalize selected prims to prototypes.

        Returns:
            Valid selected prims in last-occurrence order.
        """
        stage = self._usd_context.get_stage()
        if not stage:
            return []
        prims = [
            stage.GetPrimAtPath(prim_path) for prim_path in self._usd_context.get_selection().get_selected_prim_paths()
        ]
        return _unique_prim_sequence(
            prims,
            prototypes_only=prototypes_only,
        )

    def _format_prim_names_for_pin(self, prims: list) -> str:
        """
        Format prim names for Pin label.

        Returns a formatted string of the `parent/prim` with handling of no selection, multi-selection, and long paths.
        """
        if not prims:
            return "None Selected"
        if len(prims) == 1:
            path = prims[0].GetPath()
            formatted_name = f"{path.GetParentPath().name}/{path.name}"  # parent/child
            return formatted_name if len(formatted_name) < 50 else "..." + formatted_name[-50:]  # 50 char limit
        return "Multiple Selected"

    def _get_default_selection_pin_name(self) -> str:
        """
        Get a formatted name of the current USD selection for the pin label.
        """
        prims = self._get_prims_from_selection()
        return self._format_prim_names_for_pin(prims)

    def _get_material_selection_pin_name(self) -> str:
        """
        Get a formatted name of the current USD material selection for the pin label.
        """
        prims = self._get_prims_from_selection(prototypes_only=True)
        # Use materials relevant to USD selection for material pinning
        stage = self._usd_context.get_stage()
        material_paths = self._material_properties_widget.get_materials_from_prims(prims)
        material_prims = [stage.GetPrimAtPath(path) for path in material_paths]
        if not material_prims:
            return "No Material Assigned"
        return self._format_prim_names_for_pin(material_prims)

    def _get_particle_selection_pin_name(self) -> str:
        """
        Get a formatted name of the current USD particle selection for the pin label.
        """
        particle_prims, _ = self._get_particle_selection_prims()
        particle_count = len(particle_prims)
        if particle_count == 0:
            return "No Particle Systems"
        return (
            f"{particle_count} Particle System{'s' if particle_count > 1 else ''} "
            f"{self._format_prim_names_for_pin(particle_prims)}"
        )

    def _get_particle_selection_prims(
        self, *, selected_prims: list[Usd.Prim] | None = None
    ) -> tuple[list[Usd.Prim], list[Usd.Prim]]:
        """Resolve selected meshes and materials to their effective particle emitters.

        Args:
            selected_prims: Selection already fetched by the pane, or ``None`` to read it.

        Returns:
            Existing emitter prims and unconfigured creation targets.
        """
        if not self._usd_context.get_stage():
            return [], []
        if selected_prims is None:
            selected_prims = self._get_prims_from_selection()
        return resolve_particle_selection(selected_prims)

    def _get_logic_selection_pin_name(self) -> str:
        """
        Get a formatted name of the current USD logic graph selection for the pin label.
        """
        prims = self._get_prims_from_selection(prototypes_only=True)
        logic_graph_prims = [prim for prim in prims if prim.GetTypeName() == OMNI_GRAPH_NODE_TYPE]
        logic_graph_count = len(logic_graph_prims)
        if logic_graph_count == 0:
            return "No Logic Graphs"
        return (
            f"{logic_graph_count} Logic Node{'s' if logic_graph_count > 1 else ''} "
            f"{self._format_prim_names_for_pin(logic_graph_prims)}"
        )

    def __validate_existing_layer(self, path):
        try:
            sublayer = Sdf.Layer.FindOrOpen(str(path))
        except Tf.ErrorException:
            sublayer = None
        if not sublayer:
            self._layer_validation_error_msg = f"Unable to open layer {path.name}"
            return False
        # Check if the layer type is a reserved layer type
        layer_manager = _LayerManagerCore(self._context_name)
        layer_type = layer_manager.get_custom_data_layer_type(sublayer)
        if layer_type in {
            _LayerType.replacement.value,
            _LayerType.capture.value,
            _LayerType.capture_baker.value,
            _LayerType.workfile.value,
        }:
            self._layer_validation_error_msg = (
                f"Layer {path.name}'s layer type ({layer_type}) is reserved by Remix, and cannot be loaded."
            )
            return False

        # Check if the layer is already used
        all_layers = layer_manager.get_layers_of_type(layer_type=None)
        if sublayer in all_layers:
            self._layer_validation_error_msg = f"Layer {path.name} is already loaded."
            return False

        return True

    def __validate_file_path(self, existing_file, dirname, filename):
        result = self._replacement_core.is_path_valid(
            omni.client.normalize_url(omni.client.combine_urls(dirname, filename)),
            existing_file=existing_file,
        )
        if result and existing_file and not self.__validate_existing_layer(Path(dirname, filename)):
            return False
        return result

    def __validation_error_callback(self, existing_file, *_):
        fill_word = "imported" if existing_file else "created"
        message = f"The {fill_word} layer file is not valid.\n\n"
        if not self._layer_validation_error_msg:
            message = (
                f"{message}Make sure the {fill_word} layer is a writable USD file and is not located in a "
                f'"{_GAME_READY_ASSETS_FOLDER}" or "{_REMIX_CAPTURE_FOLDER}" directory.\n'
            )
        else:
            message = f"{message}{self._layer_validation_error_msg}"
        _TrexMessageDialog(
            message=message,
            disable_cancel_button=True,
        )

    def _on_stage_closed(self, _event) -> None:
        """Clear stage-owned pins and displayed targets, including hidden panels."""
        for frame in (
            self._mesh_properties_collapsable_frame,
            self._material_properties_collapsable_frame,
            self._particle_properties_collapsable_frame,
            self._logic_properties_collapsable_frame,
        ):
            frame.reset_pin()

        self._mesh_properties_widget.refresh([])
        self._material_properties_widget.refresh([])
        self._particle_properties_widget.refresh([], [])
        self._logic_properties_widget.refresh([], valid_target_prims=[])

    def _on_tree_selection_changed(self, items):
        """Tree selection changed callback - skipped when window invisible."""
        if not self._window_visible:
            return
        self.__refresh_property_widgets()
        # Rebuild all collapsible frames to update pin labels
        self._mesh_properties_collapsable_frame.root.rebuild()
        self._material_properties_collapsable_frame.root.rebuild()
        self._particle_properties_collapsable_frame.root.rebuild()
        self._logic_properties_collapsable_frame.root.rebuild()

    def __refresh_property_widgets(self, *, include_collapsed: bool = False) -> None:
        if include_collapsed or not self._mesh_properties_collapsable_frame.root.collapsed:
            self._refresh_mesh_properties_widget()

        selected_prims = None
        if (
            (include_collapsed or not self._material_properties_collapsable_frame.root.collapsed)
            and self._window_visible
            and not self._material_properties_collapsable_frame.pinned
        ):
            selected_prims = self._get_prims_from_selection()
            self._refresh_material_properties_widget(selected_prims=selected_prims)
        if (
            (include_collapsed or not self._particle_properties_collapsable_frame.root.collapsed)
            and not self._particle_properties_collapsable_frame.pinned
            and self._particle_properties_widget
        ):
            if selected_prims is None:
                selected_prims = self._get_prims_from_selection()
            self._refresh_particle_properties_widget(selected_prims=selected_prims)
        if (
            (include_collapsed or not self._logic_properties_collapsable_frame.root.collapsed)
            and not self._logic_properties_collapsable_frame.pinned
            and self._logic_properties_widget
        ):
            if selected_prims is None:
                selected_prims = self._get_prims_from_selection()
            self._refresh_logic_properties_widget(
                prototype_prims=_unique_prim_sequence(selected_prims, prototypes_only=True)
            )

    def _refresh_mesh_properties_widget(self):
        if self._mesh_properties_collapsable_frame.pinned:
            return
        items = self._selection_tree_widget.get_selection()
        self._mesh_properties_widget.refresh(items)

    def _refresh_material_properties_widget(self, *, selected_prims: list[Usd.Prim] | None = None):
        """Refresh material properties widget - skipped when window invisible.

        Args:
            selected_prims: Selected prims to reuse, or ``None`` to read the current selection.
        """
        if not self._window_visible:
            return
        if self._material_properties_collapsable_frame.pinned:
            return

        # Grab the selection prims and refresh the properties
        if selected_prims is None:
            selected_prims = self._get_prims_from_selection()
        self._material_properties_widget.refresh(selected_prims)

    def _refresh_particle_properties_widget(self, *, selected_prims: list[Usd.Prim] | None = None):
        """Refresh the particle properties widget based on selection.

        Args:
            selected_prims: Selected prims to reuse, or ``None`` to read the current selection.
        """
        if self._particle_properties_collapsable_frame.pinned:
            return

        if not self._particle_properties_widget:
            return

        particle_system_prims, valid_target_prims = self._get_particle_selection_prims(selected_prims=selected_prims)
        particle_system_paths = [str(prim.GetPath()) for prim in particle_system_prims]
        particle_system_path_set = set(particle_system_paths)
        valid_target_paths = [
            str(prim.GetPath()) for prim in valid_target_prims if str(prim.GetPath()) not in particle_system_path_set
        ]

        # Refresh the widget
        self._particle_properties_widget.refresh(particle_system_paths, valid_target_paths)

    def _on_frame_prim(self, prim: Usd.Prim):
        viewport = _get_active_viewport()
        if viewport:
            viewport.frame_viewport_selection([str(prim.GetPath())])

    def _refresh_logic_properties_widget(self, *, prototype_prims: list[Usd.Prim] | None = None):
        """Refresh the logic properties widget based on prototype selection.

        Args:
            prototype_prims: Prototype prims to reuse, or ``None`` to resolve the current selection.
        """
        if self._logic_properties_collapsable_frame.pinned:
            return

        if not self._logic_properties_widget:
            return

        if prototype_prims is None:
            prototype_prims = self._get_prims_from_selection(prototypes_only=True)
        items: list[Usd.Prim] = []
        valid_target_prims: list[Usd.Prim] = []
        roots_by_path: dict[Sdf.Path, Usd.Prim | None] = {}
        for prim in prototype_prims:
            if prim.GetTypeName() == OMNI_GRAPH_NODE_TYPE:
                items.append(prim)
            # Get asset path from prim
            parent = LogicGraphCore.get_graph_root_prim(prim, roots_by_path)
            if parent:
                valid_target_prims.append(parent)

        self._logic_properties_widget.refresh(items, valid_target_prims=valid_target_prims)

    def refresh(self):
        if not self.root_widget.visible:
            return

        self._selection_tree_widget.refresh()
        self.__refresh_property_widgets(include_collapsed=True)

    def update_layer_manager_visibility(self) -> None:
        """Show and reveal the layer manager when its section and parent window are visible."""
        visible = self._collapsible_frame_states[CollapsiblePanels.LAYERS] and self.window_visible
        self._layer_tree_widget.show(visible)
        if self._layer_reveal_task:
            self._layer_reveal_task.cancel()
        self._layer_reveal_task = (
            asyncio.ensure_future(self._layer_tree_widget.frame_edit_target()) if visible else None
        )

    def show(self, visible: bool):
        super().show(visible)
        # Update the widget visibility
        self.root_widget.visible = visible
        self.update_layer_manager_visibility()
        self._bookmark_tree_widget.show(self._collapsible_frame_states[CollapsiblePanels.BOOKMARKS] and visible)
        # self._selection_history_widget.show(self._collapsible_frame_states[CollapsiblePanels.HISTORY] and visible)
        self._selection_tree_widget.show(self._collapsible_frame_states[CollapsiblePanels.SELECTION] and visible)
        self._mesh_properties_widget.show(self._collapsible_frame_states[CollapsiblePanels.MESH_PROPERTIES] and visible)
        self._material_properties_widget.show(
            self._collapsible_frame_states[CollapsiblePanels.MATERIAL_PROPERTIES] and visible
        )
        self._particle_properties_widget.show(
            self._collapsible_frame_states[CollapsiblePanels.PARTICLE_PROPERTIES] and visible
        )
        self._logic_properties_widget.show(
            self._collapsible_frame_states[CollapsiblePanels.LOGIC_PROPERTIES] and visible
        )
        if visible:
            self.refresh()

    def destroy(self):
        if self._layer_reveal_task:
            self._layer_reveal_task.cancel()
            self._layer_reveal_task = None
        if self._layer_tree_widget is not None:
            self._layer_tree_widget.show(False)
            self._layer_tree_widget.destroy()
        if self._property_group_menu_task is not None:
            self._property_group_menu_task.cancel()
            self._property_group_menu_task = None
        if self._property_transfer_window is not None:
            self._property_transfer_window.destroy()
        if self._context_menu is not None:
            self._context_menu.destroy()
        if self._layer_manager is not None:
            self._layer_manager.destroy()
        _reset_default_attrs(self)
