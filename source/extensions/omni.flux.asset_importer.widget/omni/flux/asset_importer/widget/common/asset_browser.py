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
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

import omni.appwindow
import omni.ui as ui
from carb.eventdispatcher import Event, get_eventdispatcher
from omni.flux.utils.common.omni_url import OmniUrl as _OmniUrl
from omni.kit.app import get_app
from omni.kit.browser.asset.delegate import AssetDetailDelegate as _AssetDetailDelegate
from omni.kit.browser.asset.model import AssetBrowserModel as _AssetBrowserModel
from omni.kit.browser.core import CategoryItem as _CategoryItem
from omni.kit.browser.folder.core import FileDetailItem as _FileDetailItem
from omni.kit.browser.folder.core import TreeFolderBrowserWidget as _TreeFolderBrowserWidget

__all__ = ["AssetBrowserModel", "AssetBrowserWindow", "AssetDetailDelegate"]


def _canonical_asset_url(url: str) -> str:
    """Match encoded HTTP library URLs while keeping different hosts and paths distinct."""
    parts = urlsplit(url)
    scheme = "https" if parts.scheme in {"http", "https"} else parts.scheme
    return urlunsplit((scheme, parts.netloc.lower(), unquote(parts.path), "", ""))


class AssetDetailDelegate(_AssetDetailDelegate):
    def on_click(self, item) -> None:
        """Override to do nothing"""
        pass

    def on_right_click(self, item) -> None:
        """Override to do nothing"""
        pass

    def on_double_click(self, item) -> None:
        """Override to do nothing"""
        pass

    def on_drag(self, item) -> None:
        """Override to do nothing"""
        pass


class AssetBrowserModel(_AssetBrowserModel):
    """Provide selectable Asset Library items for ingestion."""

    def __init__(self, *args, **kwargs):
        """Load the bundled exclusions before the browser requests items."""
        extension_path = get_app().get_extension_manager().get_extension_path_by_module(__name__)
        exclusions_path = Path(extension_path) / "data" / "asset_library_exclusions.json"
        self.__excluded_urls = frozenset(
            _canonical_asset_url(url) for url in json.loads(exclusions_path.read_text(encoding="utf-8"))
        )
        super().__init__(*args, **kwargs)

    def get_detail_items(self, item: _CategoryItem) -> list[_FileDetailItem]:
        """Return selectable library items for the category.

        Args:
            item: Category whose assets to list.

        Returns:
            The category's assets with excluded URLs removed.
        """
        return [
            detail_item
            for detail_item in super().get_detail_items(item)
            if _canonical_asset_url(detail_item.url) not in self.__excluded_urls
        ]

    def execute(self, item) -> None:
        """Override to do nothing"""
        pass


class AssetBrowserWindow:
    """Browse library assets with known unsupported URLs hidden."""

    _SIZE_PERCENT_WINDOW = 0.86

    def __init__(self, add_callback_fn: Callable[[list[str | _OmniUrl]], Any]):
        """Create a library browser that sends selected URLs to the ingestion list."""
        self.__window = None
        self.__browser_model = None
        self.__delegate = None
        self.__widget = None
        self.__close_on_add_checkbox = None
        self.__add_callback_fn = add_callback_fn

        app_window = omni.appwindow.get_default_app_window()
        self.__subcription_app_window_size_changed = get_eventdispatcher().observe_event(
            event_name=omni.appwindow.GLOBAL_EVENT_WINDOW_RESIZE,
            on_event=self._on_app_window_size_changed,
            filter=app_window.get_event_key(),
            observer_name="omni.flux.asset_importer.widget:AssetBrowserWindow._on_app_window_size_changed",
            order=0,
        )

    def __create_ui(self):
        app_window = omni.appwindow.get_default_app_window()
        size = app_window.get_size()
        dpi_scale = ui.Workspace.get_dpi_scale()
        self.__browser_model = AssetBrowserModel()
        self.__delegate = AssetDetailDelegate(self.__browser_model)
        self.__window = ui.Window(
            "Remix Assets",
            width=size[0] * self._SIZE_PERCENT_WINDOW / dpi_scale,
            height=size[1] * self._SIZE_PERCENT_WINDOW / dpi_scale,
            visible=False,
            flags=ui.WINDOW_FLAGS_MODAL | ui.WINDOW_FLAGS_NO_DOCKING,
        )
        with self.__window.frame:
            with ui.VStack():
                self.__widget = _TreeFolderBrowserWidget(self.__browser_model, detail_delegate=self.__delegate)
                with ui.HStack(spacing=ui.Pixel(16), height=ui.Pixel(24)):
                    ui.Spacer()
                    ui.Button("Add selection", clicked_fn=self.__add_selected_items, identifier="add_library_selection")
                    with ui.HStack(spacing=ui.Pixel(16)):
                        ui.Spacer()
                        ui.Label("Close window on add", width=0)
                        with ui.VStack(height=ui.Pixel(24), width=0):
                            ui.Spacer()
                            self.__close_on_add_checkbox = ui.CheckBox(identifier="close_library_on_add")
                            self.__close_on_add_checkbox.model.set_value(True)
                            ui.Spacer()
                        ui.Spacer(width=ui.Pixel(24))

    def _on_app_window_size_changed(self, event: Event):
        asyncio.ensure_future(self._deferred_on_app_window_size_changed())

    @omni.usd.handle_exception
    async def _deferred_on_app_window_size_changed(self):
        if self.__window is not None:
            app_window = omni.appwindow.get_default_app_window()
            size = app_window.get_size()
            dpi_scale = ui.Workspace.get_dpi_scale()
            self.__window.width = size[0] * self._SIZE_PERCENT_WINDOW / dpi_scale
            self.__window.height = size[1] * self._SIZE_PERCENT_WINDOW / dpi_scale

    def __add_selected_items(self):
        self.__add_callback_fn([item.url for item in self.__widget.detail_selection])
        if self.__close_on_add_checkbox.model.get_value_as_bool():
            self.show_window(False)

    def show_window(self, visible) -> None:
        if self.__window is None:
            self.__create_ui()
        self._on_app_window_size_changed(None)
        self.__window.visible = visible

    def destroy(self):
        """Release browser resources and the application resize subscription."""
        if self.__widget is not None:
            self.__widget.destroy()
        if self.__window is not None:
            self.__window.destroy()
        self.__subcription_app_window_size_changed = None
        self.__browser_model = None
        self.__close_on_add_checkbox = None
        self.__delegate = None
        self.__widget = None
        self.__window = None
