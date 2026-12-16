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

__all__ = [
    "EDIT_CUSTOM_TAGS_COMMAND",
    "EDIT_CUSTOM_TAG_MEMBERS_COMMAND",
    "EditCustomTagMembersCommand",
    "EditCustomTagsCommand",
]

from typing import Any

import carb
from omni.kit.commands import Command, create, register
from omni.kit.core.collection import CreateCollection
from omni.usd import get_context
from pxr import Sdf, Usd

from .tag_command_spec import TagCommandSpec

EDIT_CUSTOM_TAGS_COMMAND = "EditCustomTagsCommand"
EDIT_CUSTOM_TAG_MEMBERS_COMMAND = "EditCustomTagMembersCommand"


def _without(items: list[Sdf.Path], paths: list[Sdf.Path]) -> list[Sdf.Path]:
    """Return `items` minus every path in `paths`, keeping their order."""
    removed = set(paths).intersection(items)
    return [path for path in items if path not in removed] if removed else items


class EditCustomTagMembersCommand(Command):
    """Add prims to an `explicitOnly` tag of prims or take them out, writing each collection relationship once.

    The edit target's layer gets the opinions USD's per-prim `IncludePath` and `RemoveTarget` author, so a call costs
    one write instead of one rewrite of the whole target list per prim. Undo restores that layer's opinions.
    """

    def __init__(self, collection_path: str, prim_paths: list[str], add: bool, usd_context_name: str = ""):
        """Capture the tag, the prims and the layer to edit.

        Args:
            collection_path: The tag's collection path.
            prim_paths: Prims to add that are not members, or includes targets to take out.
            add: Whether to add the prims rather than take them out.
            usd_context_name: USD context holding the stage to edit.
        """
        self._stage = get_context(usd_context_name).get_stage()
        self._layer = self._stage.GetEditTarget().GetLayer()
        self._collection_path = Sdf.Path(collection_path)
        self._prim_paths = [Sdf.Path(path) for path in prim_paths]
        self._add = add
        self._previous: list[tuple[Sdf.Path, bool, Sdf.PathListOp]] = []

    def do(self) -> None:
        """Write the membership change; a failed write restores what this command already wrote.

        Raises:
            ValueError: If a prim is inside an instancing prototype, which USD refuses as a relationship target.
        """
        self._previous = []
        prototype_paths = [path for path in self._prim_paths if Usd.Prim.IsPathInPrototype(path)]
        if prototype_paths:
            raise ValueError(f"A tag cannot hold a prim inside an instancing prototype: {prototype_paths[0]}")
        collection = Usd.CollectionAPI.GetCollection(self._stage, self._collection_path)
        try:
            if not self._add:
                self._edit_targets(collection.GetIncludesRel().GetPath(), self._prim_paths, add=False)
                return
            # Like IncludePath on a tag of prims: take each excluded prim out of the excludes, then include every prim.
            excludes = set(collection.GetExcludesRel().GetTargets())
            self._edit_targets(
                collection.GetExcludesRel().GetPath(),
                [path for path in self._prim_paths if path in excludes],
                add=False,
            )
            self._edit_targets(collection.GetIncludesRel().GetPath(), self._prim_paths, add=True)
        except Exception:
            self.undo()
            raise

    def undo(self) -> None:
        """Restore the relationships' opinions in the edited layer, recreating a spec a later edit removed."""
        for relationship_path, existed, previous in reversed(self._previous):
            spec = self._layer.GetRelationshipAtPath(relationship_path)
            if not existed:
                if spec is not None:
                    spec.owner.RemoveProperty(spec)
                continue
            with Sdf.ChangeBlock():
                if spec is None:
                    owner = Sdf.CreatePrimInLayer(self._layer, relationship_path.GetPrimPath())
                    spec = Sdf.RelationshipSpec(owner, relationship_path.name, False)
                targets = spec.targetPathList
                if previous.isExplicit:
                    targets.ClearEditsAndMakeExplicit()
                    targets.explicitItems = previous.explicitItems
                else:
                    targets.ClearEdits()
                    for name in ("prependedItems", "appendedItems", "addedItems", "deletedItems", "orderedItems"):
                        if items := getattr(previous, name):
                            setattr(targets, name, items)
        self._previous = []

    def _edit_targets(self, relationship_path: Sdf.Path, paths: list[Sdf.Path], *, add: bool) -> None:
        """Change one relationship's targets in the edited layer in one change, as USD's per-prim calls would.

        `AddTarget` moves a target to the back of the explicit or prepended items. `RemoveTarget` takes it out of the
        explicit items, or out of the prepended, appended and (legacy) added items and into the deleted items.
        """
        if not paths:
            return
        with Sdf.ChangeBlock():
            spec = self._layer.GetRelationshipAtPath(relationship_path)
            existed = spec is not None
            if not existed:
                owner = Sdf.CreatePrimInLayer(self._layer, relationship_path.GetPrimPath())
                spec = Sdf.RelationshipSpec(owner, relationship_path.name, False)
            current = spec.GetInfo("targetPaths")
            self._previous.append((relationship_path, existed, current))
            targets = spec.targetPathList
            if current.isExplicit:
                kept = _without(current.explicitItems, paths)
                targets.explicitItems = kept + paths if add else kept
            elif add:
                targets.prependedItems = _without(current.prependedItems, paths) + paths
            else:
                targets.prependedItems = _without(current.prependedItems, paths)
                targets.appendedItems = _without(current.appendedItems, paths)
                targets.addedItems = _without(current.addedItems, paths)
                deleted = current.deletedItems
                targets.deletedItems = deleted + _without(paths, deleted)


class EditCustomTagsCommand(Command):
    """Run inner Kit commands as one undo step, with edits and redo in the root layer.

    Completed inner commands remain applied if another raises; Kit's execute then calls undo() to reverse them.
    """

    def __init__(self, commands: list[TagCommandSpec], context_name: str):
        """Capture the collection commands and the stage they edit.

        Args:
            commands: Command names and keyword arguments in execution order.
            context_name: USD context holding the stage to edit.
        """
        self._command_specs = commands
        self._stage = get_context(context_name).get_stage()
        self._commands: list[Command] | None = None
        self._done_commands: list[Command] = []

    def do(self) -> list[Any]:
        """Apply the edit and return each inner command's result.

        Create inner commands on the first run inside the root-layer edit context. Collection commands capture
        their edit target when created and use that target during undo.
        """
        self._done_commands = []
        results: list[Any] = []
        with Usd.EditContext(self._stage, self._stage.GetRootLayer()):
            if self._commands is None:
                self._commands = [create(name, **kwargs) for name, kwargs in self._command_specs]
            for command in self._commands:
                result = command.do()
                self._done_commands.append(command)
                if isinstance(command, CreateCollection):
                    Usd.CollectionAPI.GetCollection(self._stage, result).CreateExpansionRuleAttr("explicitOnly")
                results.append(result)
        return results

    def undo(self) -> None:
        """Undo every completed inner command in the root layer, then raise the first failure."""
        first_error = None
        with Usd.EditContext(self._stage, self._stage.GetRootLayer()):
            for command in reversed(self._done_commands):
                try:
                    command.undo()
                except (AttributeError, KeyError, RuntimeError, TypeError, ValueError) as error:
                    carb.log_error(f"Failed to undo tag command {type(command).__name__}: {error}")
                    if first_error is None:
                        first_error = error
        if first_error is not None:
            raise first_error


register(EditCustomTagMembersCommand)
register(EditCustomTagsCommand)
