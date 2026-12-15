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

import asyncio

import omni.kit
import omni.ui as ui
import omni.usd
from omni.flux.material_api import ShaderInfoAPI, UsdShadePropertyPlaceholder
from omni.flux.property_widget_builder.model.usd import DisableAllListenersBlock as _USDDisableAllListenersBlock
from omni.flux.property_widget_builder.model.usd import BuildLayerTransferMenu as _BuildLayerTransferMenu
from omni.flux.property_widget_builder.model.usd import PropertyGroupExpansionMixin as _PropertyGroupExpansionMixin
from omni.flux.property_widget_builder.model.usd import USDDelegate as _USDPropertyDelegate
from omni.flux.property_widget_builder.model.usd import USDMetadataListItem as _USDMetadataListItem
from omni.flux.property_widget_builder.model.usd import USDModel as _USDPropertyModel
from omni.flux.property_widget_builder.model.usd import USDPropertyWidget as _PropertyWidget
from omni.flux.property_widget_builder.model.usd import VirtualUSDAttributeItem as _VirtualUSDAttributeItem
from omni.flux.property_widget_builder.model.usd import VirtualUSDAttrListItem as _VirtualUSDAttrListItem
from omni.flux.property_widget_builder.model.usd import get_usd_listener_instance as _get_usd_listener_instance
from omni.flux.property_widget_builder.widget import FieldBuilder as _FieldBuilder
from omni.flux.property_widget_builder.widget import ItemGroup as _ItemGroup
from omni.flux.utils.common import Event as _Event
from omni.flux.utils.common import EventSubscription as _EventSubscription
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from pxr import Sdf, Usd, UsdShade, Vt

from .bounds_adapter import MaterialBoundsAdapter as _MaterialBoundsAdapter
from .material_visibility_orchestrator import MaterialVisibilityOrchestrator as _MaterialVisibilityOrchestrator
from .lookup_table import LOOKUP_TABLE


_USD_UV_TEXTURE_SHADER_ID = "UsdUVTexture"

SHADER_ATTR_IGNORE_LIST = [
    "outputs:out",
    "info:id",
    "info:implementationSource",
    "info:mdl:sourceAsset",
    "info:mdl:sourceAsset:subIdentifier",
    "ui:displayName",
    "inputs:v",
]


