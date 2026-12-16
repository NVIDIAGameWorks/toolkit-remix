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

__all__ = ("TestGetMeshesInView",)

import asyncio
import contextlib
import itertools
import json
import os
import re
import struct
import tempfile
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from unittest import mock

import fastmcp
import omni.usd
from lightspeed.trex.mcp.core.code_mode import enable_code_mode
from lightspeed.trex.mcp.core.runtime import transport, visible_set
from omni.flux.custom_tags.core import CustomTagsCore
from omni.flux.utils.tests.context_managers import open_test_project
from omni.flux.utils.widget.resources import get_test_data
from omni.kit.test import AsyncTestCase
from omni.kit.test_suite.helpers import open_stage
from pxr import Usd

from .helpers import remix_tools, skills_dir

_TOOL = "remix_get_meshes_in_view"

# A mesh and its material from the fixture project's capture layer.
_CAPTURE_MESH_HASH = "0AB745B8BEE1F16B"
_CAPTURE_MATERIAL_HASH = "BC868CE5A075ABB1"
_CAPTURE_MESH = f"/RootNode/meshes/mesh_{_CAPTURE_MESH_HASH}"
_CAPTURE_MATERIAL = f"/RootNode/Looks/mat_{_CAPTURE_MATERIAL_HASH}"
_CAPTURE_INSTANCE = f"/RootNode/instances/inst_{_CAPTURE_MESH_HASH}_0"
# A fixture capture mesh with three instances, captured at x = 0, 150 and 300.
_MULTI_INSTANCE_MESH_HASH = "BAC90CAA733B0859"
_UNCAPTURED_HASH = "1111111111111111"
_PROJECT = "usd/project_example/combined.usda"
# The width and height of the runtime's surface-index image, whose places are each 40 by 20 pixels.
_SIZE = (120, 60)
# The value of an image pixel that shows no geometry.
_NO_HIT = 0x1FFFFF
# Where the frame drew a mesh, as the left, top, right and bottom pixels of the box it fills in the image.
# Around the crosshair.
_CENTER_DRAWN = (50, 25, 70, 35)
# All of the top middle place and three quarters of the top left one.
_TOP_DRAWN = (10, 0, 80, 20)
# A quarter of the left third's middle, and of the right third's.
_LEFT_DRAWN = (20, 20, 40, 30)
_RIGHT_DRAWN = (80, 20, 100, 30)
# The bottom third and half the third above it, so each bottom place holds twice what each middle one does.
_FLOOR_DRAWN = (0, 30, 120, 60)
# A corner of the top right place.
_PLAYER_DRAWN = (100, 0, 120, 10)
# The replacement the fixture project's mod layer defines for the multi-instance mesh: one of its meshes with the
# material that mesh binds, and an override the layer keeps under it for a prim no layer defines.
_PROJECT_REPLACEMENT = f"/RootNode/meshes/mesh_{_MULTI_INSTANCE_MESH_HASH}/ref_c89e0497f4ff4dc4a7b70b79c85692da"
_PROJECT_REPLACEMENT_MESH = f"{_PROJECT_REPLACEMENT}/XForms/Root/Cube"
_PROJECT_REPLACEMENT_MATERIAL = f"{_PROJECT_REPLACEMENT}/XForms/Looks/CubeMaterial"
_PROJECT_OVERRIDE = f"{_PROJECT_REPLACEMENT}/Cube"
# A replacement no layer of the project holds.
_OTHER_MOD_REPLACEMENT = f"/RootNode/meshes/mesh_{_CAPTURE_MESH_HASH}/ref_toilet/mesh"
# The runtime's `WorldUI`, `Particle` and `ThirdPersonPlayerModel` bits of `categoryFlags`.
_WORLD_UI = 1 << 0
_PARTICLE = 1 << 10
_PLAYER_MODEL = 1 << 19
# What every request asks for, as the runtime reads it: Standard detail (2) in the second byte, and in the first the
# flags for only what the camera sees (1) and the surface-index image (2). It is written out rather than built from the
# transport's constants, so that a change to one of those fails the tests.
_REQUEST = 0x203
# How long a test waits for a signal that has to come, so that a tool that never sends it fails the test rather than
# hanging it.
_SIGNAL_TIMEOUT_S = 5.0
_file_numbers = itertools.count()


