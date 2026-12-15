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

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import carb
import omni.kit.app
import omni.kit.test
import omni.ui as ui
import omni.usd
from carb.input import KeyboardInput
from omni.flux.property_widget_builder.model.usd import USDAttributeItem, USDDelegate, USDModel
from omni.flux.property_widget_builder.model.usd.setup_ui import USDPropertyWidget
from omni.flux.property_widget_builder.widget import ItemGroup
from omni.flux.utils.tests.menu import assert_menu_items_render_top_to_bottom, wait_for_menu_items
from omni.flux.property_widget_builder.delegates import ColorGradientField
from omni.kit import ui_test
from pxr import Gf, Sdf, Usd, Vt


def _attr_path(prim_path: str, name: str) -> Sdf.Path:
    return Sdf.Path(f"{prim_path}.{name}")


def _create_item_group(name: str, children: list) -> ItemGroup:
    group = ItemGroup(name, expanded=True)
    for child in children:
        child.parent = group
    return group


async def _wait(n: int = 5):
    for _ in range(n):
        await omni.kit.app.get_app().next_update_async()


def _find_gradient_and_scalar_rows(delegate):
    """Find the gradient and scalar rows by their fixture property names."""
    rows_by_name = {row.name: row for row in delegate._rows.values()}
    return rows_by_name.get("primvars:particle:testColor:values"), rows_by_name.get("primvars:particle:mass")


def _print_row_diagnostics(label, row):
    carb.log_info(f"{label} row:")
    for i, bg in enumerate(row.override_background_widgets):
        carb.log_info(f"  override_bg[{i}]: y={bg.screen_position_y}, h={bg.computed_height}")
    if row.more_widget:
        carb.log_info(f"  more_widget (M): y={row.more_widget.screen_position_y}, h={row.more_widget.computed_height}")
    if row.default_indicator_widget:
        ci = row.default_indicator_widget
        carb.log_info(f"  default_indicator (circle): y={ci.screen_position_y}, h={ci.computed_height}")
    if row.mixed_indicator_widget:
        mi = row.mixed_indicator_widget
        carb.log_info(f"  mixed_indicator (dots): y={mi.screen_position_y}, h={mi.computed_height}")
    for i, w in enumerate(row.attribute_widgets):
        carb.log_info(f"  attribute_widget[{i}]: y={w.screen_position_y}, h={w.computed_height}")


