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

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import omni.kit.test
from carb.settings import get_settings
from omni import ui
from omni.flux.asset_importer.widget.common.asset_browser import AssetBrowserWindow
from omni.kit import ui_test
from omni.kit.app import get_app

__all__ = ["TestAssetLibrary"]


class TestAssetLibrary(omni.kit.test.AsyncTestCase):
    """Exercise ordinary selection through the real filtered library browser."""

    async def test_add_selection_unlisted_asset_url_added_and_window_closed(self):
        """Keep the original selection controls and close-on-add behavior."""
        extension = Path(get_app().get_extension_manager().get_extension_path_by_module(__name__))
        folder_settings = "/exts/omni.kit.browser.asset/folders"
        previous_folders = {
            path: get_settings().get(path) for path in (folder_settings, "/persistent" + folder_settings)
        }
        browser = None
        added = []
        with TemporaryDirectory() as directory:
            root = Path(directory)
            # A real local collection keeps selection independent of remote library availability.
            asset = root / "available.usda"
            asset.write_text('#usda 1.0\ndef Xform "Asset" {}\n', encoding="utf-8")
            thumbnails = root / ".thumbs" / "256x256"
            thumbnails.mkdir(parents=True)
            (thumbnails / "available.usda.png").write_bytes((extension / "data" / "icon.png").read_bytes())
            try:
                for path in previous_folders:
                    get_settings().set(path, [root.as_posix()])
                browser = AssetBrowserWindow(added.extend)
                browser.show_window(True)

                # Browsing becomes available directly, with the original close-on-add option selected.
                async with asyncio.timeout(30):
                    while not ui_test.find_all("Remix Assets//Frame/**/Label[*].text=='available'"):
                        await get_app().next_update_async()
                await ui_test.human_delay()
                checkbox = ui_test.find("Remix Assets//Frame/**/CheckBox[*].identifier=='close_library_on_add'")
                self.assertTrue(checkbox.widget.model.get_value_as_bool())
                self.assertFalse(ui_test.find_all("Remix Assets//Frame/**/Button[*].text=='Retry'"))
                self.assertIsNone(ui.Workspace.get_window("Validate Library Assets"))

                # An ordinary thumbnail adds its source URL and closes the library window.
                await ui_test.find("Remix Assets//Frame/**/Label[*].text=='available'").click()
                await ui_test.find("Remix Assets//Frame/**/Button[*].identifier=='add_library_selection'").click()
                self.assertEqual(added, [asset.as_posix()])
                self.assertFalse(ui.Workspace.get_window("Remix Assets").visible)
            finally:
                if browser is not None:
                    browser.destroy()
                for path, value in previous_folders.items():
                    if value is None:
                        get_settings().destroy_item(path)
                    else:
                        get_settings().set(path, value)
