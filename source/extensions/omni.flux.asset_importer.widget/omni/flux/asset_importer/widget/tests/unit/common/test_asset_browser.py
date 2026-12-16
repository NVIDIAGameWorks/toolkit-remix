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

import json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit

import omni.kit.test
from omni.flux.asset_importer.widget.common import asset_browser
from omni.kit.app import get_app
from omni.kit.browser.asset.model import AssetBrowserModel as KitAssetBrowserModel
from omni.kit.browser.core import CategoryItem, DetailItem

__all__ = ["TestAssetBrowserUnit"]


class TestAssetBrowserUnit(omni.kit.test.AsyncTestCase):
    """Check static exclusion URL matching without constructing live UI."""

    async def test_canonical_asset_url_equivalent_and_custom_urls_match_only_known_host(self):
        """Recognize URL encoding and protocol variants without filtering custom collections."""
        extension = Path(get_app().get_extension_manager().get_extension_path_by_module(__name__))
        exclusions = frozenset(
            json.loads((extension / "data" / "asset_library_exclusions.json").read_text(encoding="utf-8"))
        )
        excluded_url = min(exclusions)
        parts = urlsplit(excluded_url)
        encoded_path = f"/%{ord(parts.path[1]):02X}{parts.path[2:]}"
        for url, expected_excluded in (
            (excluded_url, True),
            (urlunsplit(("http", parts.netloc.upper(), encoded_path, "", "")), True),
            (urlunsplit(("https", "custom-library.invalid", parts.path, "", "")), False),
            (excluded_url.rsplit("/", maxsplit=1)[0] + "/available.usda", False),
            (parts.path, False),
        ):
            with self.subTest(url=url):
                # Arrange
                known_urls = exclusions

                # Act
                excluded = asset_browser._canonical_asset_url(url) in known_urls

                # Assert
                self.assertEqual(excluded, expected_excluded)

    async def test_get_detail_items_with_excluded_asset_omits_it_from_selection_model(self):
        """Keep excluded items out of the list used for range selection."""
        # Arrange
        root = (
            "http://omniverse-content-production.s3-us-west-2.amazonaws.com/"
            "RTXRemix/OVAssets/Assets/ArchVis/Industrial/Racks"
        )
        available = DetailItem("RackSmall_A1", f"{root}/RackSmall_A1.usd")
        excluded = DetailItem("RackSmall_A8", f"{root}/RackSmall_A8.usd")
        category = CategoryItem("Racks", 2)
        model = asset_browser.AssetBrowserModel()
        self.addCleanup(model.destroy)

        with patch.object(KitAssetBrowserModel, "get_detail_items", return_value=[available, excluded]):
            # Act
            items = model.get_detail_items(category)

        # Assert
        self.assertEqual(items, [available])