def _translation(x: float, y: float, z: float) -> list[float]:
    """Build a world transform in the runtime's column-major layout that only translates."""
    return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0]


def _instance(
    mesh_hash: str, material_hash: str, distance: float, drawn: tuple[int, int, int, int] | None = None, **overrides
) -> dict:
    """
    Build one entry in the runtime's wire format.

    `drawn` is the box of image pixels the frame drew the instance in, which `_snapshot` paints with the instance's
    surfaces. `overrides` set the members the tool reads, by their wire names.
    """
    values = {"instanceId": 7, "ageFrames": 412, "categoryFlags": 0}
    values.update(overrides)
    instance = {
        "instanceId": values["instanceId"],
        "ageFrames": values["ageFrames"],
        "hashInfo": {"meshHash": mesh_hash.lower(), "materialHash": material_hash.lower()},
        "replacement": {"replaced": "replacementPrimPath" in values},
        "flags": {"isPlayerModel": values.get("isPlayerModel", False)},
        "viewModel": {"isViewModel": values.get("isViewModel", False)},
        "categoryFlags": values["categoryFlags"],
    }
    if "replacementPrimPath" in values:
        instance["replacement"]["primPath"] = values["replacementPrimPath"]
    if "world" in values:
        instance["transform"] = {"world": values["world"]}
    entry = {"instance": instance, "screen": {"distance": distance}}
    if drawn is not None:
        entry["_drawn"] = drawn
    return entry


def _snapshot(
    *instances: dict,
    image_dir: str | None = None,
    hit: dict | None = None,
    cut: int = 0,
    schema_version: int = 1,
) -> dict:
    """
    Build the runtime's snapshot of a frame.

    With `image_dir`, the runtime read the frame back: the surface-index image is saved in that folder with each
    instance's `drawn` box painted in, each instance names its surfaces and says where it is drawn, and `center`
    names `hit`, the one of `instances` under the crosshair, or nothing for a crosshair on sky. Without it the
    read-back never landed, and the runtime writes none of that. `cut` is how many more instances the runtime
    listed than its own cap let it write.
    """
    entries = []
    width, height = _SIZE
    pixels = [_NO_HIT] * (width * height)
    for instance in instances:
        entry = {key: value for key, value in instance.items() if key != "_drawn"}
        if image_dir is not None:
            left, top, right, bottom = instance.get("_drawn", (0, 0, 0, 0))
            # An instance has several surfaces, whose numbers are not its id. Its rows alternate between two.
            surfaces = [100 + instance["instance"]["instanceId"], 200 + instance["instance"]["instanceId"]]
            for y in range(top, bottom):
                pixels[y * width + left : y * width + right] = [surfaces[y % 2]] * (right - left)
            drawn = {"pixels": (right - left) * (bottom - top)}
            if drawn["pixels"]:
                drawn["rectNdc"] = [
                    2 * left / width - 1,
                    1 - 2 * bottom / height,
                    2 * right / width - 1,
                    1 - 2 * top / height,
                ]
            entry["screen"] = {**entry["screen"], "drawn": drawn, "surfaces": surfaces}
        entries.append(entry)
    snapshot = {
        "schemaVersion": schema_version,
        "frameId": 42,
        "totalInstances": len(entries) + cut,
        "instances": entries,
    }
    if image_dir is not None:
        snapshot["center"] = {"hit": entries[instances.index(hit)]} if hit else {}
        image = Path(image_dir) / f"surface-index-{next(_file_numbers)}.bin"
        image.write_bytes(struct.pack(f"<II{len(pixels)}I", width, height, *pixels))
        snapshot["surfaceImage"] = {"path": str(image), "headerBytes": 8, "noHit": _NO_HIT}
    return snapshot


def _skill_blocks() -> list[str]:
    """The runtime skill's Python blocks, in the order its SKILL.md gives them."""
    text = (skills_dir() / "rtx-remix-modding-runtime" / "SKILL.md").read_text(encoding="utf-8")
    return re.findall(r"```python\n(.*?)```", text, re.DOTALL)


