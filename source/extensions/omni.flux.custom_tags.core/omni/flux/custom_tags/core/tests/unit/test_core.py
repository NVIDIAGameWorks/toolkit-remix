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

__all__ = ["TestCustomTagsCore"]

from unittest.mock import patch

import carb
import omni.kit.commands
import omni.kit.undo
import omni.usd
from omni.flux.custom_tags.core import CustomTagsCore
from omni.flux.custom_tags.core.commands import EditCustomTagMembersCommand
from omni.kit.core.collection import CreateCollection, DeleteCollection
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import wait_stage_loading
from pxr import Sdf, Tf, Usd


_USD_RESERVED_TAG_NAMES = ("includes", "excludes", "expansionRule", "includeRoot", "membershipExpression")


def _apply_tag_edit(core: CustomTagsCore, stage: Usd.Stage, sublayer: Sdf.Layer, edit: str) -> None:
    """Arrange a root-layer tag edit while a sublayer is the active edit target."""
    tag_path = Sdf.Path("/CustomTags.collection:hot")
    prim_path = Sdf.Path("/Member")
    root_layer = stage.GetRootLayer()
    omni.kit.undo.clear_stack()
    with Usd.EditContext(stage, sublayer):
        stage.RemovePrim("/CustomTags")
    with Usd.EditContext(stage, root_layer):
        stage.RemovePrim("/CustomTags")
        stage.DefinePrim(prim_path, "Xform")
        stage.DefinePrim("/Excluded", "Xform")
        if edit != "create":
            prim = stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets([prim_path] if edit != "add" else [])
            collection.CreateExcludesRel().SetTargets([Sdf.Path("/Excluded")])

    if edit == "create":
        core.create_tag("hot")
    elif edit == "rename":
        core.rename_tag(tag_path, "heated")
    elif edit == "delete":
        core.delete_tags([tag_path])
    elif edit == "add":
        core.add_tag_to_prim(prim_path, tag_path)
    else:
        core.remove_tag_from_prim(prim_path, tag_path)


