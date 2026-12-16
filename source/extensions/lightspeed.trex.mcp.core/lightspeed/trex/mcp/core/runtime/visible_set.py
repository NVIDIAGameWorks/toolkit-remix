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

__all__ = ["add_runtime_tools", "get_meshes_in_view"]

import array
import asyncio
import math
import re
from collections import Counter
from typing import Annotated

import numpy as np
import omni.usd
from fastmcp import FastMCP
from lightspeed.common import constants
from lightspeed.layer_manager.core import LayerManagerCore, LayerType
from lightspeed.trex.schemas.categories import REMIX_CATEGORIES
from lightspeed.trex.stage.core.shared import outlast_cancellation
from omni.flux.custom_tags.core import CustomTagsCore
from pxr import Sdf, Usd, UsdShade
from pydantic import Field, ValidationError

from . import transport
from .models import PLACES, STABLE_FRAMES, Region, VisibleMeshModel, VisibleSetResponseModel
from .snapshot import InstanceModel, SnapshotEntryModel, SnapshotModel

# The Toolkit's Remix categories schema lists the categories in the order of the runtime's `categoryFlags` bits. Each
# is named as its attribute is, without the `remix_category` namespace that all of them share.
_CATEGORIES = tuple(Sdf.Path.StripNamespace(category["attr"]) for category in REMIX_CATEGORIES.values())
_PLAYER_CATEGORIES = frozenset({"third_person_player_model", "third_person_player_body"})
_SCHEMA_VERSION = 1
# The USD context whose project the answer is resolved against: StageCraft's, which has no name.
_CONTEXT_NAME = ""
# The runtime answers a few ray-traced frames after the request; this only bounds a game that stopped drawing.
_TIMEOUT_S = 2.0
# A place is named for a mesh when it holds more than this share of what the place holding most of the mesh holds.
_NAMED_SHARE = 1 / 2
# A mod that keeps the game's mesh has the runtime name that mesh, the `mesh` child of a capture mesh prim, as the
# prim it draws (dxvk-remix `rtx_mod_usd.cpp`).
_KEPT_MESH = re.compile(rf"{constants.ROOTNODE_MESHES}/[^/]+/mesh")
# The capturer writes an instance's position as the game has it, with x negated, or with x and y negated, by the
# handedness of the game's camera (dxvk-remix `rtx_game_capturer.cpp`). Neither the capture nor the snapshot says which.
_CAPTURE_MIRRORS = ((1, 1, 1), (-1, 1, 1), (-1, -1, 1))
# Each mesh's capture instances, by `_capture_key`. Many of a frame's entries can draw one mesh, whose instances are
# then read once. `_build_response` clears this when its answer is built, since a capture can change between two.
_captured: dict[tuple[str, str], dict[str, "Position | None"]] = {}
# The runtime writes every answer to the same two files, so one request is read before the next is sent.
_request_lock = asyncio.Lock()

Position = tuple[float, float, float]
# The sign of each axis of a game position in a capture: one of `_CAPTURE_MIRRORS`.
Mirror = tuple[int, int, int]
# The runtime's surface-index image: its width, its height and its pixels, row by row from the top left.
SurfaceImage = tuple[int, int, array.array]


