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

import omni.kit.undo
import omni.usd
from omni.flux.prim_name.core.core import PrimNameCore
from omni.flux.utils.common.interactive_usd_notices import defer_usd_notices
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd

__all__ = ["TestPrimNameCoreStage"]

_NICKNAME_ATTRIBUTE = "nickname"
_INSTANCE_PATH = Sdf.Path("/World/Door")
_SOURCE_PATH = Sdf.Path("/SourceDoor")
_SOURCE_NICKNAME_PATH = _SOURCE_PATH.AppendProperty(_NICKNAME_ATTRIBUTE)
_WEAKER_NICKNAME = "Asset Door"


class TestPrimNameCoreStage(AsyncTestCase):
    """Test nickname edits and notifications on stages that Kit owns."""

    async def setUp(self):
        """Open a fixture stage in the default Kit USD context."""
        self._context = omni.usd.get_context()
        self.assertIsNone(self._context.get_stage())
        self.addCleanup(self._close_stage)
        opened, error = await self._context.new_stage_async()
        self.assertTrue(opened, error)
        self._core = PrimNameCore(context_name=self._context.get_name())
        self.addCleanup(self._core.destroy)

    async def test_clear_instance_nickname_masks_weaker_source_opinion_until_undo(self):
        """Clear the nickname on the source and restore the weaker value with Undo."""
        # The instance gets its nickname from the source, which has no root opinion yet.
        instance = self._create_layered_instance()
        root_layer = instance.GetStage().GetRootLayer()
        nickname = instance.GetAttribute(_NICKNAME_ATTRIBUTE)
        self.assertIsNone(root_layer.GetAttributeAtPath(_SOURCE_NICKNAME_PATH))
        self.assertEqual(nickname.Get(), _WEAKER_NICKNAME)

        # Clear the nickname through the instance path. Only the source gets an empty root opinion.
        self.assertTrue(self._core.clear_nickname(_INSTANCE_PATH))
        self.assertEqual(root_layer.GetAttributeAtPath(_SOURCE_NICKNAME_PATH).default, "")
        self.assertIsNone(root_layer.GetAttributeAtPath(nickname.GetPath()))
        self.assertEqual(nickname.Get(), "")

        # Undo removes the new root opinion so the weaker nickname shows again.
        self.assertTrue(omni.kit.undo.undo())
        self.assertIsNone(root_layer.GetAttributeAtPath(_SOURCE_NICKNAME_PATH))
        self.assertEqual(nickname.Get(), _WEAKER_NICKNAME)

    async def test_set_instance_nickname_replaces_existing_root_opinion(self):
        """Replace a root opinion through the instance path and restore it with Undo."""
        # Start with a root opinion that hides the weaker nickname.
        instance = self._create_layered_instance()
        stage = instance.GetStage()
        root_layer = stage.GetRootLayer()
        original = "Original Door"
        with Usd.EditContext(stage, root_layer):
            stage.GetAttributeAtPath(_SOURCE_NICKNAME_PATH).Set(original)
        self.assertEqual(instance.GetAttribute(_NICKNAME_ATTRIBUTE).Get(), original)

        # Set a new nickname through the instance path. The root opinion and instance value both change.
        replacement = "New Door"
        self.assertTrue(self._core.set_nickname(_INSTANCE_PATH, replacement))
        self.assertEqual(root_layer.GetAttributeAtPath(_SOURCE_NICKNAME_PATH).default, replacement)
        self.assertEqual(instance.GetAttribute(_NICKNAME_ATTRIBUTE).Get(), replacement)

        # Undo restores the original root opinion, not the weaker value.
        self.assertTrue(omni.kit.undo.undo())
        self.assertEqual(root_layer.GetAttributeAtPath(_SOURCE_NICKNAME_PATH).default, original)
        self.assertEqual(instance.GetAttribute(_NICKNAME_ATTRIBUTE).Get(), original)

    async def test_stage_replacement_refreshes_existing_subscriber_and_delivers_new_nickname(self):
        """Keep one subscriber across stage close, stage open, and a nickname edit."""
        # Keep one subscription while Kit replaces the stage.
        updates = []
        self._subscription = self._core.subscribe_prim_name_changed(lambda paths, edit: updates.append((paths, edit)))
        self.addCleanup(delattr, self, "_subscription")
        refresh = (None, False)

        # Close the old stage. The subscriber receives one refresh.
        closed, error = await self._context.close_stage_async()
        self.assertTrue(closed, error)
        self.assertEqual(updates, [refresh])

        # Open the replacement stage. The same subscriber receives one more refresh.
        opened, error = await self._context.new_stage_async()
        self.assertTrue(opened, error)
        self.assertEqual(updates, [refresh, refresh])

        # Author a nickname in USD. The notice service sends one update when the edit scope ends.
        stage = self._context.get_stage()
        prim = stage.DefinePrim(_INSTANCE_PATH, "Xform")
        with defer_usd_notices(stage):
            nickname = prim.CreateAttribute(_NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String, custom=True)
            self.assertTrue(nickname.Set("Replacement Door"))
            self.assertEqual(updates, [refresh, refresh])
        self.assertEqual(updates, [refresh, refresh, refresh])
        self.assertEqual(self._core.get_nickname(_INSTANCE_PATH), "Replacement Door")

    def _close_stage(self):
        """Close the fixture stage if it is still open."""
        if self._context.get_stage():
            self.assertTrue(self._context.close_stage())

    def _create_layered_instance(self) -> Usd.Prim:
        """Create an instance whose source has a nickname in a weaker layer."""
        stage = self._context.get_stage()
        weaker_layer = Sdf.Layer.CreateAnonymous("Asset.usda")
        with Sdf.ChangeBlock():
            source = Sdf.CreatePrimInLayer(weaker_layer, _SOURCE_PATH)
            source.specifier = Sdf.SpecifierDef
            source.typeName = "Xform"
            nickname = Sdf.AttributeSpec(source, _NICKNAME_ATTRIBUTE, Sdf.ValueTypeNames.String, declaresCustom=True)
            nickname.default = _WEAKER_NICKNAME
        stage.GetRootLayer().subLayerPaths.append(weaker_layer.identifier)
        instance = stage.DefinePrim(_INSTANCE_PATH, "Xform")
        instance.GetReferences().AddInternalReference(_SOURCE_PATH)
        instance.SetInstanceable(True)
        self.assertTrue(instance.IsInstance())
        return instance
