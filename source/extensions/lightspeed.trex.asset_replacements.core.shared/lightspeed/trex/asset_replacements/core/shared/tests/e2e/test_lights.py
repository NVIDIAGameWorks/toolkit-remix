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

__all__ = ["TestLightsCore"]

import dataclasses
import math
import re
import tempfile
from pathlib import Path

import omni.kit.undo
import omni.usd
from lightspeed.layer_manager.core.data_models import LayerType, LayerTypeKeys
from lightspeed.trex.asset_replacements.core.shared.lights import LightsCore, LightSource, LightValues, NewLight
from omni.flux.utils.common.lights import LightTypes
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd, UsdGeom, UsdLux

_GAME_LIGHT = "/RootNode/lights/light_0000000000000001"
_ASSET = "/RootNode/meshes/mesh_000000000000000A"
_ASSET_WITHOUT_MESH = "/RootNode/meshes/mesh_000000000000000B"
_REFERENCED_ASSET = "/RootNode/meshes/mesh_000000000000000C"
_MATERIAL = "/RootNode/Looks/mat_000000000000000D"
_PROJECT_LIGHT = f"{_ASSET}/ProjectLight"
_BLOCK = Sdf.ValueBlock()
_NO_VALUE = object()


class TestLightsCore(AsyncTestCase):
    """The lights core on a project-shaped stage: a capture sublayer under a mod that has a sublayer."""

    async def setUp(self):
        """Build a project stage: a game light and two assets in a capture layer, a light in the mod layer."""
        await omni.usd.get_context("").new_stage_async()
        self.stage = omni.usd.get_context("").get_stage()
        self.temporary_directory = tempfile.TemporaryDirectory()
        capture_path = Path(self.temporary_directory.name) / "captures" / "capture.usda"
        capture_path.parent.mkdir()
        self.capture = Sdf.Layer.CreateNew(str(capture_path))
        self.mod = Sdf.Layer.CreateAnonymous("mod.usda")
        self.mod.customLayerData = {LayerTypeKeys.layer_type.value: LayerType.replacement.value}
        self.mod_sublayer = Sdf.Layer.CreateAnonymous("mod_sublayer.usda")
        self.mod.subLayerPaths.append(self.mod_sublayer.identifier)
        self.stage.GetRootLayer().subLayerPaths.append(self.mod.identifier)
        self.stage.GetRootLayer().subLayerPaths.append(self.capture.identifier)

        # The capture authors the game light with the old unprefixed names, as captures made before UsdLux 21.05 do.
        with Usd.EditContext(self.stage, self.capture):
            game_light = UsdLux.SphereLight.Define(self.stage, _GAME_LIGHT).GetPrim()
            game_light.CreateAttribute("intensity", Sdf.ValueTypeNames.Float).Set(1000.0)
            game_light.CreateAttribute("color", Sdf.ValueTypeNames.Color3f).Set((1.0, 0.5, 0.25))
            game_light.CreateAttribute("radius", Sdf.ValueTypeNames.Float).Set(4.0)
            UsdGeom.Xform.Define(self.stage, _ASSET)
            UsdGeom.Mesh.Define(self.stage, f"{_ASSET}/mesh")
            UsdGeom.Xform.Define(self.stage, _ASSET_WITHOUT_MESH)
        with Usd.EditContext(self.stage, self.mod):
            UsdLux.SphereLight.Define(self.stage, _PROJECT_LIGHT).CreateIntensityAttr(50.0)
        self.stage.SetEditTarget(Usd.EditTarget(self.mod))
        omni.kit.undo.clear_stack()
        self.core = LightsCore("")

    async def tearDown(self):
        """Close the stage before deleting the capture file it holds."""
        omni.kit.undo.clear_stack()
        await omni.usd.get_context("").close_stage_async()
        self.core = None
        self.capture = None
        self.mod = None
        self.mod_sublayer = None
        self.stage = None
        self.temporary_directory.cleanup()

    async def test_get_light_paths_lists_only_lights_the_game_draws(self):
        """Only lights the game draws are listed: no copies, strays or lights only the project file defines."""
        # A light nested under the game light, and lights the game never draws: under a model with no mesh, under an
        # instance with no such light in its model, under a root not named for a game light, of a type it does not
        # draw, and inactive.
        copy_light = "/RootNode/instances/inst_000000000000000A_0/CopyLight"
        with Usd.EditContext(self.stage, self.mod):
            UsdLux.RectLight.Define(self.stage, f"{_GAME_LIGHT}/Nested")
            UsdLux.SphereLight.Define(self.stage, f"{_ASSET_WITHOUT_MESH}/NoMeshLight")
            UsdLux.SphereLight.Define(self.stage, copy_light)
            UsdLux.SphereLight.Define(self.stage, "/RootNode/lights/Sun")
            UsdLux.DomeLight.Define(self.stage, f"{_ASSET}/Dome")
            UsdLux.SphereLight.Define(self.stage, f"{_ASSET}/Inactive").GetPrim().SetActive(False)
        with Usd.EditContext(self.stage, self.stage.GetRootLayer()):
            UsdLux.SphereLight.Define(self.stage, f"{_ASSET}/ProjectFileLight")

        # List every light, then the lights of the game, of one model, of a prim inside it and of its instance.
        everything = self.core.get_light_paths()
        game = self.core.get_light_paths("/RootNode/lights")
        in_asset = self.core.get_light_paths(_ASSET)
        in_mesh = self.core.get_light_paths(f"{_ASSET}/mesh")
        in_instance = self.core.get_light_paths("/RootNode/instances/inst_000000000000000A_0")

        # The game light, its nested light and the model's light, in stage order, each scope holding its own. The
        # instance gives its model's lights, and the copy its model does not have is refused.
        self.assertEqual([_GAME_LIGHT, f"{_GAME_LIGHT}/Nested", _PROJECT_LIGHT], everything)
        self.assertEqual([_GAME_LIGHT, f"{_GAME_LIGHT}/Nested"], game)
        self.assertEqual([_PROJECT_LIGHT], in_asset)
        self.assertEqual([], in_mesh)
        self.assertEqual([_PROJECT_LIGHT], in_instance)
        with self.assertRaisesRegex(ValueError, "its model has no such prim"):
            self.core.get_light_paths(copy_light)

    async def test_get_light_paths_leaves_out_a_game_light_the_mod_removed(self):
        """A game light the mod removes by emptying its references is not listed; the lights under it still are."""
        # Remove the game light the way the Stage Manager does, with a light under it.
        with Usd.EditContext(self.stage, self.mod):
            UsdLux.RectLight.Define(self.stage, f"{_GAME_LIGHT}/Nested")
            self.stage.GetPrimAtPath(_GAME_LIGHT).GetReferences().SetReferences([])

        # List every light.
        everything = self.core.get_light_paths()

        # The removed game light is gone; the light under it and the asset's light remain.
        self.assertEqual([f"{_GAME_LIGHT}/Nested", _PROJECT_LIGHT], everything)

    async def test_a_light_under_a_prim_the_mod_only_overrides_is_drawn_listed_and_changed(self):
        """A light under a prim the mod only overrides is listed and can be changed, as the game walks that prim."""
        # The mod overrides a prim nothing defines and defines a light under it.
        lamp = f"{_ASSET}/Group/Lamp"
        Sdf.PrimSpec(Sdf.CreatePrimInLayer(self.mod, f"{_ASSET}/Group"), "Lamp", Sdf.SpecifierDef, "SphereLight")

        # List the asset's lights, then change the new one.
        in_asset = self.core.get_light_paths(_ASSET)
        self.core.set_light_values({lamp: LightValues(intensity=5.0)})

        # It is listed with the asset's own light, and the change landed.
        self.assertEqual({_PROJECT_LIGHT, lamp}, set(in_asset))
        self.assertEqual(5.0, self._values(lamp).intensity)

    async def test_get_lights_reads_what_the_game_uses(self):
        """The project's value wins over the capture's, `inputs:` over legacy names, and defaults fill the rest."""
        cases = [
            ("a legacy-named capture value stands in for the game light", [], 1000.0),
            ("a project value under the legacy name wins over the capture", [(self.mod, "intensity", 20.0)], 20.0),
            (
                "`inputs:` wins over the legacy name in the project",
                [(self.mod, "intensity", 20.0), (self.mod, "inputs:intensity", 30.0)],
                30.0,
            ),
            (
                "a project legacy value wins over a capture `inputs:` value",
                [(self.capture, "inputs:intensity", 500.0), (self.mod, "intensity", 20.0)],
                20.0,
            ),
            (
                "`inputs:` in a weaker mod sublayer wins over the mod's legacy value",
                [(self.mod, "intensity", 20.0), (self.mod_sublayer, "inputs:intensity", 30.0)],
                30.0,
            ),
            (
                "a blocked `inputs:` value hides the project's legacy one, and the capture stands in",
                [(self.mod, "intensity", 20.0), (self.mod, "inputs:intensity", _BLOCK)],
                1000.0,
            ),
            (
                "an `inputs:` name the project authors with no value hides its legacy value, and the capture stands in",
                [(self.mod, "intensity", 20.0), (self.mod, "inputs:intensity", _NO_VALUE)],
                1000.0,
            ),
            (
                "a legacy value stored as another USD type gives no value, and the capture stands in",
                [(self.mod, "intensity", 20.0, Sdf.ValueTypeNames.Double)],
                1000.0,
            ),
        ]
        for title, authored, expected_intensity in cases:
            with self.subTest(title=title):
                # The case's layers author its intensities on the game light.
                for layer, name, value, *value_type in authored:
                    self._author(layer, _GAME_LIGHT, name, value, *value_type)
                try:
                    # Read the game light.
                    values = self._values(_GAME_LIGHT)

                    # The expected intensity; the capture's radius fills what the project leaves, the cone reads the
                    # game's default since nothing authors it, and a sphere has no width.
                    self.assertEqual(expected_intensity, values.intensity)
                    self.assertEqual(4.0, values.radius)
                    self.assertEqual(180.0, values.shaping_cone_angle)
                    self.assertIsNone(values.width)
                finally:
                    for layer, name, *_value in authored:
                        with Usd.EditContext(self.stage, layer):
                            self.stage.GetPrimAtPath(_GAME_LIGHT).RemoveProperty(name)

    async def test_get_lights_ignores_opinions_the_game_does_not_read(self):
        """The project file, the session layer, time samples and valueless specs hold no value the game reads."""
        # Values the game never sees, on the project's own light and on the game light.
        for layer in (self.stage.GetRootLayer(), self.stage.GetSessionLayer()):
            self._author(layer, _PROJECT_LIGHT, "inputs:intensity", 777.0)
        with Usd.EditContext(self.stage, self.mod):
            game_light = self.stage.OverridePrim(_GAME_LIGHT)
            game_light.CreateAttribute("inputs:color", Sdf.ValueTypeNames.Color3f).Set((0.0, 1.0, 0.0), 1.0)
            game_light.CreateAttribute("inputs:intensity", Sdf.ValueTypeNames.Float)

        # Read both lights.
        project_light = self._values(_PROJECT_LIGHT)
        game_light_values = self._values(_GAME_LIGHT)

        # The mod's value, and the capture's values for what the mod sets only at other times or not at all.
        self.assertEqual(50.0, project_light.intensity)
        self.assertEqual((1.0, 0.5, 0.25), game_light_values.color)
        self.assertEqual(1000.0, game_light_values.intensity)

    async def test_get_lights_of_a_light_the_project_defines_ignore_the_capture_and_blocked_values(self):
        """A light the project defines keeps the game's defaults for unset or blocked values, ignoring the capture."""
        # The capture holds a radius for the project's own light, which the mod blocks (the SphereLight schema's
        # fallback radius is 0.5); the mod blocks its intensity over a value in the mod's sublayer, and its color
        # temperature switch.
        with Usd.EditContext(self.stage, self.capture):
            self.stage.OverridePrim(_PROJECT_LIGHT).CreateAttribute("radius", Sdf.ValueTypeNames.Float).Set(9.0)
        self._author(self.mod, _PROJECT_LIGHT, "inputs:radius", _BLOCK)
        self._author(self.mod_sublayer, _PROJECT_LIGHT, "inputs:intensity", 70.0)
        self._author(self.mod, _PROJECT_LIGHT, "inputs:intensity", _BLOCK)
        self._author(self.mod, _PROJECT_LIGHT, "inputs:enableColorTemperature", _BLOCK, Sdf.ValueTypeNames.Bool)

        # Read the project's light.
        values = self._values(_PROJECT_LIGHT)

        # The game's defaults: radius 0, intensity 1, color temperature off.
        self.assertEqual((0.0, 1.0, False), (values.radius, values.intensity, values.enable_color_temperature))

    async def test_get_lights_read_an_attribute_authored_without_a_value_as_usd_resolves_it(self):
        """A valueless attribute reads the schema fallback on a project light, the capture's value on a game light."""
        # The mod authors a radius with no value on both lights.
        with Usd.EditContext(self.stage, self.mod):
            for light_path in (_PROJECT_LIGHT, _GAME_LIGHT):
                self.stage.OverridePrim(light_path).CreateAttribute("inputs:radius", Sdf.ValueTypeNames.Float)

        # Read both lights.
        project_light, game_light = self.core.get_lights([_PROJECT_LIGHT, _GAME_LIGHT])

        # The SphereLight schema's fallback radius for the project's light; the capture's radius for the game light.
        self.assertEqual(0.5, project_light.values.radius)
        self.assertEqual(4.0, game_light.values.radius)

    async def test_get_lights_clamp_as_the_game_does(self):
        """Values outside the game's range read as the clamped value, and NaN reads as 0."""
        cases = [
            ("color components clamp to 0-1", "inputs:color", (1.5, -1.0, 0.5), "color", (1.0, 0.0, 0.5)),
            ("a NaN color is black", "inputs:color", (math.nan, 1.0, 1.0), "color", (0.0, 0.0, 0.0)),
            ("radius clamps at half-float max", "inputs:radius", 1.0e6, "radius", 65504.0),
            ("a NaN intensity is 0", "inputs:intensity", math.nan, "intensity", 0.0),
            ("infinity clamps to the float max", "inputs:intensity", math.inf, "intensity", 3.4028234663852886e38),
            ("exposure may be negative", "inputs:exposure", -2.0, "exposure", -2.0),
        ]
        for title, usd_name, authored, field, expected in cases:
            with self.subTest(title=title):
                # The mod authors the out-of-range value on the project's light.
                value_type = Sdf.ValueTypeNames.Color3f if isinstance(authored, tuple) else Sdf.ValueTypeNames.Float
                with Usd.EditContext(self.stage, self.mod):
                    self.stage.GetPrimAtPath(_PROJECT_LIGHT).CreateAttribute(usd_name, value_type).Set(authored)

                # Read the project's light.
                values = dataclasses.asdict(self._values(_PROJECT_LIGHT))

                # The value the game uses.
                self.assertEqual(expected, values[field])

    async def test_set_light_values_writes_inputs_in_the_edit_target_and_one_undo_removes_them(self):
        """A write lands under the `inputs:` name in the edit target, and undoing it brings the legacy value back."""
        # Halve the game light's legacy intensity and recolor it.
        self.core.set_light_values({_GAME_LIGHT: LightValues(intensity=500.0, color=(0.0, 0.0, 1.0))})

        # The mod layer holds the new values; the capture keeps its legacy ones.
        self.assertEqual(500.0, self.mod.GetAttributeAtPath(f"{_GAME_LIGHT}.inputs:intensity").default)
        self.assertEqual(1000.0, self.capture.GetAttributeAtPath(f"{_GAME_LIGHT}.intensity").default)
        self.assertEqual(500.0, self._values(_GAME_LIGHT).intensity)

        # One undo takes back both values.
        omni.kit.undo.undo()

        # No spec is left to hide the legacy value from the game.
        self.assertIsNone(self.mod.GetAttributeAtPath(f"{_GAME_LIGHT}.inputs:intensity"))
        self.assertIsNone(self.mod.GetAttributeAtPath(f"{_GAME_LIGHT}.inputs:color"))
        self.assertEqual(1000.0, self._values(_GAME_LIGHT).intensity)

    async def test_set_light_values_on_a_suffixed_game_light_writes_that_light_not_a_model(self):
        """A game light named `light_<HASH>_<n>` is written, also when a model has the same hash."""
        # A captured game light that shares its hash with `_ASSET`.
        suffixed_light = "/RootNode/lights/light_000000000000000A_0"
        with Usd.EditContext(self.stage, self.capture):
            UsdLux.SphereLight.Define(self.stage, suffixed_light)

        written = self.core.set_light_values({suffixed_light: LightValues(intensity=500.0)})

        self.assertEqual([suffixed_light], written)
        self.assertEqual(500.0, self.mod.GetAttributeAtPath(f"{suffixed_light}.inputs:intensity").default)

    async def test_set_light_values_skips_values_the_light_already_uses(self):
        """Writing values a light already uses, at USD float precision, changes nothing, undo history included."""
        # Change the project's light and undo it, so there is a step to redo.
        self.core.set_light_values({_PROJECT_LIGHT: LightValues(intensity=75.0)})
        omni.kit.undo.undo()
        history = (len(omni.kit.undo.get_undo_stack()), len(omni.kit.undo.get_redo_stack()))
        self.assertEqual(1, history[1])

        # Send back what the light uses, as a listed entry would be sent back, then an intensity and a color temperature
        # equal as floats; the game light's color temperature is off.
        self.core.set_light_values({_GAME_LIGHT: self._values(_GAME_LIGHT)})
        self.core.set_light_values({_GAME_LIGHT: LightValues(intensity=1000.000001, color_temperature=6500.0001)})

        # Nothing was written, and the step is still there to redo.
        self.assertFalse(self.mod.GetPrimAtPath(_GAME_LIGHT))
        self.assertEqual(history, (len(omni.kit.undo.get_undo_stack()), len(omni.kit.undo.get_redo_stack())))

    async def test_a_captured_distant_lights_color_and_intensity_are_written_together(self):
        """Changing a captured distant light's color or intensity writes both, so the game draws what is listed."""
        # The capture holds a distant light at half intensity with a color scaled to 1, as the game captures one.
        sun = "/RootNode/lights/light_0000000000000002"
        with Usd.EditContext(self.stage, self.capture):
            prim = UsdLux.DistantLight.Define(self.stage, sun).GetPrim()
            prim.CreateAttribute("intensity", Sdf.ValueTypeNames.Float).Set(0.5)
            prim.CreateAttribute("color", Sdf.ValueTypeNames.Color3f).Set((1.0, 0.5, 0.25))

        # Halve its intensity.
        self.core.set_light_values({sun: LightValues(intensity=0.25)})

        # The mod layer holds the new intensity and the listed color.
        self.assertEqual(0.25, self.mod.GetAttributeAtPath(f"{sun}.inputs:intensity").default)
        self.assertEqual((1.0, 0.5, 0.25), tuple(self.mod.GetAttributeAtPath(f"{sun}.inputs:color").default))

    async def test_set_light_values_adds_properties_the_light_lacks(self):
        """A shaping cone on a light without the shaping schema, and the volumetric scale, are created as floats."""
        # Give the game light a cone and a volumetric scale, which the capture does not author.
        self.core.set_light_values({_GAME_LIGHT: LightValues(shaping_cone_angle=60.0, volumetric_radiance_scale=2.0)})

        # Both are floats in the mod layer, and the light reads them back.
        for usd_name, expected in (("inputs:shaping:cone:angle", 60.0), ("inputs:volumetric_radiance_scale", 2.0)):
            spec = self.mod.GetAttributeAtPath(f"{_GAME_LIGHT}.{usd_name}")
            self.assertEqual(Sdf.ValueTypeNames.Float, spec.typeName)
            self.assertEqual(expected, spec.default)
        values = self._values(_GAME_LIGHT)
        self.assertEqual((60.0, 2.0), (values.shaping_cone_angle, values.volumetric_radiance_scale))

    async def test_create_lights_matches_the_light_creator(self):
        """New lights get the light creator's defaults and their given values, all in one undo step."""
        # Add a plain light and a red one under the same name, and an unnamed rect light inside the asset's mesh.
        light_paths = self.core.create_lights(
            [
                NewLight(_ASSET, LightTypes.SphereLight, "Lamp"),
                NewLight(_ASSET, LightTypes.SphereLight, "Lamp", LightValues(color=(1.0, 0.0, 0.0))),
                NewLight(f"{_ASSET}/mesh", LightTypes.RectLight),
            ]
        )

        # The taken name gets a number and a missing one is the type's; the red light is defined in the edit target
        # with the window's size and intensity, and the given color.
        self.assertEqual([f"{_ASSET}/Lamp", f"{_ASSET}/Lamp_01", f"{_ASSET}/mesh/RectLight"], light_paths)
        self.assertEqual(Sdf.SpecifierDef, self.mod.GetPrimAtPath(light_paths[1]).specifier)
        values = self._values(light_paths[1])
        self.assertAlmostEqual(5.0 / UsdGeom.GetStageMetersPerUnit(self.stage), values.radius)
        self.assertEqual((100.0, (1.0, 0.0, 0.0), 180.0), (values.intensity, values.color, values.shaping_cone_angle))

        # One undo takes back every new light, the color with them.
        omni.kit.undo.undo()

        # No new light left a spec behind.
        self.assertEqual([], [light_path for light_path in light_paths if self.mod.GetPrimAtPath(light_path)])

    async def test_get_lights_count_a_light_the_project_nests_in_another_as_the_projects(self):
        """A light the project nests inside a game light or an asset's light is the project's own."""
        # An asset file holding a light, referenced inside the asset, and a light the project nests in each source.
        asset_file = Sdf.Layer.CreateAnonymous("asset_file.usda")
        asset_file.ImportFromString('#usda 1.0\ndef Xform "Asset"\n{\n    def SphereLight "Bulb"\n    {\n    }\n}\n')
        with Usd.EditContext(self.stage, self.mod):
            self.stage.DefinePrim(f"{_ASSET}/ref").GetReferences().AddReference(asset_file.identifier, "/Asset")
            UsdLux.SphereLight.Define(self.stage, f"{_GAME_LIGHT}/Nested")
            UsdLux.SphereLight.Define(self.stage, f"{_ASSET}/ref/Bulb/Nested")

        # Read the asset file's light and the two nested lights.
        lights = self.core.get_lights([f"{_ASSET}/ref/Bulb", f"{_GAME_LIGHT}/Nested", f"{_ASSET}/ref/Bulb/Nested"])

        # The asset file's light is the asset's; the nested lights are the project's.
        self.assertEqual(
            [LightSource.ASSET, LightSource.PROJECT, LightSource.PROJECT], [light.source for light in lights]
        )

    async def test_set_light_values_refuses_a_change_a_stronger_layer_would_hide(self):
        """A change a stronger layer would hide is refused, naming that layer; layers the game ignores hide nothing."""
        # Write into the mod's sublayer while the mod sets the project light's intensity and the project file sets its
        # color.
        with Usd.EditContext(self.stage, self.stage.GetRootLayer()):
            self.stage.OverridePrim(_PROJECT_LIGHT).CreateAttribute("inputs:color", Sdf.ValueTypeNames.Color3f).Set(
                (0.0, 1.0, 0.0)
            )
        self.stage.SetEditTarget(Usd.EditTarget(self.mod_sublayer))

        # Ask for a new intensity and color, then for the intensity the light already has and the color.
        with self.assertRaises(ValueError) as refusal:
            self.core.set_light_values({_PROJECT_LIGHT: LightValues(intensity=60.0, color=(0.0, 0.0, 1.0))})
        self.core.set_light_values({_PROJECT_LIGHT: LightValues(intensity=50.0, color=(0.0, 0.0, 1.0))})

        # Only the new intensity is refused, naming the mod; the color is written in the second call.
        self.assertIn(f"{_PROJECT_LIGHT}'s intensity is set in {self.mod.identifier}", str(refusal.exception))
        self.assertNotIn("color", str(refusal.exception))
        self.assertEqual((0.0, 0.0, 1.0), self._values(_PROJECT_LIGHT).color)

    async def test_set_light_values_writes_only_into_the_mod_and_its_sublayers(self):
        """Light writes go only into the mod layer or its sublayers; other edit targets are refused."""
        cases = [
            ("the mod layer", self.mod, "exposure", "inputs:exposure"),
            ("a sublayer of the mod", self.mod_sublayer, "shaping_focus", "inputs:shaping:focus"),
            ("the capture", self.capture, "volumetric_radiance_scale", None),
            ("the project file", self.stage.GetRootLayer(), "volumetric_radiance_scale", None),
        ]

        for title, edit_target, field, usd_name in cases:
            with self.subTest(title=title):
                # Write the field into the case's layer.
                self.stage.SetEditTarget(Usd.EditTarget(edit_target))
                values_by_path = {_GAME_LIGHT: LightValues(**{field: 2.0})}

                # The value lands in that layer, or the write is refused, naming the mod layer.
                if usd_name:
                    self.core.set_light_values(values_by_path)
                    self.assertEqual(2.0, edit_target.GetAttributeAtPath(f"{_GAME_LIGHT}.{usd_name}").default)
                else:
                    with self.assertRaisesRegex(ValueError, f"not the mod layer, {re.escape(self.mod.identifier)},"):
                        self.core.set_light_values(values_by_path)
        with self.subTest(title="a project with no mod layer"):
            # Turn the mod into a plain layer and write into it.
            self.mod.customLayerData = {}
            self.stage.SetEditTarget(Usd.EditTarget(self.mod))

            # Refused: no layer the game reads.
            with self.assertRaisesRegex(ValueError, "has no mod layer"):
                self.core.set_light_values({_GAME_LIGHT: LightValues(exposure=3.0)})

    async def test_delete_lights_names_ten_refused_lights_then_counts_the_rest(self):
        """A refused delete names the first ten lights, counts the rest and deletes nothing."""
        # Ten more game lights in the capture, eleven in all.
        captured = [_GAME_LIGHT] + [f"/RootNode/lights/light_{index:016X}" for index in range(2, 12)]
        with Usd.EditContext(self.stage, self.capture):
            for light_path in captured[1:]:
                UsdLux.SphereLight.Define(self.stage, light_path)

        # Delete the project's own light with the game's lights.
        with self.assertRaises(ValueError) as refusal:
            self.core.delete_lights([_PROJECT_LIGHT, *captured])

        # The first ten are named, the eleventh is counted, and the project's light is neither named nor deleted.
        message = str(refusal.exception)
        self.assertIn(f"{captured[0]} comes from the game; ", message)
        self.assertIn(f"{captured[9]} comes from the game; and 1 more.", message)
        self.assertNotIn(captured[10], message)
        self.assertNotIn(_PROJECT_LIGHT, message)
        self.assertTrue(self.stage.GetPrimAtPath(_PROJECT_LIGHT).IsValid())

    async def test_delete_lights_deletes_a_light_the_game_no_longer_draws(self):
        """A project light stays deletable after its asset stops drawing a mesh."""
        # Switch off the asset's mesh, so the game drops the project's light inside it.
        with Usd.EditContext(self.stage, self.mod):
            self.stage.GetPrimAtPath(f"{_ASSET}/mesh").SetActive(False)
        self.assertNotIn(_PROJECT_LIGHT, self.core.get_light_paths())

        # Delete the light.
        self.core.delete_lights([_PROJECT_LIGHT])

        # The mod layer no longer defines it.
        self.assertFalse(self.mod.GetPrimAtPath(_PROJECT_LIGHT))

    async def test_delete_lights_keeps_what_the_project_set_on_the_parent(self):
        """Deleting a light keeps its asset's other mod opinions, such as a material binding."""
        # An asset with a referenced model, a material the mod binds to it, and a light the project adds inside it.
        model = Sdf.Layer.CreateAnonymous("model.usda")
        model.ImportFromString('#usda 1.0\ndef Xform "Model"\n{\n    def Mesh "mesh"\n    {\n    }\n}\n')
        with Usd.EditContext(self.stage, self.capture):
            UsdGeom.Xform.Define(self.stage, _REFERENCED_ASSET).GetPrim().GetReferences().AddReference(
                model.identifier, "/Model"
            )
        with Usd.EditContext(self.stage, self.mod):
            binding = self.stage.GetPrimAtPath(_REFERENCED_ASSET).CreateRelationship("material:binding")
            binding.SetTargets([_MATERIAL])
        light_paths = self.core.create_lights([NewLight(_REFERENCED_ASSET, LightTypes.SphereLight)])

        # Delete the light.
        self.core.delete_lights(light_paths)

        # The light is gone and the binding stays.
        self.assertFalse(self.mod.GetPrimAtPath(light_paths[0]))
        binding_spec = self.mod.GetRelationshipAtPath(f"{_REFERENCED_ASSET}.material:binding")
        self.assertEqual([Sdf.Path(_MATERIAL)], list(binding_spec.targetPathList.GetAddedOrExplicitItems()))

    async def test_writes_refuse_a_change_the_game_would_not_use_before_making_it(self):
        """Every caller gets the core's checks: one bad entry refuses the batch and the project is left as it was."""
        cases = [
            (
                "a light name USD refuses",
                lambda: self.core.create_lights([NewLight(_ASSET, LightTypes.SphereLight, "1st light")]),
                "_1st_light",
            ),
            (
                "a batch with a parent the game draws no light under",
                lambda: self.core.create_lights(
                    [NewLight(_ASSET, LightTypes.SphereLight), NewLight(_ASSET_WITHOUT_MESH, LightTypes.SphereLight)]
                ),
                "draws no mesh",
            ),
            (
                "a property the light's type lacks",
                lambda: self.core.set_light_values({_GAME_LIGHT: LightValues(width=2.0)}),
                "has no width",
            ),
            (
                "a batch with a value below the range the game uses",
                lambda: self.core.set_light_values(
                    {_PROJECT_LIGHT: LightValues(intensity=5.0), _GAME_LIGHT: LightValues(intensity=-1.0)}
                ),
                "intensity -1.0 is outside the range the game uses, 0 to",
            ),
            (
                "a new light with a color component outside the range",
                lambda: self.core.create_lights(
                    [NewLight(_ASSET, LightTypes.SphereLight, values=LightValues(color=(-1.0, 0.5, 2.0)))]
                ),
                r"color \(-1.0, 0.5, 2.0\) is outside the range the game uses, 0 to 1",
            ),
            (
                "a value that is not a number, on a property the game bounds only by its float type",
                lambda: self.core.set_light_values({_GAME_LIGHT: LightValues(exposure=math.nan)}),
                "exposure nan is outside",
            ),
            ("a light the game captured", lambda: self.core.delete_lights([_GAME_LIGHT]), "intensity to 0"),
            ("a prim that is not a light", lambda: self.core.delete_lights([_ASSET]), "is not a light"),
            *(
                (
                    f"a batch with a {light_type.name}, which the game does not draw from a mod",
                    lambda light_type=light_type: self.core.create_lights(
                        [NewLight(_GAME_LIGHT, LightTypes.SphereLight), NewLight(_GAME_LIGHT, light_type)]
                    ),
                    f"is a {light_type.name}, which the game does not draw",
                )
                for light_type in (LightTypes.DomeLight, LightTypes.PortalLight)
            ),
        ]
        layers = (self.mod, self.mod_sublayer, self.capture)
        before = [layer.ExportToString() for layer in layers]
        for title, write, refusal in cases:
            with self.subTest(title=title):
                # Ask the core for the write.
                with self.assertRaisesRegex(ValueError, refusal):
                    write()

                # Refused, and no layer changed.
                self.assertEqual(before, [layer.ExportToString() for layer in layers])
        with self.subTest(title="an edit target the game does not read"):
            # Write into the project file instead of the mod.
            self.stage.SetEditTarget(Usd.EditTarget(self.stage.GetRootLayer()))
            root_before = self.stage.GetRootLayer().ExportToString()
            for write in (
                lambda: self.core.set_light_values({_PROJECT_LIGHT: LightValues(intensity=5.0)}),
                lambda: self.core.create_lights([NewLight(_ASSET, LightTypes.SphereLight)]),
            ):
                # Refused, and the project file is unchanged.
                with self.assertRaisesRegex(ValueError, "not the mod layer"):
                    write()
                self.assertEqual(root_before, self.stage.GetRootLayer().ExportToString())

    def _values(self, light_path: str) -> LightValues:
        """The values the core reads for one light."""
        return self.core.get_lights([light_path])[0].values

    def _author(
        self,
        layer: Sdf.Layer,
        light_path: str,
        name: str,
        value,
        value_type: Sdf.ValueTypeName = Sdf.ValueTypeNames.Float,
    ) -> None:
        """Author a light attribute spec in a layer: a value, a block, or no value."""
        prim_spec = Sdf.CreatePrimInLayer(layer, light_path)
        attribute_spec = prim_spec.attributes.get(name) or Sdf.AttributeSpec(prim_spec, name, value_type)
        if value is not _NO_VALUE:
            attribute_spec.default = Sdf.ValueBlock() if value is _BLOCK else value