class _Game:
    """
    A running game, as far as the tool can tell through Windows.

    It replaces only the transport's three Windows calls: finding the game's request window, finding its log and
    posting a request. The game answers a posted request as the runtime does, by writing its snapshot file and naming
    it in the log, so the tool's own request, log tailing and file reads run for real.
    """

    def __init__(
        self,
        folder: str,
        snapshot: dict | bytes | None,
        answer: dict | list | None = None,
        has_window: bool = True,
        refusal: object = None,
        hold: threading.Event | None = None,
    ):
        """
        Args:
            folder: Where the game keeps its log and its snapshot file.
            snapshot: What the game writes to its snapshot file: a snapshot, which gets the id of the request it
                answers unless it holds one, raw bytes, or None to write no file.
            answer: What the game logs instead of naming its snapshot file.
            has_window: Whether the game's request window exists, as it does while the game runs.
            refusal: What posting a request does instead of reaching the game: an exception to raise, or a function
                whose value is returned.
            hold: An event the game waits for before it answers, so a test can act while a request is in flight.
        """
        number = next(_file_numbers)
        self.__log = Path(folder) / f"remix-dxvk-{number}.log"
        self.__log.write_text("", encoding="utf-8")
        self.__file = Path(folder) / f"remix-visible-set-{number}.json"
        self.__snapshot = snapshot
        self.__answer = answer
        self.__has_window = has_window
        self.__refusal = refusal
        self.__hold = hold
        # The flags and the detail level of each request the game received.
        self.requests: list[int] = []
        # Set once a request has reached the game.
        self.received = threading.Event()

    def __post(self, _hwnd: int, wparam: int) -> bool:
        request_id = wparam & 0xFFFFFFFF
        self.requests.append(wparam >> 32)
        self.received.set()
        if self.__hold is not None:
            # Bounded, so a test that never releases the game fails rather than hangs.
            self.__hold.wait(timeout=10)
        if isinstance(self.__snapshot, dict):
            self.__file.write_text(json.dumps({"requestId": request_id, **self.__snapshot}), encoding="utf-8")
        elif self.__snapshot is not None:
            self.__file.write_bytes(self.__snapshot)
        answer = json.dumps({"file": str(self.__file)} if self.__answer is None else self.__answer)
        with open(self.__log, "a", encoding="utf-8", newline="") as log:
            log.write(f"[12:00:00.000] info:  RemixVisibleSet id={request_id} {answer}\n")
        return True

    def running(self) -> contextlib.AbstractContextManager:
        """Stand the game in for the transport's Windows calls."""
        return mock.patch.multiple(
            transport,
            _find_trigger_window=mock.Mock(return_value=1 if self.__has_window else None),
            _find_log_path=mock.Mock(return_value=str(self.__log)),
            _post_request=mock.Mock(side_effect=self.__refusal or self.__post),
        )


class _WatchedLock(asyncio.Lock):
    """The tool's request lock, which also says when a caller has had to wait for it."""

    def __init__(self):
        super().__init__()
        self.waited = asyncio.Event()

    async def acquire(self) -> bool:
        if self.locked():
            self.waited.set()
        return await super().acquire()