class MaterialPropertyWidget(_PropertyGroupExpansionMixin):
    def __init__(
        self,
        context_name: str,
        tree_column_widths: list[ui.Length] | None = None,
        columns_resizable: bool = False,
        right_aligned_labels: bool = True,
        lookup_table: dict[str, dict[str, str]] | None = None,
        create_color_space_attributes: bool = True,
        field_builders: list[_FieldBuilder] | None = None,
        layer_transfer_menu_fn: _BuildLayerTransferMenu | None = None,
    ):
        """
        Args:
            context_name (str)
            tree_column_widths (list[ui.Length] | None)
            columns_resizable (bool): Whether the columns are resizable
            right_aligned_labels (bool): Whether the labels are right aligned or left aligned
            lookup_table (dict[str, dict[str, str]] | None): Table used to override display name or group for
                attributes.
            create_color_space_attributes (bool)
            field_builders (List[_FieldBuilder])
        """

        self._default_attr = {
            "_context": None,
            "_root_frame": None,
            "_property_widget": None,
            "_property_model": None,
            "_property_delegate": None,
            "_conditional_visibility_orchestrator": None,
            "_layer_transfer_menu_fn": None,
            "_tree_column_widths": None,
            "_columns_resizable": None,
            "_right_aligned_labels": None,
            "_lookup_table": None,
            "_paths": None,
        }
        for attr, value in self._default_attr.items():
            setattr(self, attr, value)

        self.__refresh_done = _Event()

        self._context_name = context_name
        self._context = omni.usd.get_context(context_name)
        self._tree_column_widths = tree_column_widths
        self._columns_resizable = columns_resizable
        self._right_aligned_labels = right_aligned_labels
        self._layer_transfer_menu_fn = layer_transfer_menu_fn

        self.__usd_listener_instance = _get_usd_listener_instance()

        self._paths = []
        self._refresh_task: asyncio.Task | None = None
        self._lookup_table = lookup_table or LOOKUP_TABLE

        self._create_color_space_attributes = create_color_space_attributes

        self.__create_ui(field_builders=field_builders)

    def _refresh_done(self):
        """Call the event object that has the list of functions"""
        self.__refresh_done()

    def subscribe_refresh_done(self, callback):
        """
        Return the object that will automatically unsubscribe when destroyed.
        """
        return _EventSubscription(self.__refresh_done, callback)

    @property
    def field_builders(self):
        if self._property_delegate is None:
            raise AttributeError("Need to run __create_ui first.")
        return self._property_delegate.field_builders

    def __create_ui(self, field_builders: list[_FieldBuilder] | None = None):
        self._property_model = _USDPropertyModel(self._context_name)
        self._property_delegate = _USDPropertyDelegate(
            field_builders=field_builders,
            right_aligned_labels=self._right_aligned_labels,
            layer_transfer_menu_fn=self._layer_transfer_menu_fn,
        )
        self._root_frame = ui.Frame()
        with self._root_frame:
            self._property_widget = _PropertyWidget(
                self._context_name,
                model=self._property_model,
                delegate=self._property_delegate,
                tree_column_widths=self._tree_column_widths,
                columns_resizable=self._columns_resizable,
                refresh_callback=self.refresh,
            )

    @property
    def refresh_task(self) -> asyncio.Task[bool] | None:
        """Return the latest refresh task, whose result indicates whether it published rows."""
        return self._refresh_task

    def refresh(self, paths: list[str | Sdf.Path] | None = None):
        """
        Refresh the panel with the given prim paths

        Args:
            paths: the USD prim paths to use
        """
        if paths is not None:
            self._paths = paths
        if self._refresh_task is not None:
            self._refresh_task.cancel()
        self._refresh_task = asyncio.ensure_future(self._deferred_refresh())

    @omni.usd.handle_exception
    async def _deferred_refresh(self) -> bool:
        """Refresh material properties after deferred MDL attributes become available."""
        # Wait 1 frame to make sure the USD it up-to-date
        await omni.kit.app.get_app().next_update_async()

        if not self._root_frame or not self._root_frame.visible:
            return False

        if self.__usd_listener_instance and self._property_model:
            self.__usd_listener_instance.remove_model(self._property_model)

        self._conditional_visibility_orchestrator = None
        stage: Usd.Stage = self._context.get_stage()
        items: list[_ItemGroup | _VirtualUSDAttributeItem | _VirtualUSDAttrListItem] = []
        valid_paths: list[Sdf.Path] = []

        if stage is not None:
            prims = [stage.GetPrimAtPath(path) for path in self._paths]

            # relative attr name to item
            attr_added: dict[
                str, list[tuple[Usd.Prim, Usd.Attribute | UsdShadePropertyPlaceholder, UsdShadePropertyPlaceholder]]
            ] = {}
            property_metadata_cache = {}

            with _USDDisableAllListenersBlock(self.__usd_listener_instance):
                material_shaders: list[tuple[Usd.Prim, Usd.Prim | None, bool]] = []
                missing_input_source = False
                has_uv_texture = False
                for prim in prims:
                    if not prim.IsValid() or not prim.IsA(UsdShade.Material):
                        missing_input_source = True
                        continue
                    shader_prim = omni.usd.get_shader_from_material(prim, True)
                    is_uv_texture = bool(shader_prim) and (
                        UsdShade.Shader(shader_prim).GetShaderId() == _USD_UV_TEXTURE_SHADER_ID
                    )
                    material_shaders.append((prim, shader_prim, is_uv_texture))
                    if shader_prim:
                        has_uv_texture = has_uv_texture or is_uv_texture
                        valid_paths.append(shader_prim.GetPath())
                    else:
                        missing_input_source = True
                    valid_paths.append(prim.GetPath())

                # Missing contributors prevent common inputs; UV textures retain their additional color-space entries.
                skip_inputs = len(prims) > 1 and missing_input_source and not has_uv_texture
                for prim, shader_prim, is_uv_texture in material_shaders:
                    if shader_prim and not skip_inputs:
                        # iterate over input parameters defined in mdls as well as attributes:
                        for shader_attr in ShaderInfoAPI(
                            shader_prim, property_metadata_cache=property_metadata_cache
                        ).get_input_properties():
                            if shader_attr.IsHidden():
                                continue
                            attr_name = shader_attr.GetName()
                            # check if shader attribute already exists in material
                            material_attr = prim.GetAttribute(attr_name)
                            if material_attr.IsHidden():
                                continue
                            if material_attr:
                                # use material attribute NOT shader attribute
                                attr_added.setdefault(attr_name, []).append((shader_prim, material_attr, shader_attr))
                                continue

                            if any(ignore_name in attr_name for ignore_name in SHADER_ATTR_IGNORE_LIST):
                                continue

                            # Tuple layout is (shader_prim, value_source, metadata_source). When the material has no
                            # authored attribute yet, the MDL placeholder supplies both the virtual value and metadata.
                            attr_added.setdefault(attr_name, []).append((shader_prim, shader_attr, shader_attr))

                        # add source color space
                        if is_uv_texture:
                            shader = UsdShade.Shader(shader_prim)
                            attr_name = "inputs:sourceColorSpace"
                            attr_mat = prim.GetAttribute(attr_name)
                            attr_shader = shader.GetAttribute(attr_name)
                            if not attr_mat and not attr_shader:
                                type_name = Sdf.ValueTypeNames.Find("token")
                                attr_mat = shader.CreateInput("sourceColorSpace", type_name).GetAttr()
                                attr_mat.SetMetadata("allowedTokens", Vt.TokenArray(3, ("auto", "raw", "sRGB")))
                                attr_mat.Set("auto")
                            elif attr_mat.GetTypeName() == Sdf.ValueTypeNames.Token:
                                tokens = attr_mat.GetMetadata("allowedTokens")
                                if not tokens:
                                    # fix missing tokens on attribute
                                    attr_mat.SetMetadata("allowedTokens", ["auto", "raw", "sRGB"])
                            attr_placeholder = UsdShadePropertyPlaceholder(attr_name, attr_mat.GetAllMetadata(), True)
                            attr_added.setdefault(attr_name, []).append((shader_prim, attr_mat, attr_placeholder))

                num_prims = len(prims)
                self._conditional_visibility_orchestrator = _MaterialVisibilityOrchestrator()

                group_items = {}
                for attr_name, prims_and_placeholders in attr_added.items():
                    # Only allow editing common attributes
                    if 1 < num_prims != len(prims_and_placeholders):
                        # skipping attribute because not all prims have it
                        continue
                    attributes = [
                        shader_prim_.GetAttribute(attr_.GetName()) for shader_prim_, attr_, _ in prims_and_placeholders
                    ]
                    attribute_paths = [attr_.GetPath() for attr_ in attributes]
                    _shader_prim, value_source, metadata_source = prims_and_placeholders[0]
                    placeholder_default_value = value_source.GetDefaultValue()
                    resolved_attr_name = value_source.GetName()
                    display_attr_names = [resolved_attr_name]
                    display_name = metadata_source.GetMetadata(Sdf.PropertySpec.DisplayNameKey)
                    if display_name:
                        display_attr_names = [display_name]
                    if attr_name in self._lookup_table:
                        display_attr_names = [self._lookup_table[attr_name]["name"]]

                    value_type_name: Sdf.ValueTypeName | None = None
                    type_name: str | None = value_source.GetTypeName()
                    if type_name:
                        value_type_name = Sdf.ValueTypeNames.Find(type_name)

                    # description
                    description = "No description"
                    metadata = metadata_source.GetAllMetadata()
                    # Keep value-model metadata and bounds adapter separate:
                    # metadata feeds virtual value-model behavior, while
                    # bounds_adapter is the canonical bounds/step source.
                    bounds_adapter = _MaterialBoundsAdapter(metadata)
                    if metadata and metadata.get("documentation"):
                        description = metadata.get("documentation", description)
                    descriptions = [description]

                    sdr_metadata = metadata_source.GetMetadata("sdrMetadata")
                    if sdr_metadata and sdr_metadata.get("options"):
                        options: list[tuple[str, int]] | str = sdr_metadata.get("options")
                        if isinstance(options, list):
                            # ex: [('wrap_clamp', 0), ('wrap_repeat', 1), ('wrap_mirrored_repeat', 2), ('wrap_clip', 3)]
                            str_options = [name for name, _index in options]
                        elif isinstance(options, str):
                            # ex: 'mono_alpha:0|mono_average:1|mono_luminance:2|mono_maximum:3'
                            str_options = [name_and_index.split(":")[0] for name_and_index in options.split("|")]
                        else:
                            raise ValueError(f"Invalid sdrMetadata options type: {type(options)}")
                        str_default = str_options[placeholder_default_value or 0]
                        attr_item = _VirtualUSDAttrListItem(
                            self._context_name,
                            attribute_paths,
                            str_default,
                            str_options,
                            value_type_name=value_type_name,
                            metadata=metadata,
                            display_attr_names=display_attr_names,
                            display_attr_names_tooltip=descriptions,
                        )
                    else:
                        attr_item = _VirtualUSDAttributeItem(
                            self._context_name,
                            attribute_paths,
                            value_type_name=value_type_name,
                            default_value=placeholder_default_value,
                            metadata=metadata,
                            bounds_adapter=bounds_adapter,
                            display_attr_names=display_attr_names,
                            display_attr_names_tooltip=descriptions,
                        )

                    attr_display_group = metadata_source.GetDisplayGroup()
                    attr_name_lower = attr_name.lower()
                    if attr_display_group:
                        group_name = attr_display_group.removeprefix(UsdShade.Tokens.inputs.capitalize())
                    # if this is in the lookup table, we override
                    elif attr_name in self._lookup_table:
                        group_name = self._lookup_table[attr_name]["group"]
                    elif attr_name_lower.startswith("inputs"):
                        group_name = "Inputs"
                    elif attr_name_lower.startswith("output"):
                        group_name = "Outputs"
                    else:
                        group_name = "Other"

                    # texture attribute will get color space attribute
                    color_space_item = None
                    if self._create_color_space_attributes:
                        color_space_metadata = metadata_source.GetMetadata("colorSpace")
                        if color_space_metadata:
                            # this is a texture
                            # TODO: Add Support for metadata item when attr does not exist yet.
                            color_space_item = _USDMetadataListItem(
                                self._context_name,
                                attribute_paths,
                                "auto",
                                ["auto", "raw", "sRGB"],
                                display_attr_names=display_attr_names,
                                display_attr_names_tooltip=descriptions,
                                metadata_key="colorSpace",
                            )

                    if self._conditional_visibility_orchestrator.can_bind_attribute(resolved_attr_name):
                        # Color-space rows are USD metadata companions, not separate MDL inputs with their own
                        # anno::enable_if metadata, so they inherit the texture input's visibility.
                        self._conditional_visibility_orchestrator.bind_attribute(
                            attr_id=resolved_attr_name,
                            metadata_source=metadata_source,
                            item_or_items=(attr_item, color_space_item) if color_space_item is not None else attr_item,
                        )

                    if group_name is not None:
                        if group_name not in group_items:
                            group = _ItemGroup(group_name)
                            group_items[group_name] = group
                            items.append(group)
                        else:
                            group = group_items[group_name]
                        attr_item.parent = group
                        if color_space_item:
                            color_space_item.parent = group
                    else:
                        items.append(attr_item)
                        if color_space_item:
                            items.append(color_space_item)

                self._conditional_visibility_orchestrator.sync_and_evaluate_bindings()

        self._property_model.set_prim_paths(valid_paths)
        self._property_model.set_items(items)
        self.__usd_listener_instance.add_model(self._property_model)
        self._refresh_done()
        return True

    @property
    def property_model(self):
        return self._property_model

    def show(self, value):
        """
        Show the panel or not

        Args:
            value: visible or not
        """
        if self._property_widget is not None:
            self._property_widget.enable_listeners(value)
        self._root_frame.visible = value
        if not value and self.__usd_listener_instance and self._property_model:
            self.__usd_listener_instance.remove_model(self._property_model)
        if not value:
            self._property_delegate.reset()

    def destroy(self):
        if self._refresh_task is not None:
            self._refresh_task.cancel()
        self._refresh_task = None
        if self._root_frame:
            self._root_frame.clear()
        if self.__usd_listener_instance and self._property_model:
            self.__usd_listener_instance.remove_model(self._property_model)
        _reset_default_attrs(self)
        self.__usd_listener_instance = None
