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

__all__ = ("TestCaptureInstances",)

from lightspeed.trex.mcp.core.runtime.snapshot import SnapshotEntryModel
from lightspeed.trex.mcp.core.runtime.visible_set import (
    _capture_mirror,
    _captured,
    _captured_instances,
    _drawn_at,
    _nearest,
)
from omni.kit.test import AsyncTestCase
from pxr import Gf, Sdf

_HASH = "C144A3E627EFFB52"
_OTHER_HASH = "0AB745B8BEE1F16B"
_INSTANCES = "/RootNode/instances"
# A capture that holds positions as the game has them, and one that negates x, as for a left-handed camera.
_AS_THE_GAME = (1, 1, 1)
_X_NEGATED = (-1, 1, 1)


def _capture(instances: dict[str, list[tuple[float, float, float] | None]]) -> Sdf.Layer:
    """A capture layer that places each mesh hash's instances with a world matrix, as a capture does, or not at all."""
    layer = Sdf.Layer.CreateAnonymous()
    root = Sdf.CreatePrimInLayer(layer, _INSTANCES)
    for mesh_hash, positions in instances.items():
        for index, position in enumerate(positions):
            instance = Sdf.PrimSpec(root, f"inst_{mesh_hash}_{index}", Sdf.SpecifierDef, "Xform")
            if position is not None:
                matrix = Sdf.AttributeSpec(instance, "xformOp:transform", Sdf.ValueTypeNames.Matrix4d)
                matrix.default = (
                    Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), 90)).SetTranslateOnly(Gf.Vec3d(*position))
                )
    return layer


def _drawn(mesh_hash: str, x: float, y: float, z: float) -> SnapshotEntryModel:
    """A mesh the game draws at a position, as the runtime reports it."""
    instance = {
        "hashInfo": {"meshHash": mesh_hash.lower(), "materialHash": "0"},
        "ageFrames": 412,
        "categoryFlags": 0,
        "transform": {"world": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0]},
    }
    return SnapshotEntryModel.model_validate({"instance": instance})


class TestCaptureInstances(AsyncTestCase):
    """Matching a drawn mesh to its capture instance by the matrix a capture writes, which the fixture project lacks."""

    async def setUp(self):
        # The tool clears its cache of capture instances when it has answered. These tests call its helpers
        # directly, and USD can give a new anonymous layer the identifier of one a previous test released.
        _captured.clear()

    async def tearDown(self):
        _captured.clear()

    async def test_nearest_capture_as_the_game_places_meshes_returns_the_instance_nearest_the_drawn_mesh(self):
        # Arrange
        # A capture places an instance with the game's world matrix, as the Portal capture's
        # `inst_C144A3E627EFFB52_0` does. The third instance has no transform, and the game draws the mesh next to
        # where the second was captured.
        capture = _capture({_HASH: [(300.0, 0.0, 128.0), (-556.0, -720.0, 128.0), None]})
        mesh = _drawn(_HASH, -550.0, -720.0, 128.0)

        # Act
        mirror = _capture_mirror(capture, [mesh])
        path = _nearest(_captured_instances(capture, _HASH), _drawn_at(mesh.instance, mirror))

        # Assert
        # Only positions read from the matrices pick the second instance: with none read, the first is returned.
        self.assertEqual((mirror, path), (_AS_THE_GAME, f"{_INSTANCES}/inst_{_HASH}_1"))

    async def test_capture_mirror_capture_that_negates_x_returns_the_mirror_the_whole_frame_fits(self):
        # Arrange
        # The mesh's second capture instance sits just where the game draws the mesh, unmirrored: on its own, this
        # mesh fits an unmirrored capture better.
        capture = _capture(
            {_HASH: [(-540.0, -720.0, 128.0), (550.0, -720.0, 128.0)], _OTHER_HASH: [(-1000.0, 200.0, 0.0)]}
        )
        mesh = _drawn(_HASH, 550.0, -720.0, 128.0)
        # Another mesh of the frame, which only a mirrored capture places where the game draws it.
        other = _drawn(_OTHER_HASH, 1000.0, 200.0, 0.0)

        # Act
        mirror = _capture_mirror(capture, [mesh, other])

        # Assert
        self.assertEqual(mirror, _X_NEGATED)

    async def test_capture_mirror_first_meshes_on_the_mirrored_axis_reads_on_until_a_mesh_tells(self):
        # Arrange
        # The frame's first meshes are drawn and captured at the origin, where every mirror fits alike. A later mesh
        # is drawn at x = 10, with capture instances at x = -10 and x = 9: only it says the capture negates x.
        hashes = [f"{index:016X}" for index in range(40)]
        capture = _capture(
            {**{mesh: [(0.0, 0.0, 0.0)] for mesh in hashes}, _HASH: [(-10.0, 0.0, 0.0), (9.0, 0.0, 0.0)]}
        )
        telling = _drawn(_HASH, 10.0, 0.0, 0.0)

        # Act
        mirror = _capture_mirror(capture, [*(_drawn(mesh, 0.0, 0.0, 0.0) for mesh in hashes), telling])
        path = _nearest(_captured_instances(capture, _HASH), _drawn_at(telling.instance, mirror))

        # Assert
        # Stopping at the first meshes would keep the first mirror and pick the instance at x = 9.
        self.assertEqual((mirror, path), (_X_NEGATED, f"{_INSTANCES}/inst_{_HASH}_0"))

    async def test_capture_mirror_capture_position_that_is_not_a_number_is_left_out(self):
        # Arrange
        # The mesh is drawn at x = 10, with capture instances at x = -10 and x = 9 and one whose position is not a
        # number, which no distance can be taken to.
        capture = _capture({_HASH: [(float("nan"), 0.0, 0.0), (-10.0, 0.0, 0.0), (9.0, 0.0, 0.0)]})
        mesh = _drawn(_HASH, 10.0, 0.0, 0.0)

        # Act
        mirror = _capture_mirror(capture, [mesh])
        path = _nearest(_captured_instances(capture, _HASH), _drawn_at(mesh.instance, mirror))

        # Assert
        self.assertEqual((mirror, path), (_X_NEGATED, f"{_INSTANCES}/inst_{_HASH}_1"))
