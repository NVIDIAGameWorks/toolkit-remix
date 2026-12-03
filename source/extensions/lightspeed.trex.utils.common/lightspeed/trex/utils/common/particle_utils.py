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

import re
from collections.abc import Iterable
from dataclasses import dataclass

from lightspeed.common.constants import PARTICLE_SCHEMA_NAME
from lightspeed.common.constants import REGEX_INSTANCE_PATH
from omni.flux.utils.common.prims import unique_prim_sequence
from pxr import Usd, UsdGeom, UsdShade

from .prim_utils import get_prototype, is_a_prototype, is_instance

__all__ = ["ParticleCreationTargets", "get_particle_creation_targets", "resolve_particle_selection"]

_INSTANCE_ROOT_PATTERN = re.compile(REGEX_INSTANCE_PATH)


@dataclass
class ParticleCreationTargets:
    """Distinct eligible authoring targets for the mesh and material creation actions.

    Attributes:
        meshes: Mesh prototypes or plain meshes without an existing mesh emitter.
        materials: Selected or effectively bound materials without an existing material emitter.
    """

    meshes: list[Usd.Prim]
    materials: list[Usd.Prim]


def _iter_particle_selections(prims: Iterable[Usd.Prim]) -> Iterable[Usd.Prim]:
    """Expand Remix mesh wrappers while retaining each composed mesh's bindings.

    Args:
        prims: Original mesh, material, or Remix wrapper selections.

    Yields:
        Supported direct selections and mesh descendants of Remix wrappers.
    """
    for prim in prims:
        if not prim or not prim.IsValid():
            continue
        if prim.IsA(UsdGeom.Mesh) or prim.IsA(UsdShade.Material):
            yield prim
        elif is_a_prototype(prim) or is_instance(prim) or _INSTANCE_ROOT_PATTERN.match(str(prim.GetPath())):
            predicate = Usd.TraverseInstanceProxies()
            for child in Usd.PrimRange(prim, predicate):
                if child.IsA(UsdGeom.Mesh):
                    yield child


def _get_authoring_target(prim: Usd.Prim) -> Usd.Prim | None:
    """Resolve a selection to its supported non-instance mesh or material target.

    Args:
        prim: Selected prim, including a Remix mesh instance.

    Returns:
        Canonical material, mesh prototype, or plain mesh; otherwise ``None``.
    """
    if not prim or not prim.IsValid():
        return None
    target = (
        get_prototype(prim)
        if is_a_prototype(prim) or is_instance(prim) or _INSTANCE_ROOT_PATTERN.match(str(prim.GetPath()))
        else prim
    )
    if not target or not target.IsValid():
        return None
    if (
        target.IsInstanceProxy()
        or target.IsInPrototype()
        or is_instance(target)
        or _INSTANCE_ROOT_PATTERN.match(str(target.GetPath()))
    ):
        return None
    expected_type = UsdShade.Material if prim.IsA(UsdShade.Material) else UsdGeom.Mesh
    return target if target.IsA(expected_type) else None


def _get_bound_material(prim: Usd.Prim, target: Usd.Prim) -> Usd.Prim | None:
    """Resolve the single material used by the selected mesh's emitter path.

    Args:
        prim: Original selection whose binding overrides take precedence.
        target: Normalized mesh authoring target.

    Returns:
        Canonical bound material prim, or ``None`` for an unbound, unsupported, or subset mesh.
    """
    # HdRemix only forwards material particle settings for its single-material mesh path.
    if UsdShade.MaterialBindingAPI(target).GetMaterialBindSubsets():
        return None
    if prim != target and prim.IsA(UsdGeom.Mesh) and UsdShade.MaterialBindingAPI(prim).GetMaterialBindSubsets():
        return None
    # Composition already resolves prototype opinions; a second query would revive an explicitly unbound material.
    material, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
    if material:
        material_prim = material.GetPrim()
        if material_prim and material_prim.IsValid() and material_prim.IsA(UsdShade.Material):
            return _get_authoring_target(material_prim)
    return None


def resolve_particle_selection(prims: Iterable[Usd.Prim]) -> tuple[list[Usd.Prim], list[Usd.Prim]]:
    """Resolve selected objects to effective emitters and unconfigured targets.

    Mesh emitter settings take precedence over bound material emitter settings,
    matching the renderer. Bindings are resolved on the original selected object
    so its overrides and explicit unbinding remain authoritative. Bound instance
    materials use their canonical counterparts for editing. Instance-local APIs
    do not replace the supported authoring targets. Material-bind subsets are excluded
    because the renderer does not forward material emitter settings for them.

    Args:
        prims: Selected mesh, Remix instance, or material prims.

    Returns:
        Existing emitter prims and unconfigured selections, deduplicated
        separately in last-occurrence selection order. Unconfigured instance
        selections retain their own binding context until creation targets are
        resolved by ``get_particle_creation_targets``.
    """
    emitters = []
    unconfigured = []
    for prim in _iter_particle_selections(prims):
        target = _get_authoring_target(prim)
        if target is None:
            continue
        if target.HasAPI(PARTICLE_SCHEMA_NAME):
            emitters.append(target)
            continue
        if target.IsA(UsdGeom.Mesh):
            material = _get_bound_material(prim, target)
            if material and material.HasAPI(PARTICLE_SCHEMA_NAME):
                emitters.append(material)
                continue
        unconfigured.append(prim)
    return unique_prim_sequence(emitters), unique_prim_sequence(unconfigured)


def get_particle_creation_targets(prims: Iterable[Usd.Prim]) -> ParticleCreationTargets:
    """Resolve distinct mesh and material targets for explicit emitter creation.

    Args:
        prims: Selected mesh, Remix instance, or material prims.

    Returns:
        Mesh targets without a mesh emitter and material targets without a
        material emitter, each deduplicated in last-occurrence selection order.
        Material targets use the canonical counterpart of the resolved single-material
        binding. Instance-local APIs do not suppress creation on supported targets.
        Subset meshes offer mesh creation only, and unbound meshes do not invent a material.
    """
    meshes = []
    materials = []
    for prim in _iter_particle_selections(prims):
        target = _get_authoring_target(prim)
        if target is None:
            continue
        if target.IsA(UsdShade.Material):
            if not target.HasAPI(PARTICLE_SCHEMA_NAME):
                materials.append(target)
            continue
        if not target.HasAPI(PARTICLE_SCHEMA_NAME):
            meshes.append(target)
        material = _get_bound_material(prim, target)
        if material and not material.HasAPI(PARTICLE_SCHEMA_NAME):
            materials.append(material)
    return ParticleCreationTargets(meshes=unique_prim_sequence(meshes), materials=unique_prim_sequence(materials))