class TestGetMeshesInView(AsyncTestCase):
    """The `remix_get_meshes_in_view` tool over the fixture project's capture, against a game that `_Game` plays."""

    async def setUp(self):
        self.context = omni.usd.get_context()
        await open_stage(get_test_data(_PROJECT))
        self.mcp = remix_tools()
        self.temp_dir = tempfile.TemporaryDirectory()

    async def tearDown(self):
        self.mcp = None
        self.temp_dir.cleanup()

        if self.context.can_close_stage():
            await self.context.close_stage_async()

        self.context = None

    def __frame(self, *instances: dict, **members) -> dict:
        """The snapshot of a frame the runtime read back, with its image in the test's folder."""
        return _snapshot(*instances, image_dir=self.temp_dir.name, **members)

    def __game(self, game: _Game | dict | bytes | None, **behavior) -> _Game:
        """`game` itself, or a game that answers with the snapshot given and keeps its files in the test's folder."""
        return game if isinstance(game, _Game) else _Game(self.temp_dir.name, game, **behavior)

    async def __call(self, game: _Game | dict, **arguments) -> dict:
        """Call the tool as an MCP client does, against `game` or a game that answers with the snapshot given."""
        with self.__game(game).running():
            async with fastmcp.Client(self.mcp) as client:
                return (await client.call_tool(_TOOL, arguments)).structured_content

    @contextlib.asynccontextmanager
    async def __code_mode(self, game: _Game) -> AsyncIterator[Callable[[str], Awaitable[dict]]]:
        """Serve code mode against `game`, as an agent uses it. The value runs one block and returns its result."""
        stop_sandbox = enable_code_mode(self.mcp)
        try:
            with game.running():
                async with fastmcp.Client(self.mcp) as client:

                    async def execute(code: str) -> dict:
                        return (await client.call_tool("execute", {"code": code})).data

                    yield execute
        finally:
            await stop_sandbox()

    def __selection(self) -> list[str]:
        """The prims selected in the Toolkit."""
        return [str(path) for path in self.context.get_selection().get_selected_prim_paths()]

    async def test_get_meshes_in_view_skill_block_selects_the_mesh_under_the_crosshair(self):
        """The skill's first block as written, from the request to the game to the Toolkit's selection."""
        # Arrange
        hit = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _CENTER_DRAWN)
        game = self.__game(self.__frame(hit, hit=hit))
        look_and_select, _ = _skill_blocks()

        # Act
        async with self.__code_mode(game) as execute:
            result = await execute(look_and_select)

        # Assert
        # The block found the mesh as prims of the project and selected its instance.
        found = result["found"]
        self.assertEqual(result["selected"], _CAPTURE_INSTANCE)
        self.assertEqual((found["mesh_prim"], found["material_prim"]), (_CAPTURE_MESH, _CAPTURE_MATERIAL))
        self.assertEqual(self.__selection(), [_CAPTURE_INSTANCE])

    async def test_get_meshes_in_view_skill_block_lists_a_region_whose_prims_the_next_block_acts_on(self):
        """The skill's second block as written lists the left of the screen; the agent's next block acts on it."""
        # Arrange
        # A mesh on the left and a floor. Two more meshes are in view behind them, and the frame shows nothing of them.
        game = self.__game(
            self.__frame(
                _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _LEFT_DRAWN, instanceId=8),
                _instance(_UNCAPTURED_HASH, _CAPTURE_MATERIAL_HASH, 4.0, _FLOOR_DRAWN, instanceId=9),
                _instance(_UNCAPTURED_HASH, _CAPTURE_MATERIAL_HASH, 5.0, instanceId=10),
                _instance(_UNCAPTURED_HASH, _CAPTURE_MATERIAL_HASH, 6.0, instanceId=11),
            )
        )
        _, look = _skill_blocks()

        # Act
        async with self.__code_mode(game) as execute:
            listed = await execute(look)
            # The agent reads the meshes, picks the one in the middle of the left and selects its prim.
            (picked,) = [mesh for mesh in listed["meshes"] if mesh["where"] == "middle left"]
            arguments = {"prim_paths": [picked["instance_prim"]]}
            await execute(f'return await call_tool("remix_set_selection", {arguments})')

        # Assert
        # The left third shows two meshes, the one filling most of it first, each with what the Toolkit takes. The
        # two that nothing shows are not listed.
        self.assertEqual(
            [(mesh["instance_id"], mesh["where"], mesh["instance_prim"]) for mesh in listed["meshes"]],
            [(9, "bottom left, bottom middle, bottom right", None), (8, "middle left", _CAPTURE_INSTANCE)],
        )
        self.assertEqual(listed["left_out"], 0)
        self.assertEqual(self.__selection(), [_CAPTURE_INSTANCE])
        # Acting on the prims needed no second look at the game.
        self.assertEqual(game.requests, [_REQUEST])

    async def test_get_meshes_in_view_lists_what_the_frame_shows_as_prims_of_the_project(self):
        # Arrange
        # The nearest mesh is in view and the frame shows nothing of it, as of one behind a wall. The player's own
        # model is drawn, and the runtime's cap cut three more instances.
        game = self.__game(
            self.__frame(
                _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 1.0, instanceId=1),
                _instance(
                    _UNCAPTURED_HASH,
                    _CAPTURE_MATERIAL_HASH,
                    2.0,
                    _TOP_DRAWN,
                    instanceId=2,
                    categoryFlags=_WORLD_UI | _PARTICLE,
                ),
                _instance(
                    _MULTI_INSTANCE_MESH_HASH,
                    _CAPTURE_MATERIAL_HASH,
                    3.0,
                    _RIGHT_DRAWN,
                    instanceId=3,
                    # The capture holds this mesh at x = 0, 150 and 300, and the game draws it at x = -290: a capture
                    # that negates x, as one of a game with a left-handed camera does, holds it nearest x = 300.
                    world=_translation(-290.0, 0.0, 0.0),
                ),
                _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 4.04, _FLOOR_DRAWN, instanceId=4),
                _instance(
                    "AAAAAAAAAAAAAAAA",
                    _CAPTURE_MATERIAL_HASH,
                    5.0,
                    _PLAYER_DRAWN,
                    instanceId=5,
                    categoryFlags=_PLAYER_MODEL,
                ),
                cut=3,
            )
        )

        # Act
        # One game is asked four times, each a different way to narrow what is listed.
        shown = await self.__call(game)
        on_the_left = await self.__call(game, region="left")
        in_the_corner = await self.__call(game, region="top left")
        first = await self.__call(game, limit=1)
        # A frame whose every listed mesh shows, of which the runtime's cap cut two more.
        capped = await self.__call(
            self.__frame(_instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 1.0, _CENTER_DRAWN), cut=2)
        )

        # Assert
        # The frame shows three meshes, most of it first, and nothing under the crosshair. The mesh it shows nothing
        # of, the player's model and what the runtime cut, which it shows nothing of either, are not counted.
        floor, top, right = shown["meshes"]
        self.assertEqual([mesh["instance_id"] for mesh in shown["meshes"]], [4, 2, 3])
        self.assertEqual((shown["center_hit"], shown["left_out"], shown["truncated"]), (None, 0, 0))
        self.assertEqual(
            [floor[key] for key in ("where", "at", "coverage", "distance")],
            ["bottom left, bottom middle, bottom right", [0.0, -0.5], 0.5, 4.0],
        )
        self.assertEqual((floor["mesh_hash"], floor["material_hash"]), (_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH))
        self.assertEqual(
            [floor[key] for key in ("instance_prim", "mesh_prim", "material_prim", "replacement_prim_path", "caveats")],
            [_CAPTURE_INSTANCE, _CAPTURE_MESH, _CAPTURE_MATERIAL, None, []],
        )
        # A mesh is named by the place that holds most of it, then by one that holds more than half as much.
        self.assertEqual((top["where"], top["at"]), ("top middle, top left", [-0.25, 0.67]))
        # A mesh the capture lacks has no prim to select, and still has its material's.
        self.assertEqual(
            [top[key] for key in ("instance_prim", "mesh_prim", "material_prim", "caveats")],
            [None, None, _CAPTURE_MATERIAL, ["not_in_capture"]],
        )
        # A mesh names its categories, and one that has none does not carry the field.
        self.assertEqual(top["categories"], ["world_ui", "particle"])
        self.assertNotIn("categories", floor)
        # Of a mesh's capture instances, the one captured nearest where the game draws it is the one to select, in
        # the mirrored space of the capture.
        self.assertEqual(
            (right["where"], right["instance_prim"]),
            ("middle right", f"/RootNode/instances/inst_{_MULTI_INSTANCE_MESH_HASH}_2"),
        )
        # A region lists only what it shows, by how much of it each mesh fills.
        self.assertEqual(
            [(mesh["instance_id"], mesh["coverage"]) for mesh in on_the_left["meshes"]], [(4, 0.5), (2, 0.25)]
        )
        # A ninth of the screen is a region too: the top left one shows one mesh, which fills three quarters of it.
        self.assertEqual([(mesh["instance_id"], mesh["coverage"]) for mesh in in_the_corner["meshes"]], [(2, 0.75)])
        self.assertEqual(([mesh["instance_id"] for mesh in first["meshes"]], first["left_out"]), ([4], 2))
        # The runtime's cap keeps the meshes that show first, so when all it kept show, what it cut may show too. It
        # is counted apart from the matches past `limit`, which no `limit` would return.
        self.assertEqual((capped["left_out"], capped["truncated"]), (0, 2))
        # Every request asked the game for the same frame: what the camera sees, with its image.
        self.assertEqual(game.requests, [_REQUEST] * 4)

    async def test_get_meshes_in_view_center_hit_says_what_limits_acting_on_the_mesh_under_the_crosshair(self):
        # Arrange
        def drawn(mesh_hash: str, **members) -> dict:
            """A mesh the frame draws under the crosshair."""
            return _instance(mesh_hash, _CAPTURE_MATERIAL_HASH, 3.0, _CENTER_DRAWN, **members)

        # For each case: the mesh under the crosshair, and the fields of `center_hit` it must give.
        cases = {
            "the game's own mesh, in the capture": (
                drawn(_CAPTURE_MESH_HASH),
                {
                    "where": "center",
                    "coverage": 0.0278,
                    "instance_prim": _CAPTURE_INSTANCE,
                    "replacement_prim_path": None,
                    "caveats": [],
                },
            ),
            # The project can edit what is drawn, through the material the replacement's mesh binds.
            "replacement the project defines": (
                drawn(_MULTI_INSTANCE_MESH_HASH, replacementPrimPath=_PROJECT_REPLACEMENT_MESH),
                {
                    "replacement_prim_path": _PROJECT_REPLACEMENT_MESH,
                    "material_prim": _PROJECT_REPLACEMENT_MATERIAL,
                    "caveats": [],
                },
            ),
            # In the project such a replacement inherits the capture mesh prim's material, which the game does not
            # draw it with: it keeps the material of the game's draw, which this capture does not hold.
            "replacement that binds no material": (
                _instance(
                    _MULTI_INSTANCE_MESH_HASH,
                    _UNCAPTURED_HASH,
                    3.0,
                    _CENTER_DRAWN,
                    replacementPrimPath=_PROJECT_REPLACEMENT,
                ),
                {"replacement_prim_path": _PROJECT_REPLACEMENT, "material_prim": None, "caveats": []},
            ),
            "replacement the project only overrides": (
                drawn(_MULTI_INSTANCE_MESH_HASH, replacementPrimPath=_PROJECT_OVERRIDE),
                {
                    "replacement_prim_path": _PROJECT_OVERRIDE,
                    "material_prim": _CAPTURE_MATERIAL,
                    "caveats": ["not_in_project"],
                },
            ),
            "replacement from layers the project lacks": (
                drawn(_CAPTURE_MESH_HASH, replacementPrimPath=_OTHER_MOD_REPLACEMENT),
                {
                    "instance_prim": _CAPTURE_INSTANCE,
                    "replacement_prim_path": _OTHER_MOD_REPLACEMENT,
                    "material_prim": _CAPTURE_MATERIAL,
                    "caveats": ["not_in_project"],
                },
            ),
            # A mod that keeps the game's mesh has the runtime name that mesh as the prim it draws, under the hash
            # the mod knows it by, which an older hash rule can make another one.
            "the game's own mesh, kept by a mod": (
                drawn(_CAPTURE_MESH_HASH, replacementPrimPath=f"/RootNode/meshes/mesh_{_UNCAPTURED_HASH}/mesh"),
                {"instance_prim": _CAPTURE_INSTANCE, "replacement_prim_path": None, "caveats": []},
            ),
            "mesh the capture lacks": (
                drawn(_UNCAPTURED_HASH),
                {"instance_prim": None, "mesh_prim": None, "caveats": ["not_in_capture"]},
            ),
            "mesh made a few frames ago": (drawn(_CAPTURE_MESH_HASH, ageFrames=4), {"caveats": ["unstable_hash"]}),
            "the player's view model": (drawn(_CAPTURE_MESH_HASH, isViewModel=True), {"caveats": ["player"]}),
            # The runtime's own flag is enough: no category need say so.
            "the player's model by the runtime's flag": (
                drawn(_CAPTURE_MESH_HASH, isPlayerModel=True),
                {"caveats": ["player"]},
            ),
            "the player's third-person model": (
                drawn(_CAPTURE_MESH_HASH, categoryFlags=_PLAYER_MODEL),
                {"categories": ["third_person_player_model"], "caveats": ["player"]},
            ),
        }

        for name, (mesh, expected) in cases.items():
            with self.subTest(name):
                # Act
                # The game answers with the mesh under its crosshair, and the tool says what the Toolkit can do.
                response = await self.__call(self.__frame(mesh, hit=mesh))

                # Assert
                # Only the fields the case names are compared.
                self.assertEqual({key: response["center_hit"][key] for key in expected}, expected)

    async def test_get_meshes_in_view_names_the_tags_that_hold_a_mesh_or_a_prim_under_it(self):
        # Arrange
        # One tag holds the `mesh` prim under an instance rather than the instance, one the mesh that every instance
        # shares, and one the first instance of another mesh.
        async with open_test_project(_PROJECT):
            tags_core = CustomTagsCore()
            for name, prims in {
                "door": [f"{_CAPTURE_INSTANCE}/mesh"],
                "metal": [_CAPTURE_MESH],
                "elsewhere": [f"/RootNode/instances/inst_{_MULTI_INSTANCE_MESH_HASH}_0"],
            }.items():
                tags_core.add_prims_to_tag(prims, tags_core.get_tag_path(tags_core.create_tag(name)))
            # A tag on a prim that no longer exists, and one that excludes the prim it includes, hold nothing.
            stage = omni.usd.get_context().get_stage()
            gone = Usd.CollectionAPI.GetCollection(stage, tags_core.get_tag_path(tags_core.create_tag("gone")))
            gone.GetIncludesRel().AddTarget(f"{_CAPTURE_INSTANCE}/mesh/gone")
            excluded = Usd.CollectionAPI.GetCollection(stage, tags_core.get_tag_path(tags_core.create_tag("excluded")))
            excluded.GetIncludesRel().AddTarget(f"{_CAPTURE_INSTANCE}/mesh")
            excluded.GetExcludesRel().AddTarget(f"{_CAPTURE_INSTANCE}/mesh")
            hit = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _CENTER_DRAWN, instanceId=1)
            # The game draws the other mesh where the capture holds its third instance, which no tag holds.
            other = _instance(
                _MULTI_INSTANCE_MESH_HASH,
                _CAPTURE_MATERIAL_HASH,
                4.0,
                _RIGHT_DRAWN,
                instanceId=2,
                world=_translation(-290.0, 0.0, 0.0),
            )

            # Act
            response = await self.__call(self.__frame(hit, other, hit=hit))

        # Assert
        self.assertEqual(response["center_hit"]["tags"], ["door", "metal"])
        self.assertEqual(
            [(mesh["instance_prim"], mesh["tags"]) for mesh in response["meshes"]],
            [(_CAPTURE_INSTANCE, ["door", "metal"]), (f"/RootNode/instances/inst_{_MULTI_INSTANCE_MESH_HASH}_2", [])],
        )

    async def test_get_meshes_in_view_no_project_open_returns_unavailable_with_reason(self):
        # Arrange
        # A new, empty stage stands in for a Toolkit with no project open.
        hit = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _CENTER_DRAWN)
        await self.context.new_stage_async()

        # Act
        # The game is running, but the Toolkit has no capture to give its meshes prims from.
        response = await self.__call(self.__frame(hit, hit=hit))

        # Assert
        self.assertEqual((response["available"], response["meshes"], response["center_hit"]), (False, [], None))
        self.assertIn("project", response["reason"])

    async def test_get_meshes_in_view_unusable_answers_return_unavailable_with_reason(self):
        # Arrange
        mesh = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 1.0, _CENTER_DRAWN)
        snapshot = self.__frame(mesh, hit=mesh)
        renamed = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 1.0)
        renamed["instance"]["ageFramesTotal"] = renamed["instance"].pop("ageFrames")
        numeric_hash = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 1.0)
        numeric_hash["instance"]["hashInfo"]["meshHash"] = 5
        null_screen = self.__frame(mesh)
        null_screen["instances"][0]["screen"] = None
        # For each case: the game, and a part of the reason that comes back.
        cases = {
            "no game": (self.__game(snapshot, has_window=False), "visibleSetDump"),
            "game closed while asked": (self.__game(snapshot, refusal=lambda *_: False), "closed"),
            "game run as administrator": (self.__game(snapshot, refusal=PermissionError), "administrator"),
            "snapshot not written": (self.__game(None, answer={"error": "disk full"}), "disk full"),
            "answer names no file": (self.__game(snapshot, answer=[]), "does not name a snapshot file"),
            "snapshot file missing": (self.__game(None), "could not be read"),
            "another request's snapshot": (self.__game({**snapshot, "requestId": 0}), "Another request"),
            "not json": (self.__game(b"{not json"), "not valid JSON"),
            "not utf-8": (self.__game(b"\xff\xfe"), "not valid JSON"),
            "future schema": (self.__game(self.__frame(mesh, schema_version=2)), "schema version 2"),
            "renamed required field": (self.__game(self.__frame(renamed)), "ageFrames` field"),
            # The runtime omits a member it has nothing for, so a null or a value of another shape is not its answer.
            "hash that is a number": (self.__game(self.__frame(numeric_hash)), "meshHash"),
            "screen written as null": (self.__game(null_screen), "instances.0.screen"),
            # Without the image nothing says what the frame shows.
            "frame not read back": (self.__game(_snapshot(mesh)), "image"),
        }

        for name, (game, reason) in cases.items():
            with self.subTest(name):
                # Act
                # The game is asked once, through an MCP client.
                response = await self.__call(game)

                # Assert
                # The tool answers, rather than raising, with what a person can do about it.
                self.assertFalse(response["available"])
                self.assertIn(reason, response["reason"])
                self.assertEqual((response["meshes"], response["center_hit"]), ([], None))

    async def test_get_meshes_in_view_malformed_image_metadata_returns_unavailable_and_leaves_open_files_alone(self):
        # Arrange
        drawn = _instance(_UNCAPTURED_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _TOP_DRAWN)
        valid = self.__frame(drawn)
        cut_off = Path(self.temp_dir.name) / "cut-off.bin"
        cut_off.write_bytes(struct.pack("<II2I", *_SIZE, 7, 7))
        # `open()` takes the number of an open file for the file itself, and closes it when done.
        descriptor = os.open(valid["surfaceImage"]["path"], os.O_RDONLY)
        cases = {
            "path that is an open file's number": {"path": descriptor},
            "header size that is infinite": {"headerBytes": float("inf")},
            "image that holds too few pixels": {"path": str(cut_off)},
        }

        try:
            for name, change in cases.items():
                with self.subTest(name):
                    # Act
                    # The game names an image the tool must not read.
                    response = await self.__call({**valid, "surfaceImage": {**valid["surfaceImage"], **change}})

                    # Assert
                    # An image that cannot be read is no image, so there is no answer.
                    self.assertEqual((response["available"], response["meshes"]), (False, []))
            # The file the first snapshot named by number is still open.
            self.assertTrue(os.fstat(descriptor))
        finally:
            os.close(descriptor)

    async def test_get_meshes_in_view_cancelled_request_keeps_the_next_one_waiting_for_its_worker(self):
        # Arrange
        # A game that holds its answer back, so the first request can be cancelled while its worker waits for it, and
        # a request lock that says when the second request has to wait for it.
        answering = threading.Event()
        mesh = _instance(_CAPTURE_MESH_HASH, _CAPTURE_MATERIAL_HASH, 3.0, _CENTER_DRAWN)
        game = self.__game(self.__frame(mesh), hold=answering)
        lock = _WatchedLock()

        # Act
        # The tool is called directly, since a cancelled MCP call cannot be told apart from a finished one.
        with game.running(), mock.patch.object(visible_set, "_request_lock", lock):
            first = asyncio.ensure_future(visible_set.get_meshes_in_view())
            # The first request has reached the game, which holds its answer back.
            await asyncio.to_thread(game.received.wait, _SIGNAL_TIMEOUT_S)
            first.cancel()
            second = asyncio.ensure_future(visible_set.get_meshes_in_view())
            # The second request has reached the lock. Without the first one's worker holding it, the request would
            # pass straight through, and this wait would time out.
            await asyncio.wait_for(lock.waited.wait(), _SIGNAL_TIMEOUT_S)
            sent_while_first_ran = len(game.requests)
            answering.set()
            response = await second
            with contextlib.suppress(asyncio.CancelledError):
                await first

        # Assert
        # The second request went out only once the first one's worker was done with the runtime's files.
        self.assertEqual(sent_while_first_ran, 1)
        self.assertTrue(first.cancelled())
        self.assertEqual((response.available, len(game.requests)), (True, 2))
