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

from ast import AST, Import, ImportFrom, parse, walk
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from importlib.util import resolve_name
from pathlib import Path, PurePosixPath

from .assessment import is_test_path
from .review_scope import REGULAR_FILE_MODES, ChangeEntry

__all__ = [
    "INTERACTION_RULE_ID",
    "SHARED_STATE_UNIT_ID",
    "InteractionLink",
    "InteractionUnit",
    "plan_interaction_units",
]

INTERACTION_RULE_ID = "J01"
# The unit for interactions without a static import link, such as events, USD stage data, settings, or caches.
SHARED_STATE_UNIT_ID = "shared"
_UNIT_MAX_FILES = 8
# The largest Python file in the repository is about 264 KB. A larger file becomes a gap, so host parsing stays
# bounded.
_MAX_PARSE_BYTES = 1_000_000


@dataclass(frozen=True)
class InteractionLink:
    """One static import from a changed module to another changed module."""

    source: str
    target: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class InteractionUnit:
    """A group of changed files that one J01 check key covers."""

    unit_id: str
    files: tuple[str, ...]
    links: tuple[InteractionLink, ...] = ()

    @property
    def key(self) -> str:
        """Return the rule-check key of this unit."""
        return f"{INTERACTION_RULE_ID}@{self.unit_id}"


def plan_interaction_units(changes: tuple[ChangeEntry, ...]) -> tuple[tuple[InteractionUnit, ...], tuple[str, ...]]:
    """Group changed production Python modules into units by the static imports between them.

    Returns the units and the J01 gaps. The analysis reads static imports only. It skips a file that is not a
    regular file, is larger than the parse budget, or does not parse, and it reports each skipped file as a gap.
    The units are then partial, so the caller must keep the gaps with the review evidence.
    """
    module_paths: dict[str, list[str]] = defaultdict(list)
    imports: dict[str, tuple[tuple[str, str], ...]] = {}
    gaps = []
    for change in changes:
        path = change.new_path
        if path is None or not path.endswith(".py") or is_test_path(path):
            continue
        if change.new_mode not in REGULAR_FILE_MODES:
            gaps.append(f"{INTERACTION_RULE_ID}: {path!r} is not a regular Python file in the reviewed snapshot.")
            continue
        try:
            artifact = Path(change.artifact_path)
            if artifact.stat().st_size > _MAX_PARSE_BYTES:
                gaps.append(
                    f"{INTERACTION_RULE_ID}: {path!r} is larger than {_MAX_PARSE_BYTES} bytes and was not parsed."
                )
                continue
            tree = parse(artifact.read_bytes(), filename=path)
        except (OSError, SyntaxError, ValueError, RecursionError, MemoryError) as error:
            gaps.append(f"{INTERACTION_RULE_ID}: Could not parse {path!r} for interaction units: {error!r}")
            continue
        package, names = _module_names(path)
        for name in names:
            module_paths[name].append(path)
        imports[path] = tuple(_python_imports(tree, package))

    links: dict[tuple[str, str], set[str]] = defaultdict(set)
    for source, targets in imports.items():
        for module, name in targets:
            for target in module_paths.get(module, ()):
                if source != target:
                    links[source, target].add(name)
    return _pack_units(links), tuple(gaps)


def _module_names(path: str) -> tuple[str, tuple[str, ...]]:
    """Return the package for relative imports and the import names of one module.

    The import root of a module is not known from its path. For example, `.agents/scripts/remix_review.py` imports
    `remix_review_internal.cli`. The module is therefore registered under each dotted suffix with two or more parts,
    and under its full name.
    """
    parts = PurePosixPath(path).with_suffix("").parts
    if len(parts) > 3 and parts[:2] == ("source", "extensions"):
        parts = parts[3:]
    package = ".".join(parts[:-1])
    if parts[-1:] == ("__init__",):
        parts = parts[:-1]
    names = {".".join(parts)} | {".".join(parts[start:]) for start in range(len(parts) - 1)}
    return package, tuple(sorted(names))


def _python_imports(tree: AST, package: str) -> Iterator[tuple[str, str]]:
    """Yield module targets and original names from static Python imports."""
    for node in walk(tree):
        if isinstance(node, Import):
            for name in node.names:
                yield name.name, name.name
        elif isinstance(node, ImportFrom):
            module = node.module or ""
            if node.level:
                try:
                    module = resolve_name("." * node.level + module, package)
                except ImportError:
                    continue
            for name in node.names:
                yield module, name.name
                if name.name != "*":
                    yield f"{module}.{name.name}", name.name


def _pack_units(links: dict[tuple[str, str], set[str]]) -> tuple[InteractionUnit, ...]:
    """Pack links by connected component within the file limit."""
    neighbors: dict[str, set[str]] = defaultdict(set)
    for source, target in links:
        neighbors[source].add(target)
        neighbors[target].add(source)

    packed: list[tuple[set[str], list[InteractionLink]]] = []
    remaining = set(neighbors)
    for root in sorted(neighbors):
        if root not in remaining:
            continue
        remaining.remove(root)
        pending = [root]
        component = []
        while pending:
            path = pending.pop()
            component.append(path)
            for neighbor in neighbors[path]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    pending.append(neighbor)

        files: set[str] = set()
        unit_links: list[InteractionLink] = []
        for source in sorted(component):
            for target in sorted(neighbors[source]):
                names = links.get((source, target))
                if names is None:
                    continue
                if len(files) + (source not in files) + (target not in files) > _UNIT_MAX_FILES:
                    packed.append((files, unit_links))
                    files, unit_links = set(), []
                files.update((source, target))
                unit_links.append(InteractionLink(source, target, tuple(sorted(names))))
        packed.append((files, unit_links))

    return tuple(
        InteractionUnit(f"u{index}", tuple(sorted(files)), tuple(unit_links))
        for index, (files, unit_links) in enumerate(packed, 1)
    )
