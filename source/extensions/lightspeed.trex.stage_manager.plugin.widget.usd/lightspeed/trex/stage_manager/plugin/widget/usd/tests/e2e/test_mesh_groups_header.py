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

from carb.settings import get_settings as _get_settings
from omni import ui, usd
from omni.flux.prim_name.core import get_prim_name_core_instance as _get_prim_name_core_instance
from omni.flux.stage_manager.factory.plugins.tree_plugin import StageManagerTreeModel
from omni.flux.stage_manager.plugin.widget.usd.prim_tree import PrimTreeWidgetPlugin
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from pxr import Sdf

from lightspeed.trex.stage_manager.plugin.tree.usd.mesh_groups import MeshGroupsItem

__all__ = ["TestMeshGroupsHeader"]

_MESH_HASH_PATH = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"


class TestMeshGroupsHeader(AsyncTestCase):
    """Test the name field of a Meshes header row with a real stage."""

    async def setUp(self) -> None:
        """Show nicknames and open a stage with a nickname on the `mesh_HASH` prim and on its `mesh` child."""
        settings = _get_settings()
        setting_path = "/exts/omni.flux.prim_name.core/display_nicknames"
        previous_setting = settings.get(setting_path)
        if previous_setting is None:
            self.addCleanup(settings.destroy_item, setting_path)
        else:
            self.addCleanup(settings.set, setting_path, previous_setting)
        settings.set_bool(setting_path, True)

        self._context = usd.get_context()
        await self._context.new_stage_async()
        stage = self._context.get_stage()
        mesh_hash = stage.DefinePrim(_MESH_HASH_PATH, "Xform")
        mesh_hash.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True).Set("Front Door")
        self._mesh = stage.DefinePrim(f"{_MESH_HASH_PATH}/mesh", "Mesh")
        self._mesh.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True).Set("Door")
        self._window = ui.Window("Test Meshes Header", width=ui.Pixel(300), height=ui.Pixel(100))
        self.addCleanup(self._window.destroy)
        self._item: MeshGroupsItem | None = None

    async def tearDown(self) -> None:
        """Release the row before the stage closes, then close the test stage."""
        if self._item is not None:
            self._item.destroy()
        await self._context.close_stage_async()

    async def test_mesh_header_shows_and_toggles_the_mesh_hash_nickname(self):
        """Show the nickname of `mesh_HASH`, not of its `mesh` child, and toggle only `mesh_HASH`."""
        # Show both nicknames for the test, and restore their original visibility at cleanup.
        core = _get_prim_name_core_instance()
        mesh_path = self._mesh.GetPath()
        self._show_nickname_until_cleanup(core, mesh_path)
        self._show_nickname_until_cleanup(core, _MESH_HASH_PATH)

        # Build the header row of the `mesh` prim, as the Meshes model does.
        self._item = MeshGroupsItem(
            "mesh_0AB745B8BEE1F16B", self._mesh, is_virtual=True, name_path=Sdf.Path(_MESH_HASH_PATH)
        )
        model = StageManagerTreeModel()
        self.addCleanup(model.destroy)
        with self._window.frame:
            PrimTreeWidgetPlugin().build_ui(model, self._item, 0, False)

        # The header shows the nickname of `mesh_HASH`, which its instances also show.
        indicator = await self._wait_for_widget("VStack[*].identifier=='prim_nickname_indicator'")
        await self._wait_for_widget("Label[*].identifier=='nickname_field'", text="Front Door")

        # A click on the dot hides only the `mesh_HASH` nickname, and the header shows the `mesh_HASH` name.
        await indicator.click()
        await self._wait_for_widget("Label[*].identifier=='nickname_field'", text="mesh_0AB745B8BEE1F16B")
        self.assertFalse(core.is_nickname_shown(_MESH_HASH_PATH))
        self.assertTrue(core.is_nickname_shown(mesh_path))

    async def test_mesh_leaf_row_name_field_takes_the_row_width(self):
        """Give the name field of a leaf row the width of the row, so that a name elides only in a full row."""
        # Build a leaf row, as the Meshes model does for a prim below a header.
        self._item = MeshGroupsItem("mesh_0AB745B8BEE1F16B", self._mesh.GetParent())
        model = StageManagerTreeModel()
        self.addCleanup(model.destroy)
        with self._window.frame:
            PrimTreeWidgetPlugin().build_ui(model, self._item, 0, False)

        # The field elides the name at its own width. A spacer next to the field takes half of the row.
        field = await self._wait_for_widget("UsdPrimNameField[*].identifier=='nickname_field'")
        self.assertGreater(field.widget.computed_width, self._window.frame.computed_width / 2)

    def _show_nickname_until_cleanup(self, core, path) -> None:
        """Show the nickname of the path, and restore its original visibility at cleanup."""
        was_shown = core.is_nickname_shown(path)
        if not was_shown:
            core.toggle_local(path)
        self.addCleanup(lambda: core.is_nickname_shown(path) == was_shown or core.toggle_local(path))

    async def _wait_for_widget(self, selector: str, *, text: str | None = None) -> ui_test.WidgetRef:
        """Wait for the widget and its expected text after Kit draws the window."""
        query = f"{self._window.title}//Frame/**/{selector}"
        last_value = None
        for _ in range(20):
            for match in ui_test.find_all(query):
                widget = match.widget
                last_value = widget.text if text is not None else None
                if widget.computed_height > 0 and (text is None or last_value == text):
                    return match
            await ui_test.human_delay()
        raise AssertionError(f"{query}: expected {text!r}, last value was {last_value!r}.")
