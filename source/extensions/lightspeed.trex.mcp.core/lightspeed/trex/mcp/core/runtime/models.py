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

__all__ = ["PLACES", "STABLE_FRAMES", "Caveat", "Region", "VisibleMeshModel", "VisibleSetResponseModel"]

from typing import Literal, get_args

from pydantic import BaseModel, Field

# An instance the renderer has kept this many frames, about a second in Portal, is unlikely to vanish on the next look.
STABLE_FRAMES = 100
# The screen in thirds each way, row by row from the top left: the nine places a mesh is named by.
_Place = Literal[
    "top left",
    "top middle",
    "top right",
    "middle left",
    "center",
    "middle right",
    "bottom left",
    "bottom middle",
    "bottom right",
]
PLACES = get_args(_Place)
# A part of the screen to ask about: every place whose name has the region's words. `left` is the three places of the
# left third, `top` those of the top third, and each name in `PLACES` is that one place.
Region = Literal[Literal["left", "right", "top", "bottom"], _Place]
Caveat = Literal["player", "unstable_hash", "not_in_capture", "not_in_project"]


# A value copied from the runtime's snapshot keeps the runtime's name for it, and each description names the member of
# the snapshot its value comes from, as dxvk-remix `documentation/AgenticRemix.md` spells it. A prim of the open
# project has no such member: it keeps the Toolkit's word.
class VisibleMeshModel(BaseModel):
    """One mesh the running game draws, with the prims of the open project that stand for it."""

    instance_id: int | None = Field(
        description=(
            "The runtime's `instance.instanceId`: the renderer's id for this mesh, which holds for as long as the "
            "game keeps drawing it. None for a mesh the renderer creates itself."
        )
    )
    mesh_hash: str = Field(
        description="The runtime's `instance.hashInfo.meshHash`, in the upper case that capture prim names use"
    )
    material_hash: str = Field(
        description="The runtime's `instance.hashInfo.materialHash`, in the upper case that capture prim names use"
    )
    where: str | None = Field(
        description=(
            f"The ninths of the screen that show the mesh, of {', '.join(PLACES)}: the one holding most of what is "
            "drawn of it, then each one holding more than half as much. Counted from the pixels that the runtime's "
            "surface-index image (`surfaceImage`) gives the mesh's `screen.surfaces`."
        )
    )
    at: list[float] | None = Field(
        description=(
            "The middle of the runtime's `screen.drawn.rectNdc`, the box around what is drawn of the mesh, as "
            "[x, y] from -1 to 1 with the crosshair at [0, 0], +x right and +y up. For a mesh drawn in scattered "
            "patches, `where` says more."
        )
    )
    coverage: float = Field(
        description=(
            "The fraction of the frame, or of the requested `region`, where this mesh is the first surface the "
            "camera sees, from 0 to 1. Rounded up at the fourth decimal, so a mesh that shows is never 0. Counted in "
            "the surface-index image, as `where` is."
        )
    )
    distance: float | None = Field(
        description=(
            "The runtime's `screen.distance`: from the camera to the middle of the mesh's bounding box, in game units"
        )
    )
    instance_prim: str | None = Field(
        description=(
            "The prim to select or tag: of the instances of the mesh that the capture holds, the one nearest where "
            "the game draws it now, which is the position in the runtime's `instance.transform.world`. That is "
            "another instance when the capture does not hold this one. None when the capture does not hold the "
            "mesh."
        )
    )
    mesh_prim: str | None = Field(
        description=(
            "The capture mesh prim, which `mesh_hash` names and every instance of the mesh shares: the prim to "
            "replace the model of or add a light to. None when the capture does not hold the mesh."
        )
    )
    material_prim: str | None = Field(
        description=(
            "The material the mesh is drawn with, whose edit shows on everything that uses it: the material that "
            "`replacement_prim_path` binds when the open project defines it, otherwise the capture material that "
            "`material_hash` names. A replacement mesh with several materials comes as several meshes with one "
            "`replacement_prim_path`: this is then the material of the mesh as a whole, and each part can be drawn "
            "with its own. None when the capture does not hold the material. It can be set for a mesh the capture "
            "does not hold."
        )
    )
    replacement_prim_path: str | None = Field(
        description=(
            "The runtime's `instance.replacement.primPath`: the mesh prim of a mod's replacement that the game "
            "draws in place of the mesh. Its path holds the names the replacement's asset gives its prims. None "
            "when the game draws its own mesh, which a mod can keep while it changes something else."
        )
    )
    tags: list[str] = Field(
        default_factory=list,
        description=(
            "The names of the open project's tags that hold `instance_prim`, `mesh_prim` or a prim under either, such "
            "as the instance's `mesh` prim. Empty when no tag holds any of them."
        ),
    )
    # Most meshes have no category, and an empty list written on each of them would tell the agent nothing.
    categories: list[str] = Field(
        default_factory=list,
        exclude_if=lambda categories: not categories,
        description=(
            "The runtime's `instance.categoryFlags`, as the name of each Remix category the game draws the mesh "
            "with, such as `decal_Static` or `particle`: its `remix_category:*` attribute without the namespace. "
            "Left out of a mesh that has none."
        ),
    )
    caveats: list[Caveat] = Field(
        description=(
            "What limits acting on the mesh. `player`: the player's own model, by the runtime's "
            "`instance.flags.isPlayerModel`, its `instance.viewModel.isViewModel` or a player category. "
            f"`unstable_hash`: the runtime's `instance.ageFrames` is under {STABLE_FRAMES}, so the renderer made it "
            "moments ago and it may be gone on the next look. A mesh whose hash is unstable shows this way when the "
            "renderer recreates it every frame, as it does a particle; a mesh the game only just began to draw "
            "shows this way too, until a later look. `not_in_capture`: the open project's capture has no prim for "
            "the mesh, so it cannot be selected or tagged. `not_in_project`: the open project does not define "
            "`replacement_prim_path`, and it cannot edit a prim it does not define; `material_prim` is then the "
            "game's own material, which the replacement may not use. A possible reason is that the game loaded "
            "different mod layers than the open project contains: files it does not include, or other versions of "
            "them."
        )
    )


class VisibleSetResponseModel(BaseModel):
    """What the running game shows, as `get_meshes_in_view` returns it."""

    available: bool = Field(
        description="Whether there is an answer: the running game answered and a project with a capture is open"
    )
    reason: str | None = Field(
        default=None, description="Why no answer is available, with what to do about it when something can be done"
    )
    center_hit: VisibleMeshModel | None = Field(
        default=None,
        description=(
            "The runtime's `center.hit`: the mesh under the crosshair, which is the first surface the camera sees "
            "there, so through glass it is the glass. None when the crosshair is on no geometry, such as sky."
        ),
    )
    meshes: list[VisibleMeshModel] = Field(
        default_factory=list,
        description=(
            "Those of the runtime's `instances` that the frame shows, or shows in the requested `region`, the ones "
            "filling most of it first. The player's own model is left out."
        ),
    )
    left_out: int = Field(
        default=0,
        description="The number of meshes the request matches that `meshes` does not hold, because of `limit`",
    )
    truncated: int = Field(
        default=0,
        description=(
            "The number of possibly visible first-hit meshes the game left off its own list (its `totalInstances` "
            "past `rtx.visibleSetDump.maxInstances`). No `limit` returns them: raising that option in the game's "
            "rtx.conf does."
        ),
    )
