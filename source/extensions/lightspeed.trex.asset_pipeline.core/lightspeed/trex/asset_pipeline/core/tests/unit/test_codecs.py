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

__all__: list[str] = []

import json
import pathlib

import omni.kit.test
from lightspeed.trex.asset_pipeline.core.jobs import MeshOptimizationJob, PrepareOptimizationJob, TextureOptimizationJob
from lightspeed.trex.asset_pipeline.core.jobs.models import (
    MeshOptimizationRequest,
    MeshOptimizationResult,
    PrepareOptimizationResult,
    ProcessedTexture,
    ReferenceTarget,
    TextureLedgerEntry,
    TextureOptimizationItem,
    TextureOptimizationRequest,
    TextureOptimizationResult,
)
from lightspeed.trex.asset_pipeline.core.metadata import MetadataApplyReceipt
from lightspeed.trex.asset_pipeline.core.pipeline.enums import MetaStepOperation
from omni.flux.asset_importer.core.data_models import TextureTypes
from omni.flux.job_queue.core.serializer import deserialize, serialize
from pxr import Sdf


def _processed_texture() -> ProcessedTexture:
    """Create one published texture record with non-empty UDIM tiles.

    Returns:
        A diffuse texture record spanning three UDIM tiles.
    """
    return ProcessedTexture(
        key="texture_0",
        source_path=pathlib.Path("textures/toto.1001.png"),
        asset_url="processed/toto.1001.a.rtex.dds",
        texture_type=TextureTypes.DIFFUSE,
        udim_tiles=(
            "processed/toto.1001.a.rtex.dds",
            "processed/toto.1002.a.rtex.dds",
            "processed/toto.1003.a.rtex.dds",
        ),
    )