class TestDelegateAlignment(omni.kit.test.AsyncTestCase):
    async def setUp(self):
        self._context = omni.usd.get_context()
        await self._context.new_stage_async()
        self._stage = self._context.get_stage()

        prim_path = "/World/TestParticle"
        self._prim = self._stage.DefinePrim(prim_path, "Xform")
        self._prim_path = prim_path

        # Gradient attributes
        self._prim.CreateAttribute("primvars:particle:testColor:values", Sdf.ValueTypeNames.Color4fArray).Set(
            Vt.Vec4fArray([Gf.Vec4f(1, 0, 0, 1), Gf.Vec4f(0, 0, 1, 1)])
        )
        self._prim.CreateAttribute("primvars:particle:testColor:times", Sdf.ValueTypeNames.FloatArray).Set(
            Vt.FloatArray([0.0, 1.0])
        )

        # Scalar attributes
        self._prim.CreateAttribute("primvars:particle:mass", Sdf.ValueTypeNames.Float).Set(1.5)
        self._prim.CreateAttribute("primvars:particle:lifetime", Sdf.ValueTypeNames.Float).Set(3.0)

        await _wait(5)

    async def tearDown(self):
        await self._context.close_stage_async()

    async def _build_grouped_property_widget(self):
        """Build a PropertyWidget with grouped items matching the real playground structure."""
        p = self._prim_path

        gradient_items = [
            USDAttributeItem("", [_attr_path(p, "primvars:particle:testColor:times")]),
            USDAttributeItem("", [_attr_path(p, "primvars:particle:testColor:values")]),
        ]
        scalar_items = [
            USDAttributeItem("", [_attr_path(p, "primvars:particle:mass")]),
            USDAttributeItem("", [_attr_path(p, "primvars:particle:lifetime")]),
        ]

        animation_group = _create_item_group("Lifetime Animation", gradient_items)
        physics_group = _create_item_group("Physics", scalar_items)

        model = USDModel(context_name="")
        delegate = USDDelegate()

        window = ui.Window("TestDelegateAlignment_Grouped", width=500, height=400)
        with window.frame:
            widget = USDPropertyWidget(context_name="", model=model, delegate=delegate)

        model.set_items([animation_group, physics_group])
        await _wait(15)
        await asyncio.sleep(0.3)
        await _wait(10)

        return window, delegate, model, widget

    async def _build_flat_property_widget(self):
        """Build a PropertyWidget with flat (ungrouped) items."""
        p = self._prim_path

        gradient_items = [
            USDAttributeItem("", [_attr_path(p, "primvars:particle:testColor:times")]),
            USDAttributeItem("", [_attr_path(p, "primvars:particle:testColor:values")]),
        ]
        scalar_item = USDAttributeItem("", [_attr_path(p, "primvars:particle:mass")])

        model = USDModel(context_name="")
        delegate = USDDelegate()

        window = ui.Window("TestDelegateAlignment_Flat", width=500, height=300)
        with window.frame:
            widget = USDPropertyWidget(context_name="", model=model, delegate=delegate)

        model.set_items([*gradient_items, scalar_item])
        await _wait(15)
        await asyncio.sleep(0.3)
        await _wait(10)

        return window, delegate, model, widget

    def _assert_top_alignment(self, gradient_row, scalar_row):
        """Assert that branch indicators are top-aligned in the gradient row."""
        carb.log_info("=== ALIGNMENT DIAGNOSTICS ===")
        _print_row_diagnostics("Gradient", gradient_row)
        _print_row_diagnostics("Scalar", scalar_row)
        carb.log_info("=== END DIAGNOSTICS ===")

        # The gradient row's value widget should meet its configured height.
        gradient_value_height = max((w.computed_height for w in gradient_row.attribute_widgets), default=0)
        self.assertGreaterEqual(
            gradient_value_height, ColorGradientField.HEIGHT, "Gradient value widget should meet its configured height"
        )

        # For each indicator type, check that the Y offset from the row's
        # attribute widget top is similar for gradient and scalar rows.
        # Both rows' attribute_widget[0] starts at the row top.
        for attr_name, label in [
            ("default_indicator_widget", "Default indicator (circle)"),
            ("more_widget", "M badge"),
        ]:
            g_widget = getattr(gradient_row, attr_name, None)
            s_widget = getattr(scalar_row, attr_name, None)
            if not g_widget or not s_widget:
                continue

            g_row_top = (
                gradient_row.attribute_widgets[0].screen_position_y
                if gradient_row.attribute_widgets
                else g_widget.screen_position_y
            )
            s_row_top = (
                scalar_row.attribute_widgets[0].screen_position_y
                if scalar_row.attribute_widgets
                else s_widget.screen_position_y
            )

            g_offset = g_widget.screen_position_y - g_row_top
            s_offset = s_widget.screen_position_y - s_row_top

            carb.log_info(f"{label} - Gradient offset: {g_offset:.1f}, Scalar offset: {s_offset:.1f}")

            self.assertAlmostEqual(
                g_offset,
                s_offset,
                delta=4,
                msg=f"{label} not top-aligned. Gradient offset={g_offset:.1f}, Scalar offset={s_offset:.1f}",
            )

    async def test_modification_menu_items_render_top_to_bottom(self):
        """Render the modification menu for a mixed selection and pass only eligible specs to transfer."""
        root_layer = self._stage.GetRootLayer()
        mass_path = _attr_path(self._prim_path, "primvars:particle:mass")
        node_path = "/World/TestGraph/TestNode"
        self._stage.DefinePrim("/World/TestGraph", "OmniGraph")
        node = self._stage.DefinePrim(node_path, "OmniGraphNode")
        node.CreateAttribute("inputs:testValue", Sdf.ValueTypeNames.Float).Set(1.0)
        rows = [
            USDAttributeItem("", [mass_path], display_attr_names=["Mass"]),
            USDAttributeItem(
                "", [_attr_path(self._prim_path, "primvars:particle:lifetime")], display_attr_names=["Lifetime"]
            ),
            USDAttributeItem("", [_attr_path(node_path, "inputs:testValue")], display_attr_names=["Node Input"]),
        ]
        transfer_stacks_by_row = {}

        def build_transfer_menu(_model, _item, stacks_by_row, _sub_layers, _enabled):
            transfer_stacks_by_row.update(stacks_by_row)
            ui.MenuItem("Transfer This Property Modification")

        # Author an override on Mass and Node Input. Lifetime is authored only in the root.
        with tempfile.TemporaryDirectory() as tmpdir:
            override_layer = Sdf.Layer.CreateNew(str(Path(tmpdir) / "modification_override.usda"))
            root_layer.subLayerPaths.append(override_layer.identifier)
            with Usd.EditContext(self._stage, override_layer):
                self._prim.GetAttribute("primvars:particle:mass").Set(2.5)
                node.GetAttribute("inputs:testValue").Set(3.0)
            self.assertTrue(rows[0].get_row_state().is_overriden)
            self.assertFalse(rows[1].get_row_state().is_overriden)
            self.assertTrue(rows[2].get_row_state().is_overriden)
            model = USDModel(context_name="")
            delegate = USDDelegate(layer_transfer_menu_fn=build_transfer_menu)
            window = ui.Window("Mixed property transfer", width=500, height=300)
            with window.frame:
                widget = USDPropertyWidget(context_name="", model=model, delegate=delegate)
            try:
                model.set_items(rows)
                await ui_test.human_delay()

                # Select all three rendered rows, then open the modification menu from the eligible Mass row.
                def find_row(label):
                    return ui_test.find(f"{window.title}//Frame/**/Label[*].text=='{label}'")

                mass_row = find_row("Mass")
                self.assertIsNotNone(mass_row)
                await mass_row.click()
                await ui_test.human_delay()
                async with ui_test.KeyDownScope(KeyboardInput.LEFT_CONTROL):
                    for label in ("Lifetime", "Node Input"):
                        row = find_row(label)
                        self.assertIsNotNone(row)
                        await row.click()
                        await ui_test.human_delay()
                self.assertCountEqual(widget.tree_view.selection, rows)
                buttons = ui_test.find_all(f"{window.title}//Frame/**/Image[*].identifier=='override_more_menu_button'")
                self.assertTrue(buttons)
                await min(buttons, key=lambda button: abs(button.center.y - mass_row.center.y)).click()
                await ui_test.human_delay()

                # The menu stays ordered and passes the Mass override alone to its transfer action.
                await ui_test.menu.get_context_menu()
                menu = ui.Menu.get_current()
                menu_items = await wait_for_menu_items(
                    menu,
                    [
                        "Revert This Property Modification",
                        "Transfer This Property Modification",
                    ],
                )
                assert_menu_items_render_top_to_bottom(self, menu_items)
                self.assertEqual(list(transfer_stacks_by_row), [rows[0]])
                (mass_stack,) = transfer_stacks_by_row[rows[0]]
                self.assertCountEqual(
                    mass_stack,
                    [root_layer.GetPropertyAtPath(mass_path), override_layer.GetPropertyAtPath(mass_path)],
                )
            finally:
                current_menu = ui.Menu.get_current()
                if current_menu and current_menu.shown:
                    current_menu.hide()
                widget.destroy()
                model.destroy()
                window.destroy()
                root_layer.subLayerPaths.remove(override_layer.identifier)

    async def test_branch_indicators_top_aligned_flat(self):
        """Branch indicators should be top-aligned in gradient rows (flat items, no groups)."""
        window, delegate, model, widget = await self._build_flat_property_widget()
        try:
            gradient_row, scalar_row = _find_gradient_and_scalar_rows(delegate)
            self.assertIsNotNone(gradient_row, "Could not find gradient row")
            self.assertIsNotNone(scalar_row, "Could not find scalar row")
            self._assert_top_alignment(gradient_row, scalar_row)
        finally:
            widget.destroy()
            window.destroy()

    async def test_branch_indicators_top_aligned_grouped(self):
        """Branch indicators should be top-aligned in gradient rows (grouped items matching playground)."""
        window, delegate, model, widget = await self._build_grouped_property_widget()
        try:
            gradient_row, scalar_row = _find_gradient_and_scalar_rows(delegate)
            self.assertIsNotNone(gradient_row, "Could not find gradient row")
            self.assertIsNotNone(scalar_row, "Could not find scalar row")
            self._assert_top_alignment(gradient_row, scalar_row)
        finally:
            widget.destroy()
            window.destroy()
