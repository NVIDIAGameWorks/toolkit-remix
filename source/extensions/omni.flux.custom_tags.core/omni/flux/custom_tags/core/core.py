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

__all__ = ["CustomTagsCore"]

import re
from contextlib import nullcontext
from typing import Any

import omni.kit.commands
import omni.kit.undo
import omni.usd
from omni.flux.utils.common import reset_default_attrs as _reset_default_attrs
from pxr import Sdf, Tf, Usd

from .commands import EDIT_CUSTOM_TAG_MEMBERS_COMMAND, EDIT_CUSTOM_TAGS_COMMAND
from .tag_command_spec import TagCommandSpec


class CustomTagsCore:
    def __init__(self, context_name: str = ""):
        self._default_attrs = {
            "_context_name": None,
            "_stage": None,
        }
        for attr, value in self._default_attrs.items():
            setattr(self, attr, value)

        self._context_name = context_name
        self._stage = omni.usd.get_context(self._context_name).get_stage()

    @staticmethod
    def validate_tag_name(tag_name: str) -> None:
        """Refuse a name that is empty, is not a USD identifier, or that USD collections reserve.

        Raises:
            ValueError: If the name cannot name a tag; the message suggests a usable name where there is one.
        """
        if not tag_name:
            raise ValueError("A tag name cannot be empty.")
        # Sdf, unlike Tf, accepts UTF-8 identifiers, as the tag window's name field does.
        if not Sdf.Path.IsValidIdentifier(tag_name):
            suggested_name = Tf.MakeValidIdentifier(f"_{tag_name}" if tag_name[0].isdigit() else tag_name)
            raise ValueError(
                f"Tag name '{tag_name}' is not a valid USD identifier. Use letters, digits and underscores only, "
                f"starting with a letter or underscore — for example '{suggested_name}'."
            )
        if Usd.CollectionAPI.IsSchemaPropertyBaseName(tag_name):
            raise ValueError(
                f"Tag name '{tag_name}' is not allowed because USD collections reserve it. "
                f"Use a different name — for example '{tag_name}_tag'."
            )

    @staticmethod
    def get_tag_name(tag_path: Sdf.Path) -> str | None:
        """
        Get the tag name from the Prim Path

        Args:
            tag_path: The prim path to the tag (USD Collection)

        Returns:
            The tag name if one is found, None otherwise
        """
        tag_name = Sdf.Path.StripNamespace(tag_path.name)
        return tag_name if tag_name != tag_path.name else None

    @staticmethod
    def increment_tag_name(new_tag_name: str, existing_tag_names: list[str]) -> str:
        """
        Increment the tag name to a unique name if required, otherwise return the same tag name.

        Incremented tag names will have the format: `tag_name_01` where `_01` is the incremented suffix.

        Args:
            new_tag_name: The desired tag name for the new collection
            existing_tag_names: A list of existing tag names

        Returns:
            A unique tag name
        """
        while new_tag_name in existing_tag_names:
            match = re.search(r"(.*?)(?:_(\d+))?$", new_tag_name)
            prefix, number = match.groups()

            if number is None:
                new_tag_name = f"{prefix}_01"
            else:
                incremented_number = int(number) + 1
                new_tag_name = f"{prefix}_{incremented_number:02}"

        return new_tag_name

    def get_unique_tag_path(
        self,
        new_tag_name: str,
        current_tag_path: Sdf.Path | None = None,
        existing_tag_paths: list[Sdf.Path] | None = None,
    ) -> Sdf.Path:
        """
        Get a unique tag path based on a tag name.

        Can also be used to get a renamed tag's path.

        Will ensure that the returned path is unused if the `existing_tag_paths` argument is provided.

        Args:
            new_tag_name: The new tag's desired name
            current_tag_path: The full Prim Path to the tag to be renamed
            existing_tag_paths: The list of existing tags to compare against when incrementing the new tag's name

        Returns:
             A unique Prim Path for the new tag
        """
        if existing_tag_paths:
            new_tag_name = self.increment_tag_name(
                new_tag_name, [self.get_tag_name(tag_path) for tag_path in existing_tag_paths]
            )

        if current_tag_path:
            return current_tag_path.ReplaceName(
                current_tag_path.name.replace(self.get_tag_name(current_tag_path), new_tag_name)
            )

        return self._get_tags_base_path().AppendProperty(f"collection:{new_tag_name}")

    def refresh_stage(self):
        """Re-fetch the stage from the USD context. Call this before querying tags when the stage
        may have been opened after this core instance was created."""
        context = omni.usd.get_context(self._context_name)
        self._stage = context.get_stage() if context else None

    def get_all_tags(self) -> list[Sdf.Path]:
        """
        Get all available tags in the current stage

        Returns:
            A list of Prim Paths for the existing Tags (USD Collections)
        """
        if not self._stage:
            return []

        tags_prim = self._stage.GetPrimAtPath(self._get_tags_base_path())
        if not tags_prim.IsValid():
            return []
        return [
            p for collection in Usd.CollectionAPI.GetAllCollections(tags_prim) if (p := collection.GetCollectionPath())
        ]

    def get_tag_path(self, tag_name: str) -> Sdf.Path | None:
        """Find a tag by its exact name on the current stage.

        Args:
            tag_name: The case-sensitive tag name to find.

        Returns:
            The collection path, or None when the tag or stage does not exist.
        """
        return next((path for path in self.get_all_tags() if self.get_tag_name(path) == tag_name), None)

    def get_prim_tags(self, prim: Usd.Prim | Sdf.Path | str) -> list[Sdf.Path]:
        """
        Get all the tags assigned to a given prim

        Args:
            prim: The prim or its path on this core's stage to get tags for.

        Returns:
            A list of Prim Paths for the tags (USD Collections) assigned to the prim
        """
        item_tags = []

        if not self._stage:
            return item_tags

        if isinstance(prim, (Sdf.Path, str)):
            prim = self._stage.GetPrimAtPath(prim)

        for tag_path in self.get_all_tags():
            if not self.prim_has_tag(prim, tag_path):
                continue
            item_tags.append(tag_path)

        return item_tags

    def get_tag_prims(self, tag_path: Sdf.Path) -> list[Sdf.Path]:
        """
        Get all the prims assigned to a given tag

        Args:
            tag_path: The prim path to the tag (USD Collection)

        Returns:
            A list of prim paths for the prims assigned to the tag
        """
        return Usd.CollectionAPI.GetCollection(self._stage, tag_path).GetIncludesRel().GetTargets()

    def prim_has_tag(self, prim: Usd.Prim, tag_path: Sdf.Path) -> bool:
        """
        A utility function to check if a prim was assigned a given tag

        Args:
            prim: The prim to evaluate
            tag_path: The Prim Path to the tag to evaluate

        Returns:
            True if the prim is assigned the given tag, False otherwise
        """
        if not prim or not tag_path or tag_path.isEmpty:
            return False
        return (
            Usd.CollectionAPI.GetCollection(self._stage, tag_path)
            .ComputeMembershipQuery()
            .IsPathIncluded(prim.GetPath())
        )

    def prim_has_any_tag(self, prim: Usd.Prim, tag_paths: list[Sdf.Path]) -> bool:
        """
        Return True if *prim* belongs to any of the given tag collections (OR logic).

        Args:
            prim: The prim to evaluate
            tag_paths: The tag collection paths to check membership against

        Returns:
            True if the prim is a member of at least one of the given collections, False otherwise
        """
        return any(self.prim_has_tag(prim, tag_path) for tag_path in tag_paths)

    def create_tag(self, tag_name: str, use_undo_group: bool = True) -> str:
        """Create a tag with explicit membership in the current stage's root layer.

        Args:
            tag_name: The desired name of the tag.
            use_undo_group: Whether to group the edit when the caller has not already done so.

        Returns:
            The created name, including any suffix needed to avoid existing collection properties.

        Raises:
            ValueError: If the name is empty, is not a USD identifier, or USD collections reserve it.
            RuntimeError: If Kit cannot create the tag; the Kit log contains the cause.
        """
        self.validate_tag_name(tag_name)
        path = str(self._get_tags_base_path())
        tag_commands = []
        if not self._stage.GetPrimAtPath(path).IsValid():
            tag_commands.append(
                TagCommandSpec(
                    "CreatePrimCommand",
                    {
                        "prim_path": path,
                        "prim_type": "Scope",
                        "select_new_prim": False,
                        "context_name": self._context_name,
                    },
                )
            )
        tag_commands.append(
            TagCommandSpec(
                "CreateCollection",
                {"prim_path": path, "collection_name": tag_name, "usd_context_name": self._context_name},
            )
        )
        with omni.kit.undo.group(remove_if_empty=True) if use_undo_group else nullcontext():
            results = self._execute_tag_commands(tag_commands)
        created_name = self.get_tag_name(results[-1]) if results is not None else None
        if created_name is None:
            raise RuntimeError(f"Could not create tag '{tag_name}'. See the Kit log for the cause.")
        return created_name

    def rename_tag(self, tag_path: Sdf.Path | str, new_tag_name: str) -> str:
        """Rename a tag in the current stage's root layer.

        Other layers retain their collection properties. If they still occupy the old name, Kit's undo can drop the
        renamed tag without restoring the original tag.

        Args:
            tag_path: The existing tag's collection path.
            new_tag_name: The desired name of the tag.

        Returns:
            The new name, including any suffix needed to avoid existing collection properties.

        Raises:
            ValueError: If the name is empty, is not a USD identifier, or USD collections reserve it.
            RuntimeError: If Kit cannot rename the tag; the Kit log contains the cause.
        """
        self.validate_tag_name(new_tag_name)
        results = self._execute_tag_commands(
            [
                TagCommandSpec(
                    "RenameCollection",
                    {
                        "old_collection_path": str(tag_path),
                        "new_collection_name": new_tag_name,
                        "usd_context_name": self._context_name,
                    },
                )
            ],
        )
        renamed_name = self.get_tag_name(Sdf.Path(results[0])) if results is not None else None
        if renamed_name is None:
            raise RuntimeError(f"Could not rename tag '{tag_path}' to '{new_tag_name}'. See the Kit log for the cause.")
        return renamed_name

    def delete_tags(self, tag_paths: list[Sdf.Path | str], use_undo_group: bool = True) -> bool:
        """Delete tags from the current stage's root layer.

        Other layers retain their collection opinions, so a stronger layer can keep a tag visible. Kit's undo can
        restore a numbered name when properties under the original name remain.

        Args:
            tag_paths: Collection paths of the tags to delete.
            use_undo_group: Whether to group the edit when the caller has not already done so.

        Returns:
            True if the edit succeeded or no tags needed deleting; False if Kit's command failed.
        """
        if not tag_paths:
            return True
        with omni.kit.undo.group(remove_if_empty=True) if use_undo_group else nullcontext():
            results = self._execute_tag_commands(
                [
                    TagCommandSpec(
                        "DeleteCollection", {"collection_path": str(tag_path), "usd_context_name": self._context_name}
                    )
                    for tag_path in tag_paths
                ],
            )
        return results is not None

    def add_tag_to_prim(self, prim_path: Sdf.Path | str, tag_path: Sdf.Path | str) -> None:
        """Assign a tag to a prim in the current stage's root layer.

        Args:
            prim_path: The prim to assign the tag to.
            tag_path: The tag's collection path.
        """
        self.add_prims_to_tag([prim_path], tag_path)

    def remove_tag_from_prim(self, prim_path: Sdf.Path | str, tag_path: Sdf.Path | str) -> None:
        """Unassign a tag from a prim in the current stage's root layer.

        Args:
            prim_path: The prim to unassign the tag from.
            tag_path: The tag's collection path.
        """
        self.remove_prims_from_tag([prim_path], tag_path)

    def add_prims_to_tag(self, prim_paths: list[Sdf.Path | str], tag_path: Sdf.Path | str) -> bool:
        """Add missing prims to a tag in one undoable root-layer edit.

        Undo restores which prims are members.

        Args:
            prim_paths: Prim paths to add, ignoring duplicates and existing members.
            tag_path: The tag's collection path.

        Returns:
            True if the edit succeeded or no prims needed adding; False if Kit's command failed.
        """
        tag_commands = self._get_membership_commands(prim_paths, tag_path, add=True)
        if not tag_commands:
            return True
        return self._execute_tag_commands(tag_commands) is not None

    def remove_prims_from_tag(self, prim_paths: list[Sdf.Path | str], tag_path: Sdf.Path | str) -> bool:
        """Remove member prims from a tag in one undoable root-layer edit.

        Args:
            prim_paths: Prim paths to remove, ignoring duplicates and non-members.
            tag_path: The tag's collection path.

        Returns:
            True if the edit succeeded or no prims needed removing; False if Kit's command failed.
        """
        tag_commands = self._get_membership_commands(prim_paths, tag_path, add=False)
        if not tag_commands:
            return True
        return self._execute_tag_commands(tag_commands) is not None

    def _get_membership_commands(
        self, prim_paths: list[Sdf.Path | str], tag_path: Sdf.Path | str, *, add: bool
    ) -> list[TagCommandSpec]:
        """Build the edit adding effective non-members or removing explicit includes targets, ignoring duplicates.

        On an `explicitOnly` tag of prims, every tag this core creates, `EditCustomTagMembersCommand` writes the target
        list once per call instead of once per prim. Tags that expand to descendants or include other collections keep
        Kit's per-prim collection commands, because one write cannot reproduce USD's per-prim rules for them. Missing
        collection owners fail inside Kit's command execution rather than during membership lookup.
        """
        unique_prim_paths = dict.fromkeys(Sdf.Path(path) for path in prim_paths)
        collection = Usd.CollectionAPI.GetCollection(self._stage, Sdf.Path(tag_path))
        explicit_only = False
        if not collection.GetPrim().IsValid():
            paths_to_change = list(unique_prim_paths)
        else:
            explicit_only = collection.GetExpansionRuleAttr().Get() == Usd.Tokens.explicitOnly
            if add:
                membership_query = collection.ComputeMembershipQuery()
                paths_to_change = [path for path in unique_prim_paths if not membership_query.IsPathIncluded(path)]
            else:
                current_prims = set(collection.GetIncludesRel().GetTargets())
                paths_to_change = [path for path in unique_prim_paths if path in current_prims]
        if (
            paths_to_change
            and explicit_only
            and not any(
                target.IsPropertyPath()
                for target in collection.GetIncludesRel().GetTargets() + collection.GetExcludesRel().GetTargets()
            )
        ):
            return [
                TagCommandSpec(
                    EDIT_CUSTOM_TAG_MEMBERS_COMMAND,
                    {
                        "collection_path": str(tag_path),
                        "prim_paths": [str(path) for path in paths_to_change],
                        "add": add,
                        "usd_context_name": self._context_name,
                    },
                )
            ]
        command_name, path_argument = (
            ("AddItemToCollection", "path_to_add") if add else ("RemoveItemFromCollection", "prim_or_prop_path")
        )
        return [
            TagCommandSpec(
                command_name,
                {
                    path_argument: str(prim_path),
                    "collection_path": str(tag_path),
                    "usd_context_name": self._context_name,
                },
            )
            for prim_path in paths_to_change
        ]

    def _execute_tag_commands(self, tag_commands: list[TagCommandSpec]) -> list[Any] | None:
        """Return the inner results, or None after Kit logs and undoes a failed edit."""
        success, results = omni.kit.commands.execute(
            EDIT_CUSTOM_TAGS_COMMAND, commands=tag_commands, context_name=self._context_name
        )
        return results if success else None

    def _get_tags_base_path(self) -> Sdf.Path:
        """
        Get the Prim Path to the tag's Prim

        Returns:
            A Path to the Prim holding all the tags (USD Collections)
        """
        suffix = "/CustomTags"

        if not self._stage:
            return Sdf.Path(suffix)

        return Sdf.Path(
            f"{str(self._stage.GetDefaultPrim().GetPath()) if self._stage.HasDefaultPrim() else ''}{suffix}"
        )

    def destroy(self):
        _reset_default_attrs(self)