def _count_drawn(image: SurfaceImage) -> list[Counter]:
    """
    Count where the frame drew each surface, from the runtime's surface-index image.

    Args:
        image: The image, from `transport.read_surface_image`.

    Returns:
        For each place in `PLACES`, the pixels each surface index has in it.
    """
    width, height, pixels = image
    columns = [third * width // 3 for third in range(4)]
    rows = [third * height // 3 for third in range(4)]
    counts = [Counter() for _ in PLACES]
    for row in range(3):
        for y in range(rows[row], rows[row + 1]):
            for column in range(3):
                # Counter counts a slice in C, so the image is never walked pixel by pixel in Python.
                counts[3 * row + column].update(pixels[y * width + columns[column] : y * width + columns[column + 1]])
    return counts


def _where(drawn: list[int]) -> str:
    """
    Name the places on screen that show a mesh.

    Args:
        drawn: The mesh's pixels in each place of `PLACES`, of which it has some.

    Returns:
        The place holding most of the mesh and each place holding more than half as much, fullest first, joined by
        commas.
    """
    # sorted() is stable, so equal counts keep the reading order of `PLACES`.
    ranked = sorted(range(len(PLACES)), key=lambda place: -drawn[place])
    named = max(drawn) * _NAMED_SHARE
    return ", ".join(PLACES[place] for place in ranked if drawn[place] > named)


def _middle(rect: list[float]) -> list[float]:
    """
    Find the middle of the rect the frame drew a mesh in.

    Args:
        rect: The rect as the runtime writes it: left, bottom, right and top, from -1 to 1 with +y up.

    Returns:
        The middle as x and y, to two decimals.
    """
    left, bottom, right, top = rect
    # Adding 0.0 turns the -0.0 that rounding a small negative gives into 0.0.
    return [round((left + right) / 2, 2) + 0.0, round((bottom + top) / 2, 2) + 0.0]


def _categories(record: InstanceModel) -> list[str]:
    """
    Name the Remix categories of a mesh.

    Args:
        record: The mesh's renderer instance.

    Returns:
        The name of each category whose bit is set in its category flags.
    """
    return [name for bit, name in enumerate(_CATEGORIES) if record.category_flags >> bit & 1]


def _is_player(record: InstanceModel) -> bool:
    """
    Check whether a mesh is the player's own model.

    Args:
        record: The mesh's renderer instance.

    Returns:
        Whether the runtime marks it as part of the player's third-person model or of the first-person view model,
        or draws it with a third-person player category. Each of the three can be set without the others.
    """
    return (
        record.flags.is_player_model
        or record.view_model.is_view_model
        or not _PLAYER_CATEGORIES.isdisjoint(_categories(record))
    )


def _capture_path(capture: Sdf.Layer, path: str) -> str | None:
    """
    Give the path of a prim that the capture holds.

    Args:
        capture: The open project's capture layer.
        path: The path a capture gives the prim.

    Returns:
        The path, or None when the capture does not hold the prim.
    """
    return path if capture.GetPrimAtPath(path) else None


def _captured_position(instance: Sdf.PrimSpec) -> Position | None:
    """
    Where the capture placed an instance prim.

    Args:
        instance: The instance's prim spec in the capture layer.

    Returns:
        The translation of its `xformOp:transform` matrix, which captures write, else of its `xformOp:translate`, else
        None.
    """
    attributes = instance.attributes
    if "xformOp:transform" in attributes and attributes["xformOp:transform"].default is not None:
        return tuple(attributes["xformOp:transform"].default.ExtractTranslation())
    if "xformOp:translate" in attributes and attributes["xformOp:translate"].default is not None:
        return tuple(attributes["xformOp:translate"].default)
    return None


def _captured_instances(capture: Sdf.Layer, mesh_hash: str) -> dict[str, Position | None]:
    """
    Find a mesh's capture instance prims.

    Args:
        capture: The open project's capture layer.
        mesh_hash: The mesh's hash.

    Returns:
        Each instance prim's path with where the capture placed it, or None for one it gave no position.
    """
    key = _capture_key(capture, mesh_hash)
    if key not in _captured:
        instances = {}
        # A capture numbers a mesh's instances from 0, without gaps.
        while found := capture.GetPrimAtPath(f"{constants.INSTANCE_PATH}{mesh_hash}_{len(instances)}"):
            position = _captured_position(found)
            # A capture can hold a position that is not a number, which would make every comparison with it one too.
            instances[str(found.path)] = position if position and all(map(math.isfinite, position)) else None
        _captured[key] = instances
    return _captured[key]


def _capture_key(capture: Sdf.Layer, mesh_hash: str) -> tuple[str, str]:
    """
    Name a mesh's capture instances in the cache.

    Args:
        capture: The open project's capture layer.
        mesh_hash: The mesh's hash.

    Returns:
        The layer's identifier with the hash: the layer itself as the key would keep a closed project's capture
        loaded.
    """
    return capture.identifier, mesh_hash


def _drawn_at(record: InstanceModel, mirror: Mirror) -> Position | None:
    """
    Where the game draws a mesh, as a capture would place it.

    Args:
        record: The mesh's renderer instance.
        mirror: How the capture mirrors the game's positions.

    Returns:
        The mesh's position, or None when the runtime did not report it.
    """
    world = record.transform.world
    # The runtime writes the matrix column-major, so the translation is elements 12 to 14.
    if not world or None in world[12:15]:
        return None
    return tuple(sign * value for sign, value in zip(mirror, world[12:15], strict=True))


def _capture_mirror(capture: Sdf.Layer, entries: list[SnapshotEntryModel]) -> Mirror:
    """
    Find how the capture mirrors the game's positions.

    Args:
        capture: The open project's capture layer.
        entries: The meshes of the frame.

    Returns:
        The one of `_CAPTURE_MIRRORS` under which the frame's meshes lie nearest their capture instances in total,
        which is the first of them when no mesh of the frame tells them apart.
    """
    # Where the capture placed each mesh's instances, one row an instance. numpy compares a mesh with all of them at
    # once, which keeps a frame of hundreds of meshes with thousands of instances each well under a second.
    positions = {}
    # How far, in total, the frame's meshes lie from their nearest capture instance under each mirror.
    offsets = np.zeros(len(_CAPTURE_MIRRORS))
    for entry in entries:
        mesh_hash = entry.instance.hash_info.mesh_hash
        if mesh_hash not in positions:
            placed = [at for at in _captured_instances(capture, mesh_hash).values() if at]
            positions[mesh_hash] = np.array(placed, dtype=float).reshape(-1, 3)
        captured = positions[mesh_hash]
        drawn = _drawn_at(entry.instance, _CAPTURE_MIRRORS[0])
        if len(captured) and drawn:
            # One row a mirror: the mesh's position under it, then its distance to each instance.
            mirrored = np.array(drawn) * _CAPTURE_MIRRORS
            offsets += np.linalg.norm(captured[None, :, :] - mirrored[:, None, :], axis=2).min(axis=1)
    # argmin keeps the first of equal offsets, which is the capture that mirrors nothing.
    return _CAPTURE_MIRRORS[int(offsets.argmin())]


def _nearest(instances: dict[str, Position | None], drawn_at: Position | None) -> str | None:
    """
    Pick the capture instance of a mesh that the game draws here.

    Args:
        instances: The mesh's capture instances, from `_captured_instances`.
        drawn_at: Where the game draws the mesh, from `_drawn_at`.

    Returns:
        The path of the instance captured closest to where the mesh is drawn, or None when the capture holds none.
        It is the first of them when the game reported no position, or the capture gave none of them one.
    """

    def distance(path: str) -> float:
        return math.dist(instances[path], drawn_at) if instances[path] and drawn_at else math.inf

    return min(instances, key=distance, default=None)


def _tags_by_prim(stage: Usd.Stage) -> dict[str, set[str]]:
    """
    Name the open project's tags by each prim they hold and by each prim above one, as an instance is above its `mesh`
    prim.

    Args:
        stage: The open project's stage.

    Returns:
        For each such prim, the names of the tags that hold it or a prim under it. A tag holds the existing prims its
        collection includes after expansion and exclusions, the membership `remix_list_tags_for_prim` reads.
    """
    tags_core = CustomTagsCore(context_name=_CONTEXT_NAME)
    tagged: dict[str, set[str]] = {}
    for tag_path in tags_core.get_all_tags():
        tag_name = tags_core.get_tag_name(tag_path)
        query = Usd.CollectionAPI.GetCollection(stage, tag_path).ComputeMembershipQuery()
        for prim_path in Usd.CollectionAPI.ComputeIncludedPaths(query, stage):
            for prefix in prim_path.GetPrefixes():
                tagged.setdefault(str(prefix), set()).add(tag_name)
    return tagged


def _describe(
    entry: SnapshotEntryModel,
    drawn: list[int],
    coverage: float,
    capture: Sdf.Layer,
    stage: Usd.Stage,
    mirror: Mirror,
    tagged: dict[str, set[str]],
) -> VisibleMeshModel:
    """
    Describe one mesh of the frame by the prims of the open project that stand for it.

    Args:
        entry: The mesh, as the runtime reports it.
        drawn: The mesh's pixels in each place of `PLACES`.
        coverage: The fraction of the listed part of the screen that the mesh fills.
        capture: The open project's capture layer.
        stage: The open project's stage.
        mirror: How the capture mirrors the game's positions, from `_capture_mirror`.
        tagged: The names of the tags on each prim and on the prims under it, from `_tags_by_prim`.

    Returns:
        The mesh with where the frame shows it, its prims and what limits acting on it.
    """
    record, screen = entry.instance, entry.screen
    mesh_hash, material_hash = record.hash_info.mesh_hash, record.hash_info.material_hash
    mesh_prim = _capture_path(capture, constants.MESH_PATH + mesh_hash)
    material_prim = _capture_path(
        capture, f"{constants.ROOTNODE_LOOKS}/{constants.MATERIAL_NAME_PREFIX}{material_hash}"
    )
    replacement = record.replacement.prim_path
    if replacement and _KEPT_MESH.fullmatch(replacement):
        replacement = None
    on_stage = stage.GetPrimAtPath(replacement) if replacement else None
    # A path the project only overrides holds nothing to draw: the game loaded the replacement from other layers.
    in_project = bool(on_stage) and on_stage.IsDefined()
    if in_project:
        # The runtime gives a replacement mesh the material its prim binds (dxvk-remix `rtx_mod_usd.cpp`), which a
        # material subset of the mesh can override. In the project a replacement that binds none inherits the
        # binding of the capture mesh prim above it, which the game does not give it: it keeps the game's material.
        bound, binding = UsdShade.MaterialBindingAPI(on_stage).ComputeBoundMaterial()
        if bound and binding.GetPrim().GetPath().GetParentPath() != constants.ROOTNODE_MESHES:
            material_prim = str(bound.GetPath())
    drawn_rect = screen.drawn.rect_ndc
    caveats = {
        "player": _is_player(record),
        # Named for what a low age suggests rather than for what is measured: geometry the game rebuilds every
        # frame has an unstable hash, and the renderer recreates it every frame, so its instance never grows old.
        "unstable_hash": record.age_frames < STABLE_FRAMES,
        "not_in_capture": mesh_prim is None,
        "not_in_project": replacement is not None and not in_project,
    }
    instance_prim = _nearest(_captured_instances(capture, mesh_hash), _drawn_at(record, mirror))
    return VisibleMeshModel(
        instance_id=record.instance_id,
        mesh_hash=mesh_hash,
        material_hash=material_hash,
        where=_where(drawn) if any(drawn) else None,
        at=_middle(drawn_rect) if drawn_rect else None,
        # Rounded up, so that a mesh of a few pixels, which is listed because it shows, does not read as 0. The inner
        # round keeps a value that is already four decimals from being pushed up by its float error.
        coverage=math.ceil(round(coverage * 10000, 6)) / 10000,
        distance=round(screen.distance, 1) if screen.distance is not None else None,
        instance_prim=instance_prim,
        mesh_prim=mesh_prim,
        material_prim=material_prim,
        replacement_prim_path=replacement,
        tags=sorted({tag for prim in (instance_prim, mesh_prim) if prim for tag in tagged.get(prim, ())}),
        categories=_categories(record),
        caveats=[name for name, applies in caveats.items() if applies],
    )


def _build_response(
    snapshot: SnapshotModel,
    counts: list[Counter],
    capture: Sdf.Layer,
    stage: Usd.Stage,
    region: Region | None,
    limit: int,
) -> VisibleSetResponseModel:
    """
    Turn a runtime snapshot into the response the agent reads.

    Args:
        snapshot: The runtime's answer.
        counts: What `_count_drawn` counted in the snapshot's surface-index image.
        capture: The open project's capture layer.
        stage: The open project's stage.
        region: The part of the screen to list, or None for all of it.
        limit: Maximum number of meshes to return.

    Returns:
        The response: the mesh under the crosshair, and the meshes the frame shows in the region, those filling most
        of it first.
    """
    # `Region` names a part of the screen by the words its places share, so `left` holds the three places of the
    # left third and `top left` holds one.
    region_places = [
        index for index, name in enumerate(PLACES) if not region or set(region.split()) <= set(name.split())
    ]
    # An image under three pixels wide or high leaves places empty, which is no frame of a game, but still no reason
    # to divide by zero.
    region_pixels = max(1, sum(sum(counts[place].values()) for place in region_places))

    def see(entry: SnapshotEntryModel) -> tuple[SnapshotEntryModel, list[int], float]:
        # An instance can span several surfaces, and its pixels are those of all of them.
        drawn = [sum(count[surface] for surface in entry.screen.surfaces) for count in counts]
        return entry, drawn, sum(drawn[place] for place in region_places) / region_pixels

    seen = [see(entry) for entry in snapshot.instances]
    # The runtime also lists the meshes in view that the frame shows nothing of, such as one behind a wall. This tool
    # answers what the player sees, so it lists none of them.
    listed = [
        (entry, drawn, coverage) for entry, drawn, coverage in seen if coverage and not _is_player(entry.instance)
    ]
    # sorted() is stable, so meshes that show equally keep the runtime's nearest-first order.
    listed.sort(key=lambda mesh: -mesh[2])
    # The runtime's own cap, `rtx.visibleSetDump.maxInstances`, cuts its list before this tool reads it and keeps the
    # meshes the frame shows first. It cut a mesh that shows, then, only when every mesh it kept shows. Whether one it
    # cut shows, and where, is not known, so they are counted apart from the meshes the request matched.
    truncated = snapshot.total_instances - len(snapshot.instances) if all(any(drawn) for _, drawn, _ in seen) else 0
    hit = snapshot.center.hit
    try:
        project = (capture, stage, _capture_mirror(capture, snapshot.instances), _tags_by_prim(stage))
        return VisibleSetResponseModel(
            available=True,
            center_hit=_describe(*see(hit), *project) if hit else None,
            meshes=[_describe(*mesh, *project) for mesh in listed[:limit]],
            left_out=max(0, len(listed) - limit),
            truncated=truncated,
        )
    finally:
        # Nothing read from the capture outlives the answer, whether or not building it worked.
        _captured.clear()


def _mismatch(problem: str) -> VisibleSetResponseModel:
    """
    Report an answer the runtime and the Toolkit disagree about, rather than guess a value.

    Args:
        problem: What is wrong with the answer, worded to follow "The game's answer".

    Returns:
        The response that says no answer is available and how to fix it.
    """
    reason = f"The game's answer {problem}. Update the Toolkit or the RTX Remix runtime so they match."
    return VisibleSetResponseModel(available=False, reason=reason)


def _invalid(error: ValidationError) -> VisibleSetResponseModel:
    """
    Report a snapshot that does not hold what its schema version says it holds.

    Args:
        error: What validating the snapshot against `SnapshotModel` found.

    Returns:
        The response that says no answer is available, naming the first member at fault.
    """
    fault = error.errors()[0]
    member = ".".join(str(part) for part in fault["loc"])
    if fault["type"] == "missing":
        return _mismatch(f"has no `{member}` field, which schema version {_SCHEMA_VERSION} always writes")
    return _mismatch(f"holds a value schema version {_SCHEMA_VERSION} never writes (`{member}`: {fault['msg']})")


def _ask_game() -> tuple[dict | None, str | None, SurfaceImage | None]:
    """
    Ask the running game for its snapshot and read the image saved with it, as one exchange made by one worker.

    Returns:
        The snapshot or None, the reason it is None, and the image saved with the snapshot, or None when the runtime
        saved none or it cannot be read.
    """
    snapshot, reason = transport.request_snapshot(_TIMEOUT_S)
    image = transport.read_surface_image(snapshot.get("surfaceImage")) if snapshot else None
    return snapshot, reason, image


# What the model reads to decide when to call the tool. A client gives the model this text and the parameters'
# descriptions, and seldom the response schema, so this says what the list leaves out and `region` says its own values.
_DESCRIPTION = (
    "Find what the player sees in the running game, as prims of the open project. Asks the RTX Remix runtime for one "
    "frame and resolves each mesh it shows against the project: `instance_prim` to select or tag, the `tags` that "
    "hold it, its mesh or a prim under them, `mesh_prim` and `material_prim` to edit, and `caveats` for what limits "
    "acting on it. `center_hit` is the mesh under the crosshair, for 'what am I looking at?'. `meshes` lists what the "
    "frame shows, most of it first, each with `where` it is on screen. For 'the box on the left', pass `region`. A "
    "mesh the frame shows nothing of, such as one behind a wall or seen only through glass, is not listed. Requires a "
    "project with a capture open in the Toolkit and the game running with `rtx.visibleSetDump.enable = True`; "
    "otherwise `available` is false and `reason` says why."
)
# Why there is no answer, for the two cases this module finds itself.
_NO_IMAGE = "The game answered without the image of its frame, so nothing says which meshes are on screen. Ask again."
_NO_PROJECT = (
    "No project with a capture is open in the Toolkit, so the game's meshes have no prims to give. "
    "Open the project of the game that is running."
)


async def get_meshes_in_view(
    region: Annotated[
        Region | None,
        Field(
            description=(
                "The part of the screen to list, with the screen in thirds each way. `left`, `right`, `top` and "
                "`bottom` are each a whole third. Any name `where` gives, such as `center`, `top left` or "
                "`middle right`, is that ninth. Omit it for the whole screen."
            )
        ),
    ] = None,
    limit: Annotated[int, Field(description="Maximum number of meshes to return", ge=1)] = 25,
) -> VisibleSetResponseModel:
    """
    Ask the running game what its frame shows and resolve each mesh against the open project.

    Args:
        region: The part of the screen to list, or None for all of it.
        limit: Maximum number of meshes to return.

    Returns:
        The mesh under the crosshair and the meshes the frame shows, or `available: false` with a reason when the
        game gave no usable answer or no project is open.
    """
    async with _request_lock:
        # Off the event loop: the wait lasts until the game has rendered a few frames.
        exchange = asyncio.ensure_future(asyncio.to_thread(_ask_game))
        try:
            snapshot, reason, image = await asyncio.shield(exchange)
        except asyncio.CancelledError:
            # Cancelling the wait does not stop the worker, which still uses the runtime's files, so the next request
            # stays locked out until the worker is done.
            await outlast_cancellation(exchange)
            raise
    if snapshot is None:
        return VisibleSetResponseModel(available=False, reason=reason)
    if snapshot.get("schemaVersion") != _SCHEMA_VERSION:
        return _mismatch(f"uses schema version {snapshot.get('schemaVersion')}, not {_SCHEMA_VERSION}")
    try:
        # Validated once here, so nothing that reads the answer below has to check a value again.
        answer = SnapshotModel.model_validate(snapshot)
    except ValidationError as error:
        return _invalid(error)
    if image is None:
        # The runtime answers without the image when its read-back of the frame does not land in twenty frames.
        return VisibleSetResponseModel(available=False, reason=_NO_IMAGE)
    # Off the event loop too: counting the pixels of a 4K image takes about 200 milliseconds.
    counts = await asyncio.to_thread(_count_drawn, image)
    # Read together and only now, so a project closed or switched during the waits above is not half of the answer.
    capture = LayerManagerCore(context_name=_CONTEXT_NAME).get_layer_of_type(LayerType.capture)
    stage = omni.usd.get_context(_CONTEXT_NAME).get_stage()
    if capture is None or stage is None:
        # Without a capture no mesh has a prim, which is all the answer is for.
        return VisibleSetResponseModel(available=False, reason=_NO_PROJECT)
    return _build_response(answer, counts, capture, stage, region, limit)


def add_runtime_tools(server: FastMCP) -> None:
    """
    Register the tools that ask the running game rather than the Toolkit's REST routes.

    Args:
        server: The server to add the tools to. Mounted under the `remix` namespace, it names them `remix_<name>`.
    """
    server.tool(get_meshes_in_view, description=_DESCRIPTION)