class TestCodecAssemblies(omni.kit.test.AsyncTestCase):
    """Compatibility guard for the persisted codec catalog: round-trip identity for every registered type."""

    async def test_every_persisted_type_round_trips_a_non_default_value(self):
        """Every persisted type keeps a non-default value, lineage, false flags, and identity intact."""
        texture_item = TextureOptimizationItem(
            key="texture_0", path=pathlib.Path("textures/albedo.png"), texture_type=TextureTypes.ROUGHNESS, channel="G"
        )
        processed = _processed_texture()
        texture_request = TextureOptimizationRequest(
            items=(texture_item,),
            source_root=pathlib.Path("models"),
            output_url="omniverse://server/project/processed",
        )
        texture_result = TextureOptimizationResult(
            items=(processed,),
            lineage=((str(processed.source_path), processed.asset_url, "tex_hash"),),
            validation_passed=False,
        )
        texture_job = TextureOptimizationJob(name="Process chair textures")
        ledger_entry = TextureLedgerEntry(
            material_path="/Root/Material/Shader", texture_type=TextureTypes.DIFFUSE, texture_key="texture_0"
        )
        mesh_request = MeshOptimizationRequest(
            source_path=pathlib.Path("models/chair.fbx"),
            source_root=pathlib.Path("models"),
            output_url="omniverse://server/project/assets/ingested",
            replace_udim_textures_by_empty=False,
            extra_textures=(texture_item,),
            skip_operations=(MetaStepOperation.SCALE_NORMALIZATION, MetaStepOperation.ROOT_WRAPPING),
        )
        prepare_result = PrepareOptimizationResult(
            model_work_path=pathlib.Path("processed/model.usd"),
            texture_items=(texture_item,),
            referenced_layers=("layer.usd",),
            texture_ledger=(ledger_entry,),
            source_path=pathlib.Path("model.usda"),
            source_root=pathlib.Path("."),
            output_url="omniverse://server/project/assets/ingested",
            replace_udim_textures_by_empty=False,
            skip_operations=(MetaStepOperation.SCALE_NORMALIZATION, MetaStepOperation.ROOT_WRAPPING),
        )
        mesh_result = MeshOptimizationResult(
            asset_url="/out/model.usd",
            texture_result=texture_result,
            lineage=(("/src/model.usd", "/out/model.usd", "model_hash"),) + texture_result.lineage,
            source_path=pathlib.Path("/src/model.usd"),
            validation_passed=False,
        )
        mesh_job = MeshOptimizationJob(name="Optimize chair mesh")
        prepare_job = PrepareOptimizationJob(name="Prepare chair model")
        receipt = MetadataApplyReceipt(
            prior_meta=(
                (pathlib.Path("models/chair.fbx.meta"), '{"base_hash": "deadbeef"}'),
                (pathlib.Path("models/chair.usd.meta"), None),
            )
        )

        # One round trip per persisted type — the compact replacement for 17 per-codec test files.
        cases = [
            None,
            TextureTypes.NORMAL_DX,
            texture_item,
            processed,
            texture_request,
            ReferenceTarget("/World/Owner", Sdf.Reference("./a.usda"), "/project/mod.usda", 2),
            texture_result,
            texture_job,
            ledger_entry,
            mesh_request,
            prepare_result,
            mesh_result,
            mesh_job,
            prepare_job,
            receipt,
        ]
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(deserialize(serialize(value)), value)

        # False booleans persist as False, not as a falsy stand-in (0, None) that would break `is` checks downstream.
        self.assertIs(deserialize(serialize(texture_result)).validation_passed, False)
        self.assertIs(deserialize(serialize(mesh_result)).validation_passed, False)
        self.assertIs(deserialize(serialize(mesh_request)).replace_udim_textures_by_empty, False)
        self.assertIs(deserialize(serialize(prepare_result)).replace_udim_textures_by_empty, False)

        # Lineage round-trips as an ordered tuple of 3-tuples, not flattened or reordered.
        self.assertEqual(deserialize(serialize(texture_result)).lineage, texture_result.lineage)
        self.assertEqual(deserialize(serialize(mesh_result)).lineage, mesh_result.lineage)

    async def test_released_texture_payloads_decode_with_field_defaults(self):
        """Released 1.1.x ProcessedTexture and TextureOptimizationResult payloads decode with new-field defaults."""
        processed = _processed_texture()
        texture_envelope = json.loads(serialize(processed))
        texture_envelope["value"]["value"] = texture_envelope["value"]["value"][:-1]  # drop udim_tiles: 1.1.x shape
        legacy_texture = deserialize(json.dumps(texture_envelope))
        self.assertEqual(
            legacy_texture,
            ProcessedTexture(
                key=processed.key,
                source_path=processed.source_path,
                asset_url=processed.asset_url,
                texture_type=processed.texture_type,
            ),
        )

        result = TextureOptimizationResult(items=(processed,), lineage=(("a", "b", "c"),), validation_passed=False)
        result_envelope = json.loads(serialize(result))
        result_envelope["value"]["value"] = result_envelope["value"]["value"][:1]  # drop lineage/validation: 1.1.x
        legacy_result = deserialize(json.dumps(result_envelope))
        self.assertEqual(legacy_result, TextureOptimizationResult(items=(processed,)))

    async def test_released_texture_item_payload_decodes_without_channel(self):
        """A released three-field TextureOptimizationItem payload decodes with no channel."""
        # Arrange
        item = TextureOptimizationItem("packed", pathlib.Path("packed.png"), TextureTypes.ROUGHNESS, channel="G")
        item_envelope = json.loads(serialize(item))
        item_envelope["value"]["value"] = item_envelope["value"]["value"][:3]

        # Act
        legacy_item = deserialize(json.dumps(item_envelope))

        # Assert
        self.assertEqual(
            legacy_item, TextureOptimizationItem("packed", pathlib.Path("packed.png"), TextureTypes.ROUGHNESS)
        )
        self.assertIsNone(legacy_item.channel)

    async def test_released_reference_target_decodes_without_source_index(self):
        """An older job still identifies its source even if it does not store the source position."""
        # Arrange
        reference = Sdf.Reference("./a.usda", "/Model")
        target = ReferenceTarget("/World/Owner", reference, "/project/mod.usda", 1)
        envelope = json.loads(serialize(target))
        envelope["value"]["value"] = envelope["value"]["value"][:3]

        # Act
        restored = deserialize(json.dumps(envelope))

        # Assert
        self.assertEqual(restored, ReferenceTarget("/World/Owner", reference, "/project/mod.usda"))

    async def test_mesh_operation_codecs_reject_values_outside_pipeline_operation(self):
        """Reject saved operation skips with invalid container or member types."""
        root = pathlib.Path("source")
        values = (
            MeshOptimizationRequest(root / "model.usda", root),
            PrepareOptimizationResult(root / "prepared.usda", (), root / "model.usda", root, (), ()),
        )
        for value in values:
            for invalid in (True, 1, "scale_normalization", [], (True,), (1,), ("scale_normalization",)):
                with self.subTest(title=f"{type(value).__name__}: skip_operations={invalid!r}"):
                    # Arrange
                    envelope = json.loads(serialize(value))
                    envelope["value"]["value"][-1] = json.loads(serialize(invalid))
                    payload = json.dumps(envelope)

                    # Act
                    with self.assertRaises(ValueError) as error:
                        deserialize(payload)

                    # Assert
                    self.assertIn("skip_operations must be a tuple of MetaStepOperation", str(error.exception))

    async def test_released_mesh_payloads_decode_without_operation_skips(self):
        """Supply defaults for both released request shapes and both released prepared-result shapes."""
        item = TextureOptimizationItem("extra", pathlib.Path("extra.png"), TextureTypes.DIFFUSE)
        cases = (
            (4, "four-field mesh request defaults to no operation skips"),
            (5, "five-field mesh request retains extra textures with no operation skips"),
            (8, "eight-field prepared result defaults to no operation skips"),
            (9, "nine-field prepared result retains optimization state with no operation skips"),
        )
        for length, title in cases:
            with self.subTest(title=title):
                # Arrange
                value = (
                    MeshOptimizationRequest(
                        pathlib.Path("model.usd"), pathlib.Path("."), extra_textures=(item,) if length == 5 else ()
                    )
                    if length < 8
                    else PrepareOptimizationResult(
                        pathlib.Path("processed/model.usd"),
                        (),
                        pathlib.Path("model.usd"),
                        pathlib.Path("."),
                        (),
                        (),
                        already_optimized=length == 9,
                    )
                )
                envelope = json.loads(serialize(value))
                envelope["value"]["value"] = envelope["value"]["value"][:length]
                payload = json.dumps(envelope)

                # Act
                restored = deserialize(payload)

                # Assert
                self.assertEqual(restored, value)

    async def test_texture_payload_arity_outside_released_and_current_shapes_raises(self):
        """A ProcessedTexture or TextureOptimizationResult payload of any other length raises ValueError."""
        processed = _processed_texture()
        texture_envelope = json.loads(serialize(processed))
        texture_envelope["value"]["value"] = texture_envelope["value"]["value"][:3]  # neither 4 nor 5 values
        with self.assertRaises(ValueError):
            deserialize(json.dumps(texture_envelope))

        result = TextureOptimizationResult(items=(processed,))
        result_envelope = json.loads(serialize(result))
        result_envelope["value"]["value"] = result_envelope["value"]["value"] * 2  # neither 1 nor 3 values
        with self.assertRaises(ValueError):
            deserialize(json.dumps(result_envelope))