class TestCustomTagsCore(AsyncTestCase):
    # Before running each test
    async def setUp(self):
        self.context = omni.usd.get_context("")
        await self.context.new_stage_async()

        self.stage = self.context.get_stage()
        self.root_layer = self.stage.GetRootLayer()

        self.sublayer = Sdf.Layer.CreateAnonymous()
        self.root_layer.subLayerPaths.append(self.sublayer.identifier)

        self.stage.SetEditTarget(Usd.EditTarget(self.sublayer))

    # After running each test
    async def tearDown(self):
        await wait_stage_loading()
        if self.context.can_close_stage():
            await self.context.close_stage_async()

        self.sublayer = None
        self.root_layer = None
        self.stage = None
        self.context = None

    async def test_get_tag_name_valid_collection_returns_collection_name(self):
        # Arrange
        tag_name = "Test_Tag_01"
        path = Sdf.Path(f"/World/Tags/CustomTags.collection:{tag_name}")

        # Act
        value = CustomTagsCore.get_tag_name(path)

        # Assert
        self.assertEqual(value, tag_name)

    async def test_get_tag_name_invalid_collection_returns_none(self):
        # Arrange
        path = Sdf.Path("/World/Tags/CustomTags/Invalid_Collection_Path")

        # Act
        value = CustomTagsCore.get_tag_name(path)

        # Assert
        self.assertIsNone(value)

    async def test_increment_tag_name_non_existing_name_should_return_unchanged_name(self):
        # Arrange
        for has_existing_tag_names in [True, False]:
            with self.subTest(name=f"has_existing_tag_names_{has_existing_tag_names}"):
                existing_tag_names = ["Test_Tag_01", "Test_Tag_02"] if has_existing_tag_names else []
                expected_name = "Test_Tag"

                # Act
                value = CustomTagsCore.increment_tag_name(expected_name, existing_tag_names)

                # Assert
                self.assertEqual(value, expected_name)

    async def test_increment_tag_name_existing_name_should_return_incremented_name(self):
        # Arrange
        for test_data in [("Test_Tag", "Test_Tag_03"), ("Test_Tag_05", "Test_Tag_06")]:
            input_name, expected_name = test_data
            with self.subTest(name=f"input_name_{input_name}_expected_name_{expected_name}"):
                existing_tag_names = ["Test_Tag", "Test_Tag_01", "Test_Tag_02", "Test_Tag_04", "Test_Tag_05"]

                # Act
                value = CustomTagsCore.increment_tag_name(input_name, existing_tag_names)

                # Assert
                self.assertEqual(value, expected_name)

    async def test_get_unique_tag_path_create_tag_should_return_unique_path(self):
        # Arrange
        core = CustomTagsCore(context_name="")

        for test_data in [("Test_Tag", "Test_Tag_03"), ("Test_Tag_05", "Test_Tag_06")]:
            input_name, expected_name = test_data
            with self.subTest(name=f"input_name_{input_name}_expected_name_{expected_name}"):
                base_path = "/CustomTags.collection:"
                existing_tag_names = [
                    Sdf.Path(f"{base_path}Test_Tag"),
                    Sdf.Path(f"{base_path}Test_Tag_01"),
                    Sdf.Path(f"{base_path}Test_Tag_02"),
                    Sdf.Path(f"{base_path}Test_Tag_04"),
                    Sdf.Path(f"{base_path}Test_Tag_05"),
                ]

                # Act
                value = core.get_unique_tag_path(input_name, existing_tag_paths=existing_tag_names)

                # Assert
                self.assertEqual(value, Sdf.Path(f"{base_path}{expected_name}"))

    async def test_get_unique_tag_path_rename_tag_should_return_unique_path(self):
        # Arrange
        core = CustomTagsCore(context_name="")

        for test_data in [
            ("Test_Tag", Sdf.Path("/RootNode/CustomTags.collection:Original_Tag"), "Test_Tag_03"),
            ("Test_Tag_05", Sdf.Path("/RootNode/CustomTags.collection:Original_Tag_01"), "Test_Tag_06"),
        ]:
            input_name, original_path, expected_name = test_data
            with self.subTest(
                name=f"input_name_{input_name}_original_path_{original_path.name}_expected_name_{expected_name}"
            ):
                base_path = "/CustomTags.collection:"
                expected_base_path = "/RootNode/CustomTags.collection:"
                existing_tag_names = [
                    Sdf.Path(f"{base_path}Test_Tag"),
                    Sdf.Path(f"{base_path}Test_Tag_01"),
                    Sdf.Path(f"{base_path}Test_Tag_02"),
                    Sdf.Path(f"{base_path}Test_Tag_04"),
                    Sdf.Path(f"{base_path}Test_Tag_05"),
                ]

                # Act
                value = core.get_unique_tag_path(
                    input_name, current_tag_path=original_path, existing_tag_paths=existing_tag_names
                )

                # Assert
                self.assertEqual(value, Sdf.Path(f"{expected_base_path}{expected_name}"))

    async def test_get_all_tags_should_return_all_tag_collections(self):
        # Arrange
        base_path = "/CustomTags"
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_03", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim(base_path, "Scope")

            for tag in tags:
                Usd.CollectionAPI.Apply(prim, tag)

        core = CustomTagsCore(context_name="")

        # Act
        value = core.get_all_tags()

        # Assert
        self.assertListEqual(value, [Sdf.Path(f"{base_path}.collection:{tag}") for tag in tags])

    async def test_get_prim_tags_should_return_assigned_tags(self):
        # Arrange
        base_path = "/CustomTags"
        prims = ["/RootNode/meshes/mesh_01", "/RootNode/meshes/mesh_02", "/RootNode/meshes/mesh_03"]
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_03", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            base_prim = self.stage.DefinePrim(base_path, "Scope")

            for prim in prims:
                self.stage.DefinePrim(prim, "Xform")

            collections = [Usd.CollectionAPI.Apply(base_prim, tag) for tag in tags]

            includes_rel = collections[0].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])
            includes_rel.AddTarget(prims[1])
            includes_rel.AddTarget(prims[2])

            includes_rel = collections[1].CreateIncludesRel()
            includes_rel.AddTarget(prims[1])
            includes_rel.AddTarget(prims[2])

            includes_rel = collections[2].CreateIncludesRel()
            includes_rel.AddTarget(prims[2])

            includes_rel = collections[3].CreateIncludesRel()
            includes_rel.AddTarget(prims[2])

        core = CustomTagsCore(context_name="")

        # Act
        tags_0 = core.get_prim_tags(self.stage.GetPrimAtPath(prims[0]))
        tags_1 = core.get_prim_tags(self.stage.GetPrimAtPath(prims[1]))
        tags_2 = core.get_prim_tags(self.stage.GetPrimAtPath(prims[2]))

        # Assert
        self.assertListEqual(tags_0, [Sdf.Path(f"{base_path}.collection:{tags[0]}")])
        self.assertListEqual(
            tags_1, [Sdf.Path(f"{base_path}.collection:{tags[0]}"), Sdf.Path(f"{base_path}.collection:{tags[1]}")]
        )
        self.assertListEqual(
            tags_2,
            [
                Sdf.Path(f"{base_path}.collection:{tags[0]}"),
                Sdf.Path(f"{base_path}.collection:{tags[1]}"),
                Sdf.Path(f"{base_path}.collection:{tags[2]}"),
                Sdf.Path(f"{base_path}.collection:{tags[3]}"),
            ],
        )

    async def test_get_tag_prims_should_return_collection_members(self):
        # Arrange
        base_path = "/CustomTags"
        prims = ["/RootNode/meshes/mesh_01", "/RootNode/meshes/mesh_02", "/RootNode/meshes/mesh_03"]
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_03", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            base_prim = self.stage.DefinePrim(base_path, "Scope")

            for prim in prims:
                self.stage.DefinePrim(prim, "Xform")

            collections = [Usd.CollectionAPI.Apply(base_prim, tag) for tag in tags]

            includes_rel = collections[0].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])
            includes_rel.AddTarget(prims[1])
            includes_rel.AddTarget(prims[2])

            includes_rel = collections[1].CreateIncludesRel()
            includes_rel.AddTarget(prims[1])
            includes_rel.AddTarget(prims[2])

            includes_rel = collections[2].CreateIncludesRel()
            includes_rel.AddTarget(prims[2])

        core = CustomTagsCore(context_name="")

        # Act
        prims_0 = core.get_tag_prims(collections[0].GetCollectionPath())
        prims_1 = core.get_tag_prims(collections[1].GetCollectionPath())
        prims_2 = core.get_tag_prims(collections[2].GetCollectionPath())
        prims_3 = core.get_tag_prims(collections[3].GetCollectionPath())

        # Assert
        self.assertListEqual(prims_0, [Sdf.Path(prims[0]), Sdf.Path(prims[1]), Sdf.Path(prims[2])])
        self.assertListEqual(prims_1, [Sdf.Path(prims[1]), Sdf.Path(prims[2])])
        self.assertListEqual(prims_2, [Sdf.Path(prims[2])])
        self.assertListEqual(prims_3, [])

    async def test_prim_has_tag_should_return_proper_bool_value(self):
        # Arrange
        base_path = "/CustomTags"
        prims = ["/RootNode/meshes/mesh_01", "/render"]
        tags = ["Test_Tag_01", "Test_Tag_02", "Empty_Tag"]

        with Usd.EditContext(self.stage, self.root_layer):
            base_prim = self.stage.DefinePrim(base_path, "Scope")

            for prim in prims:
                self.stage.DefinePrim(prim, "Xform")

            collections = [Usd.CollectionAPI.Apply(base_prim, tag) for tag in tags]

            includes_rel = collections[0].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])
            includes_rel.AddTarget(prims[1])

            includes_rel = collections[1].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])

        core = CustomTagsCore(context_name="")

        for test_data in [
            (prims[0], tags[0], True),
            (prims[0], tags[1], True),
            (prims[0], tags[2], False),
            (prims[1], tags[0], True),
            (prims[1], tags[1], False),
            (prims[1], tags[2], False),
        ]:
            input_prim, input_tag, expected_value = test_data
            with self.subTest(name=f"input_prim_{input_prim}_input_tag_{input_tag}_expected_value_{expected_value}"):
                prim = self.stage.GetPrimAtPath(input_prim)
                tag_path = Sdf.Path(f"{base_path}.collection:{input_tag}")

                # Act
                value = core.prim_has_tag(prim, tag_path)

                # Assert
                self.assertEqual(value, expected_value)

    async def test_create_tag_no_prim_should_create_prim_and_create_tag_collection(self):
        # Arrange
        tag_name = "Test_Tag_01"

        core = CustomTagsCore(context_name="")

        # Act
        core.create_tag(tag_name)

        # Assert
        prim_spec = self.root_layer.GetPrimAtPath("/CustomTags")
        self.assertTrue(bool(prim_spec))

        invalid_prim_spec = self.sublayer.GetPrimAtPath("/CustomTags")
        self.assertFalse(bool(invalid_prim_spec))

        collection = Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{prim_spec.path}.collection:{tag_name}"))
        self.assertTrue(bool(collection))

    async def test_create_tag_existing_tags_should_create_tag_collection_with_unique_name(self):
        # Arrange
        base_path = "/CustomTags"
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim(base_path, "Scope")

            for tag in tags:
                Usd.CollectionAPI.Apply(prim, tag)

        tag_name = "Test_Tag_01"
        expected_tag_name = "Test_Tag_03"

        core = CustomTagsCore(context_name="")

        # Act
        name = core.create_tag(tag_name)

        # Assert
        self.assertEqual(name, expected_tag_name)
        invalid_prim_spec = self.sublayer.GetPrimAtPath("/CustomTags")
        self.assertFalse(bool(invalid_prim_spec))

        collection = Usd.CollectionAPI.GetCollection(
            self.stage, Sdf.Path(f"{base_path}.collection:{expected_tag_name}")
        )
        self.assertTrue(bool(collection))

    async def test_create_tag_no_prim_should_execute_all_commands_in_undo_group(self):
        # Arrange
        tag_name = "Test_Tag_01"

        core = CustomTagsCore(context_name="")
        core.create_tag(tag_name)

        # Act
        omni.kit.undo.undo()

        # Assert
        prim = self.stage.GetPrimAtPath("/CustomTags")
        self.assertFalse(prim.IsValid())

    async def test_rename_tag_should_rename_collection(self):
        # Arrange
        base_path = "/CustomTags"
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim(base_path, "Scope")

            for tag in tags:
                Usd.CollectionAPI.Apply(prim, tag)

        new_tag_name = "Test_Tag_02"
        expected_tag_name = "Test_Tag_03"

        core = CustomTagsCore(context_name="")

        # Act
        core.rename_tag(Sdf.Path(f"{base_path}.collection:{tags[0]}"), new_tag_name)

        # Assert
        invalid_prim_spec = self.sublayer.GetPrimAtPath("/CustomTags")
        self.assertFalse(bool(invalid_prim_spec))

        collection = Usd.CollectionAPI.GetCollection(
            self.stage, Sdf.Path(f"{base_path}.collection:{expected_tag_name}")
        )
        self.assertTrue(bool(collection))

        collection = Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[0]}"))
        self.assertFalse(bool(collection))

    async def test_delete_tags_should_delete_collections(self):
        # Arrange
        base_path = "/CustomTags"
        tags = ["Test_Tag_01", "Test_Tag_02", "Test_Tag_04", "Test_Tag_05"]

        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim(base_path, "Scope")

            for tag in tags:
                Usd.CollectionAPI.Apply(prim, tag)

        delete_target = [Sdf.Path(f"{base_path}.collection:{t}") for t in tags[:2]]
        expected_result = [Sdf.Path(f"{base_path}.collection:{t}") for t in tags[2:]]

        core = CustomTagsCore(context_name="")

        # Act
        core.delete_tags(delete_target)

        # Assert
        invalid_prim_spec = self.sublayer.GetPrimAtPath("/CustomTags")
        self.assertFalse(bool(invalid_prim_spec))

        collections = Usd.CollectionAPI.GetAllCollections(self.stage.GetPrimAtPath(base_path))
        self.assertListEqual([collection.GetCollectionPath() for collection in collections], expected_result)

    async def test_add_tag_to_prim_should_add_prim_to_tag_collection(self):
        # Arrange
        base_path = "/CustomTags"
        prims = ["/RootNode/meshes/mesh_01", "/render"]
        tags = ["Test_Tag_01", "Test_Tag_02", "Empty_Tag"]

        with Usd.EditContext(self.stage, self.root_layer):
            base_prim = self.stage.DefinePrim(base_path, "Scope")

            for prim in prims:
                self.stage.DefinePrim(prim, "Xform")

            _collections = [Usd.CollectionAPI.Apply(base_prim, tag) for tag in tags]

        core = CustomTagsCore(context_name="")

        # Act
        core.add_tag_to_prim(Sdf.Path(prims[0]), Sdf.Path(f"{base_path}.collection:{tags[0]}"))
        core.add_tag_to_prim(Sdf.Path(prims[0]), Sdf.Path(f"{base_path}.collection:{tags[1]}"))
        core.add_tag_to_prim(Sdf.Path(prims[1]), Sdf.Path(f"{base_path}.collection:{tags[1]}"))

        # Assert
        includes_00 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[0]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_00, [Sdf.Path(p) for p in prims[:1]])

        includes_01 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[1]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_01, [Sdf.Path(p) for p in prims])

        includes_02 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[2]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_02, [])

    async def test_remove_tag_from_prim_should_remove_prim_from_tag_collection(self):
        # Arrange
        base_path = "/CustomTags"
        prims = ["/RootNode/meshes/mesh_01", "/render"]
        tags = ["Test_Tag_01", "Test_Tag_02", "Empty_Tag"]

        with Usd.EditContext(self.stage, self.root_layer):
            base_prim = self.stage.DefinePrim(base_path, "Scope")

            for prim in prims:
                self.stage.DefinePrim(prim, "Xform")

            collections = [Usd.CollectionAPI.Apply(base_prim, tag) for tag in tags]

            includes_rel = collections[0].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])

            includes_rel = collections[1].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])
            includes_rel.AddTarget(prims[1])

            includes_rel = collections[2].CreateIncludesRel()
            includes_rel.AddTarget(prims[0])
            includes_rel.AddTarget(prims[1])

        core = CustomTagsCore(context_name="")

        # Act
        core.remove_tag_from_prim(Sdf.Path(prims[0]), Sdf.Path(f"{base_path}.collection:{tags[2]}"))
        core.remove_tag_from_prim(Sdf.Path(prims[1]), Sdf.Path(f"{base_path}.collection:{tags[2]}"))

        # Assert
        includes_00 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[0]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_00, [Sdf.Path(p) for p in prims[:1]])

        includes_01 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[1]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_01, [Sdf.Path(p) for p in prims])

        includes_02 = (
            Usd.CollectionAPI.GetCollection(self.stage, Sdf.Path(f"{base_path}.collection:{tags[2]}"))
            .GetIncludesRel()
            .GetTargets()
        )
        self.assertEqual(includes_02, [])

    async def test_undo_of_each_tag_edit_restores_tags_in_the_root_layer(self):
        """Undo restores tag names and members without authoring the active sublayer."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        prim_path = Sdf.Path("/Member")

        for edit in ["create", "rename", "delete", "add", "remove"]:
            with self.subTest(title=edit):
                # Arrange
                _apply_tag_edit(core, self.stage, self.sublayer, edit)

                # Act
                omni.kit.undo.undo()

                # Assert
                self.assertEqual(core.get_all_tags(), [] if edit == "create" else [tag_path])
                if edit != "create":
                    collection = Usd.CollectionAPI.GetCollection(self.stage, tag_path)
                    self.assertEqual(collection.GetIncludesRel().GetTargets(), [] if edit == "add" else [prim_path])
                    self.assertEqual(collection.GetExcludesRel().GetTargets(), [Sdf.Path("/Excluded")])
                    self.assertEqual(collection.GetExpansionRuleAttr().Get(), "explicitOnly")
                self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_redo_of_each_tag_edit_writes_the_root_layer_again(self):
        """Redo reapplies every tag edit in the root layer while a sublayer is the edit target."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        prim_path = Sdf.Path("/Member")

        for edit in ["create", "rename", "delete", "add", "remove"]:
            with self.subTest(title=edit):
                # Arrange
                _apply_tag_edit(core, self.stage, self.sublayer, edit)
                omni.kit.undo.undo()

                # Act
                omni.kit.undo.redo()

                # Assert
                self.assertTrue(bool(self.root_layer.GetPrimAtPath("/CustomTags")))
                self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))
                if edit == "delete":
                    self.assertEqual(core.get_all_tags(), [])
                    self.assertIsNone(self.root_layer.GetPropertyAtPath("/CustomTags.collection:hot:includes"))
                else:
                    expected_path = Sdf.Path("/CustomTags.collection:heated") if edit == "rename" else tag_path
                    self.assertEqual(core.get_all_tags(), [expected_path])
                    collection = Usd.CollectionAPI.GetCollection(self.stage, expected_path)
                    self.assertEqual(collection.GetExpansionRuleAttr().Get(), "explicitOnly")
                    self.assertEqual(
                        collection.GetIncludesRel().GetTargets(), [] if edit in ("create", "remove") else [prim_path]
                    )
                    self.assertEqual(
                        collection.GetExcludesRel().GetTargets(), [] if edit == "create" else [Sdf.Path("/Excluded")]
                    )
                    if edit == "rename":
                        self.assertIsNone(self.root_layer.GetPropertyAtPath("/CustomTags.collection:hot:includes"))

    async def test_undo_after_redo_of_each_tag_edit_restores_the_original_tags(self):
        """An edit can be undone again after redo without undoing inner commands twice."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        prim_path = Sdf.Path("/Member")

        for edit in ["create", "rename", "delete", "add", "remove"]:
            with self.subTest(title=edit):
                # Arrange
                _apply_tag_edit(core, self.stage, self.sublayer, edit)
                omni.kit.undo.undo()
                omni.kit.undo.redo()

                # Act
                omni.kit.undo.undo()

                # Assert
                self.assertEqual(core.get_all_tags(), [] if edit == "create" else [tag_path])
                if edit != "create":
                    collection = Usd.CollectionAPI.GetCollection(self.stage, tag_path)
                    self.assertEqual(collection.GetIncludesRel().GetTargets(), [] if edit == "add" else [prim_path])
                    self.assertEqual(collection.GetExcludesRel().GetTargets(), [Sdf.Path("/Excluded")])
                    self.assertEqual(collection.GetExpansionRuleAttr().Get(), "explicitOnly")
                self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_create_tag_returns_a_suffixed_name_when_an_old_tag_left_its_properties(self):
        """Names remain unique when an unapplied collection leaves namespaced properties."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            prim.CreateRelationship("collection:hot:includes")
        core = CustomTagsCore(context_name="")

        # Act
        name = core.create_tag("hot")

        # Assert
        self.assertEqual(name, "hot_01")

    async def test_rename_tag_returns_a_suffixed_name_when_an_old_tag_left_its_properties(self):
        """Rename returns a unique name when leftover properties hold the name asked for."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            Usd.CollectionAPI.Apply(prim, "hot")
            prim.CreateRelationship("collection:heated:includes")
        core = CustomTagsCore(context_name="")

        # Act
        name = core.rename_tag("/CustomTags.collection:hot", "heated")

        # Assert
        self.assertEqual(name, "heated_01")

    async def test_get_tag_path_finds_a_tag_by_its_exact_name(self):
        """Tag lookup uses exact case-sensitive names rather than prefixes."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            Usd.CollectionAPI.Apply(prim, "A")
            Usd.CollectionAPI.Apply(prim, "AB")
        core = CustomTagsCore(context_name="")

        for name, expected_path in [("A", Sdf.Path("/CustomTags.collection:A")), ("a", None), ("Missing", None)]:
            with self.subTest(title=name):
                # Act
                path = core.get_tag_path(name)

                # Assert
                self.assertEqual(path, expected_path)

    async def test_get_tag_path_with_no_stage_is_none(self):
        """Tag lookup without an open stage returns no path."""
        # Arrange
        core = CustomTagsCore(context_name="")
        await self.context.close_stage_async()
        core.refresh_stage()

        # Act
        path = core.get_tag_path("A")

        # Assert
        self.assertIsNone(path)

    async def test_membership_edits_with_a_missing_tag_owner_log_failure_without_changing_layers(self):
        """Missing collection owners fail inside Kit without escaping the single-prim membership methods."""
        core = CustomTagsCore(context_name="")
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            Usd.CollectionAPI.Apply(prim, "hot").CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
        self.stage.DefinePrim("/SublayerPrim", "Xform")

        for operation in ("add", "remove"):
            with self.subTest(title=operation):
                # Arrange
                root_before = self.root_layer.ExportToString()
                sublayer_before = self.sublayer.ExportToString()

                with patch.object(carb, "log_error") as log_error:
                    # Act
                    if operation == "add":
                        core.add_tag_to_prim("/Member", "/MissingTags.collection:missing")
                    else:
                        core.remove_tag_from_prim("/Member", "/MissingTags.collection:missing")

                # Assert
                self.assertEqual(self.root_layer.ExportToString(), root_before)
                self.assertEqual(self.sublayer.ExportToString(), sublayer_before)
                self.assertTrue(
                    any(
                        call.args[0].startswith("Failed to execute a command: EditCustomTagsCommand.")
                        for call in log_error.call_args_list
                    )
                )

    async def test_add_tag_to_an_expanding_collection_skips_an_included_descendant(self):
        """Adding an already expanded member leaves explicit targets and undo history unchanged."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        for batch in (False, True):
            with self.subTest(title="batch" if batch else "single prim"):
                # Arrange
                omni.kit.undo.clear_stack()
                with Usd.EditContext(self.stage, self.root_layer):
                    self.stage.RemovePrim("/CustomTags")
                    self.stage.DefinePrim("/A/B", "Xform")
                    prim = self.stage.DefinePrim("/CustomTags", "Scope")
                    collection = Usd.CollectionAPI.Apply(prim, "hot")
                    collection.CreateIncludesRel().SetTargets([Sdf.Path("/A")])
                self.assertEqual(collection.GetExpansionRuleAttr().Get(), "expandPrims")
                self.assertTrue(core.prim_has_tag(self.stage.GetPrimAtPath("/A/B"), tag_path))
                undo_count = len(omni.kit.undo.get_undo_stack())
                sublayer_before = self.sublayer.ExportToString()

                # Act
                if batch:
                    core.add_prims_to_tag(["/A/B"], tag_path)
                else:
                    core.add_tag_to_prim("/A/B", tag_path)

                # Assert
                self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/A")])
                self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
                self.assertEqual(self.sublayer.ExportToString(), sublayer_before)

    async def test_a_batch_on_an_expanding_tag_skips_a_descendant_of_a_prim_it_adds(self):
        """On a tag that expands to descendants, a batch with a prim and its child writes only the prim."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/A/B", "Xform")
            Usd.CollectionAPI.Apply(self.stage.DefinePrim("/CustomTags", "Scope"), "hot")
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")

        # Act
        core.add_prims_to_tag(["/A", "/A/B"], tag_path)

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/A")])
        self.assertTrue(core.prim_has_tag(self.stage.GetPrimAtPath("/A/B"), tag_path))

    async def test_tag_edits_author_what_usd_per_prim_calls_would(self):
        """Adding or removing prims leaves the root layer as USD's IncludePath and RemoveTarget, called per prim, would."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        nested_tag_path = Sdf.Path("/CustomTags.collection:nested")
        a, b, c = Sdf.Path("/A"), Sdf.Path("/B"), Sdf.Path("/A/C")
        for title, includes, excludes, add, prim_paths in [
            ("add an excluded member", {"explicitItems": [a]}, {"explicitItems": [a]}, True, [b, a]),
            ("add past deleted items", {"prependedItems": [b], "deletedItems": [a]}, {}, True, [a, c]),
            ("remove appended items", {"prependedItems": [a], "appendedItems": [b]}, {}, False, [a, b]),
            ("remove legacy added items", {"addedItems": [a, b]}, {}, False, [a, b]),
            ("remove one legacy added item", {"addedItems": [a, b]}, {}, False, [a]),
            ("add within a nested tag", {"prependedItems": [nested_tag_path]}, {"prependedItems": [c]}, True, [c, b]),
        ]:
            with self.subTest(title=title):
                # Arrange
                with Usd.EditContext(self.stage, self.root_layer):
                    self.stage.RemovePrim("/CustomTags")
                    for path in (a, b, c):
                        self.stage.DefinePrim(path, "Xform")
                    prim = self.stage.DefinePrim("/CustomTags", "Scope")
                    Usd.CollectionAPI.Apply(prim, "nested").CreateIncludesRel().SetTargets([a])
                    collection = Usd.CollectionAPI.Apply(prim, "hot")
                    collection.CreateExpansionRuleAttr("explicitOnly")
                    for relationship, items in [
                        (collection.CreateIncludesRel(), includes),
                        (collection.CreateExcludesRel(), excludes),
                    ]:
                        targets = self.root_layer.GetRelationshipAtPath(relationship.GetPath()).targetPathList
                        for name, value in items.items():
                            setattr(targets, name, value)
                layer_before = self.root_layer.ExportToString()
                # What Kit's AddItemToCollection and RemoveItemFromCollection author, one prim at a time.
                membership_query = collection.ComputeMembershipQuery()
                includes_targets = collection.GetIncludesRel().GetTargets()
                with Usd.EditContext(self.stage, self.root_layer):
                    for path in prim_paths:
                        if add and not membership_query.IsPathIncluded(path):
                            collection.IncludePath(path)
                        elif not add and path in includes_targets:
                            collection.CreateIncludesRel().RemoveTarget(path)
                usd_layer = self.root_layer.ExportToString()
                self.root_layer.ImportFromString(layer_before)

                # Act
                (core.add_prims_to_tag if add else core.remove_prims_from_tag)(prim_paths, tag_path)

                # Assert
                self.assertEqual(self.root_layer.ExportToString(), usd_layer)

    async def test_add_tag_with_an_excluded_include_assigns_the_prim(self):
        """Single and batch additions include a prim even when its existing includes target is excluded."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        for batch in (False, True):
            with self.subTest(title="batch" if batch else "single prim"):
                # Arrange
                with Usd.EditContext(self.stage, self.root_layer):
                    self.stage.DefinePrim("/Member", "Xform")
                    self.stage.DefinePrim("/Other", "Xform")
                    prim = self.stage.DefinePrim("/CustomTags", "Scope")
                    collection = Usd.CollectionAPI.Apply(prim, "hot")
                    collection.CreateExpansionRuleAttr("explicitOnly")
                    collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
                    collection.CreateExcludesRel().SetTargets([Sdf.Path("/Member")])

                # Act
                if batch:
                    core.add_prims_to_tag(["/Member", "/Other"], tag_path)
                else:
                    core.add_tag_to_prim("/Member", tag_path)

                # Assert
                self.assertTrue(core.prim_has_tag(self.stage.GetPrimAtPath("/Member"), tag_path))
                self.assertEqual(collection.GetExcludesRel().GetTargets(), [])
                self.assertEqual(core.prim_has_tag(self.stage.GetPrimAtPath("/Other"), tag_path), batch)
                self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_undo_of_a_batch_adding_an_excluded_prim_excludes_it_again(self):
        """Undoing a batch puts back the exclusion it removed, so the prim is again included and excluded."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            self.stage.DefinePrim("/Other", "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
            collection.CreateExcludesRel().SetTargets([Sdf.Path("/Member")])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        core.add_prims_to_tag(["/Member", "/Other"], tag_path)

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertFalse(core.prim_has_tag(self.stage.GetPrimAtPath("/Member"), tag_path))
        self.assertEqual(collection.GetIncludesRel().GetTargets(), [Sdf.Path("/Member")])
        self.assertEqual(collection.GetExcludesRel().GetTargets(), [Sdf.Path("/Member")])

    async def test_a_batch_failing_after_its_excludes_write_restores_both_lists(self):
        """A batch whose includes write fails puts back the exclusion it removed and records no undo step."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            self.stage.DefinePrim("/Other", "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
            collection.CreateExcludesRel().SetTargets([Sdf.Path("/Member")])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        undo_count = len(omni.kit.undo.get_undo_stack())
        root_before = self.root_layer.ExportToString()
        edit_targets = EditCustomTagMembersCommand._edit_targets

        def fail_after_the_includes_write(command, relationship_path, paths, *, add):
            edit_targets(command, relationship_path, paths, add=add)
            if add:
                raise RuntimeError("Cannot finish the edit")

        # Act
        with (
            patch.object(
                EditCustomTagMembersCommand, "_edit_targets", autospec=True, side_effect=fail_after_the_includes_write
            ),
            patch.object(carb, "log_error"),
        ):
            added = core.add_prims_to_tag(["/Member", "/Other"], tag_path)

        # Assert
        self.assertIs(added, False)
        self.assertEqual(self.root_layer.ExportToString(), root_before)
        self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)

    async def test_a_batch_with_a_prim_inside_an_instancing_prototype_changes_nothing(self):
        """USD refuses prototype prims as targets, so a batch holding one fails whole and writes nothing."""
        # Arrange
        core = CustomTagsCore(context_name="")
        tag_path = core.get_tag_path(core.create_tag("hot"))
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Asset/Mesh", "Xform")
            self.stage.DefinePrim("/Other", "Xform")
            instance = self.stage.DefinePrim("/Instance", "Xform")
            instance.GetReferences().AddInternalReference("/Asset")
            instance.SetInstanceable(True)
        prototype_mesh = self.stage.GetPrototypes()[0].GetPath().AppendChild("Mesh")
        layer_before = self.root_layer.ExportToString()

        # Act
        with patch.object(carb, "log_error"):
            added = core.add_prims_to_tag([prototype_mesh, "/Other"], tag_path)

        # Assert
        self.assertIs(added, False)
        self.assertEqual(self.root_layer.ExportToString(), layer_before)

    async def test_undo_of_emptying_a_tag_then_renaming_it_brings_the_members_back(self):
        """Undo restores the members even when the rename in the same step dropped the emptied includes spec."""
        # Arrange
        core = CustomTagsCore(context_name="")
        tag_path = core.get_tag_path(core.create_tag("hot"))
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
        core.add_prims_to_tag(["/Member"], tag_path)
        with omni.kit.undo.group():
            core.remove_prims_from_tag(["/Member"], tag_path)
            core.rename_tag(tag_path, "heated")

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/Member")])

    async def test_remove_prims_from_tag_takes_out_members_another_layer_holds(self):
        """A batch taking out members a weaker layer holds deletes them in the root layer and leaves that layer alone."""
        # Arrange
        prim_paths = [Sdf.Path("/Member"), Sdf.Path("/Second")]
        with Usd.EditContext(self.stage, self.sublayer):
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
                collection.CreateIncludesRel().AddTarget(path)
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        sublayer_before = self.sublayer.ExportToString()

        # Act
        removed = core.remove_prims_from_tag(prim_paths, tag_path)

        # Assert
        self.assertIs(removed, True)
        self.assertEqual(core.get_tag_prims(tag_path), [])
        self.assertEqual(self.sublayer.ExportToString(), sublayer_before)
        omni.kit.undo.undo()
        self.assertEqual(core.get_tag_prims(tag_path), prim_paths)

    async def test_batch_membership_edits_change_the_stage_once(self):
        """A batch adds or takes out all its prims in one stage change, not one change per prim."""
        # Arrange
        core = CustomTagsCore(context_name="")
        tag_path = core.get_tag_path(core.create_tag("hot"))
        prim_paths = [Sdf.Path(f"/Prims/prim_{number:03}") for number in range(200)]
        with Usd.EditContext(self.stage, self.root_layer):
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
        notices = []
        listener = Tf.Notice.Register(Usd.Notice.ObjectsChanged, lambda notice, _: notices.append(notice), self.stage)

        try:
            # Act
            core.add_prims_to_tag(prim_paths, tag_path)
            add_notices, members = len(notices), core.get_tag_prims(tag_path)
            core.remove_prims_from_tag(prim_paths, tag_path)
            remove_notices = len(notices) - add_notices
        finally:
            listener.Revoke()

        # Assert
        self.assertEqual(members, prim_paths)
        self.assertEqual(core.get_tag_prims(tag_path), [])
        self.assertEqual((add_notices, remove_notices), (1, 1))

    async def test_undo_of_grouped_add_tag_calls_preserves_existing_membership(self):
        """Undoing a mixed-selection Apply keeps the tag on prims that already held it."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            self.stage.DefinePrim("/NonMember", "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        with omni.kit.undo.group():
            core.add_tag_to_prim("/Member", tag_path)
            core.add_tag_to_prim("/NonMember", tag_path)

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/Member")])
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_undo_of_grouped_remove_tag_calls_preserves_missing_membership(self):
        """Undoing a mixed-selection removal does not assign the tag to a previous non-member."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            self.stage.DefinePrim("/NonMember", "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        with omni.kit.undo.group():
            core.remove_tag_from_prim("/Member", tag_path)
            core.remove_tag_from_prim("/NonMember", tag_path)

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/Member")])
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_add_prims_to_tag_adds_each_prim_once_in_one_undo_step(self):
        """A batch adds every missing unique prim and records one undo step."""
        # Arrange
        prim_paths = [Sdf.Path(f"/RootNode/meshes/mesh_0{number}") for number in range(1, 4)]
        with Usd.EditContext(self.stage, self.root_layer):
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets(prim_paths[:1])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        undo_count = len(omni.kit.undo.get_undo_stack())

        # Act
        core.add_prims_to_tag([prim_paths[0], str(prim_paths[1]), prim_paths[1], prim_paths[2]], tag_path)

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), prim_paths)
        self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count + 1)
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_undo_add_prims_to_tag_restores_only_the_original_members(self):
        """Undoing a batch add keeps existing members and removes every new member."""
        # Arrange
        prim_paths = [Sdf.Path(f"/RootNode/meshes/mesh_0{number}") for number in range(1, 4)]
        with Usd.EditContext(self.stage, self.root_layer):
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets(prim_paths[:1])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        core.add_prims_to_tag([prim_paths[0], str(prim_paths[1]), prim_paths[1], prim_paths[2]], tag_path)

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), prim_paths[:1])
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_remove_prims_from_tag_skips_prims_not_in_it_in_one_undo_step(self):
        """A batch removes only current members and records one undo step."""
        # Arrange
        prim_paths = [Sdf.Path(f"/RootNode/meshes/mesh_0{number}") for number in range(1, 5)]
        with Usd.EditContext(self.stage, self.root_layer):
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets(prim_paths[:3])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        undo_count = len(omni.kit.undo.get_undo_stack())

        # Act
        core.remove_prims_from_tag([str(prim_paths[1]), prim_paths[1], prim_paths[2], prim_paths[3]], tag_path)

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), prim_paths[:1])
        self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count + 1)
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_undo_remove_prims_from_tag_restores_only_the_original_members(self):
        """Undoing a batch removal restores members without adding requested non-members."""
        # Arrange
        prim_paths = [Sdf.Path(f"/RootNode/meshes/mesh_0{number}") for number in range(1, 5)]
        with Usd.EditContext(self.stage, self.root_layer):
            for path in prim_paths:
                self.stage.DefinePrim(path, "Xform")
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateExpansionRuleAttr("explicitOnly")
            collection.CreateIncludesRel().SetTargets(prim_paths[:3])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        core.remove_prims_from_tag([str(prim_paths[1]), prim_paths[1], prim_paths[2], prim_paths[3]], tag_path)

        # Act
        omni.kit.undo.undo()

        # Assert
        self.assertEqual(core.get_tag_prims(tag_path), prim_paths[:3])
        self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_a_membership_call_that_changes_nothing_records_no_undo_step(self):
        """No-op membership changes and an empty deletion succeed and preserve both history stacks."""
        # Arrange
        with Usd.EditContext(self.stage, self.root_layer):
            prim = self.stage.DefinePrim("/CustomTags", "Scope")
            collection = Usd.CollectionAPI.Apply(prim, "hot")
            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")

        for title in ["add member", "remove non-member", "delete no tags"]:
            with self.subTest(title=title):
                # Arrange
                core.create_tag("Redo_Tag")
                omni.kit.undo.undo()
                undo_count = len(omni.kit.undo.get_undo_stack())
                redo_count = len(omni.kit.undo.get_redo_stack())

                # Act
                if title == "add member":
                    result = core.add_prims_to_tag(["/Member"], tag_path)
                elif title == "remove non-member":
                    result = core.remove_prims_from_tag(["/NonMember"], tag_path)
                else:
                    result = core.delete_tags([])

                # Assert
                self.assertIs(result, True)
                self.assertGreater(redo_count, 0)
                self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
                self.assertEqual(len(omni.kit.undo.get_redo_stack()), redo_count)
                self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/Member")])

    async def test_create_tag_with_a_failed_inner_command_preserves_undo_history(self):
        """A rolled-back create leaves no empty group above the existing undo history."""
        # Arrange
        core = CustomTagsCore(context_name="")
        undo_count = len(omni.kit.undo.get_undo_stack())
        root_before = self.root_layer.ExportToString()
        sublayer_before = self.sublayer.ExportToString()

        with (
            patch.object(CreateCollection, "do", side_effect=RuntimeError("Cannot create collection")),
            patch.object(carb, "log_error"),
        ):
            # Act
            with self.assertRaisesRegex(RuntimeError, "hot.*Kit log"):
                core.create_tag("hot")

        # Assert
        self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
        self.assertEqual(self.root_layer.ExportToString(), root_before)
        self.assertEqual(self.sublayer.ExportToString(), sublayer_before)
        self.assertEqual(core.get_all_tags(), [])

    async def test_tag_edits_with_a_failed_inner_command_preserve_undo_history(self):
        """Failed deletion and membership edits report failure without changing tags or undo history."""
        core = CustomTagsCore(context_name="")
        core.create_tag("hot")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        with Usd.EditContext(self.stage, self.root_layer):
            self.stage.DefinePrim("/Member", "Xform")
            self.stage.DefinePrim("/NewMember", "Xform")
        core.add_prims_to_tag(["/Member"], tag_path)
        undo_count = len(omni.kit.undo.get_undo_stack())
        root_before = self.root_layer.ExportToString()
        sublayer_before = self.sublayer.ExportToString()

        for title, command, edit, arguments in [
            ("delete", DeleteCollection, core.delete_tags, ([tag_path],)),
            ("add", EditCustomTagMembersCommand, core.add_prims_to_tag, (["/NewMember"], tag_path)),
            ("remove", EditCustomTagMembersCommand, core.remove_prims_from_tag, (["/Member"], tag_path)),
        ]:
            with self.subTest(title=title):
                # Arrange
                with (
                    patch.object(command, "do", side_effect=RuntimeError("Cannot edit collection")),
                    patch.object(carb, "log_error"),
                ):
                    # Act
                    result = edit(*arguments)

                # Assert
                self.assertIs(result, False)
                self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
                self.assertEqual(self.root_layer.ExportToString(), root_before)
                self.assertEqual(self.sublayer.ExportToString(), sublayer_before)

    async def test_delete_tags_with_a_failed_inner_command_preserves_tags_and_members(self):
        """A failed deletion restores every finished collection edit and its members."""
        core = CustomTagsCore(context_name="")
        tag_paths = [Sdf.Path("/CustomTags.collection:a"), Sdf.Path("/CustomTags.collection:c")]

        for title, paths_to_delete in [
            ("last command fails", [tag_paths[0], "/CustomTags"]),
            ("middle command fails", [tag_paths[0], "/CustomTags", tag_paths[1]]),
        ]:
            with self.subTest(title=title):
                # Arrange
                with Usd.EditContext(self.stage, self.root_layer):
                    self.stage.RemovePrim("/CustomTags")
                    prim = self.stage.DefinePrim("/CustomTags", "Scope")
                    for name, member in [("a", "/MemberA"), ("c", "/MemberC")]:
                        self.stage.DefinePrim(member, "Xform")
                        collection = Usd.CollectionAPI.Apply(prim, name)
                        collection.CreateIncludesRel().SetTargets([Sdf.Path(member)])
                        collection.CreateExpansionRuleAttr("explicitOnly")
                omni.kit.commands.set_logging_enabled(False)

                try:
                    # Act
                    result = core.delete_tags(paths_to_delete)
                finally:
                    omni.kit.commands.set_logging_enabled(True)

                # Assert
                self.assertIs(result, False)
                self.assertCountEqual(core.get_all_tags(), tag_paths)
                self.assertEqual(core.get_tag_prims(tag_paths[0]), [Sdf.Path("/MemberA")])
                self.assertEqual(core.get_tag_prims(tag_paths[1]), [Sdf.Path("/MemberC")])
                self.assertEqual(
                    Usd.CollectionAPI.GetCollection(self.stage, tag_paths[0]).GetExpansionRuleAttr().Get(),
                    "explicitOnly",
                )
                includes = self.root_layer.GetPropertyAtPath("/CustomTags.collection:a:includes")
                self.assertEqual(list(includes.targetPathList.GetAddedOrExplicitItems()), [Sdf.Path("/MemberA")])
                self.assertFalse(bool(self.sublayer.GetPrimAtPath("/CustomTags")))

    async def test_create_tag_accepts_a_utf8_name(self):
        """USD names can hold non-ASCII letters, so a tag can be named in any language, as the tag window allows."""
        # Arrange
        core = CustomTagsCore(context_name="")

        # Act
        name = core.create_tag("Bâtiment")

        # Assert
        self.assertEqual(name, "Bâtiment")
        self.assertEqual(core.get_tag_path("Bâtiment"), Sdf.Path("/CustomTags.collection:Bâtiment"))

    async def test_create_tag_with_a_reserved_name_leaves_the_stage_and_undo_history_unchanged(self):
        """USD collection property names are refused before creating or editing the tags scope."""
        core = CustomTagsCore(context_name="")
        for has_existing_tag in (False, True):
            for name in _USD_RESERVED_TAG_NAMES:
                with self.subTest(title=f"{name}, existing tag={has_existing_tag}"):
                    # Arrange
                    with Usd.EditContext(self.stage, self.root_layer):
                        self.stage.RemovePrim("/CustomTags")
                        if has_existing_tag:
                            prim = self.stage.DefinePrim("/CustomTags", "Scope")
                            collection = Usd.CollectionAPI.Apply(prim, "hot")
                            collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
                    layer_before = self.root_layer.ExportToString()
                    undo_count = len(omni.kit.undo.get_undo_stack())

                    # Act
                    with self.assertRaisesRegex(ValueError, rf"{name}.*USD collections reserve"):
                        core.create_tag(name)

                    # Assert
                    self.assertEqual(self.root_layer.ExportToString(), layer_before)
                    self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
                    if has_existing_tag:
                        self.assertEqual(core.get_all_tags(), [Sdf.Path("/CustomTags.collection:hot")])
                        self.assertEqual(
                            core.get_tag_prims(Sdf.Path("/CustomTags.collection:hot")), [Sdf.Path("/Member")]
                        )
                    else:
                        self.assertFalse(self.stage.GetPrimAtPath("/CustomTags").IsValid())
                        self.assertIsNone(self.root_layer.GetPrimAtPath("/CustomTags"))

    async def test_rename_tag_to_a_reserved_name_leaves_the_tag_members_and_undo_history_unchanged(self):
        """Renaming cannot replace a readable tag with a reserved collection property name."""
        core = CustomTagsCore(context_name="")
        tag_path = Sdf.Path("/CustomTags.collection:hot")
        for name in _USD_RESERVED_TAG_NAMES:
            with self.subTest(title=name):
                # Arrange
                with Usd.EditContext(self.stage, self.root_layer):
                    self.stage.RemovePrim("/CustomTags")
                    self.stage.DefinePrim("/Member", "Xform")
                    prim = self.stage.DefinePrim("/CustomTags", "Scope")
                    collection = Usd.CollectionAPI.Apply(prim, "hot")
                    collection.CreateIncludesRel().SetTargets([Sdf.Path("/Member")])
                    collection.CreateExpansionRuleAttr("explicitOnly")
                layer_before = self.root_layer.ExportToString()
                undo_count = len(omni.kit.undo.get_undo_stack())

                # Act
                with self.assertRaisesRegex(ValueError, rf"{name}.*USD collections reserve"):
                    core.rename_tag(tag_path, name)

                # Assert
                self.assertEqual(self.root_layer.ExportToString(), layer_before)
                self.assertEqual(len(omni.kit.undo.get_undo_stack()), undo_count)
                self.assertEqual(core.get_all_tags(), [tag_path])
                self.assertEqual(core.get_tag_prims(tag_path), [Sdf.Path("/Member")])
                self.assertTrue(core.prim_has_tag(self.stage.GetPrimAtPath("/Member"), tag_path))

    async def test_rename_tag_with_a_missing_collection_raises_and_leaves_the_stage_unchanged(self):
        """A failed Kit rename reports the missing tag without changing either layer."""
        # Arrange
        core = CustomTagsCore(context_name="")
        core.create_tag("hot")
        root_before = self.root_layer.ExportToString()
        sublayer_before = self.sublayer.ExportToString()
        omni.kit.commands.set_logging_enabled(False)

        try:
            # Act
            with self.assertRaisesRegex(RuntimeError, "missing.*Kit log"):
                core.rename_tag("/MissingTags.collection:missing", "heated")
        finally:
            omni.kit.commands.set_logging_enabled(True)

        # Assert
        self.assertEqual(self.root_layer.ExportToString(), root_before)
        self.assertEqual(self.sublayer.ExportToString(), sublayer_before)
        self.assertEqual(core.get_all_tags(), [Sdf.Path("/CustomTags.collection:hot")])
