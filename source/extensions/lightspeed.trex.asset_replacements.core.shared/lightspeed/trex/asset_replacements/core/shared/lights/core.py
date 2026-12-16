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

__all__ = ["LightsCore"]

from collections import Counter

import dataclasses
import re
import struct

from lightspeed.common import constants
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.trex.utils.common.asset_utils import is_layer_from_capture
from lightspeed.trex.utils.common.prim_utils import get_prototype
from omni.flux.utils.common.lights import LightTypes, default_light_attributes
from omni.kit.commands import execute
from omni.kit.undo import group
from omni.usd import check_ancestral, get_context, get_stage_next_free_path
from pxr import Gf, Sdf, Tf, Usd, UsdGeom

from ..setup import Setup
from .enums import LightSource
from .light import Light
from .light_property import LightProperty, LightPropertyValue
from .light_values import LightValues
from .new_light import NewLight

# The game's bound for radius, cone softness, focus and volumetric scale (`rtx_lights_data.h`): the half-float maximum.
_HALF_FLOAT_MAX = 65504.0
# The roots the game draws lights under, each with the name its children need to be drawn.
_ANCHOR_ROOTS = (
    (Sdf.Path(constants.ROOTNODE_LIGHTS), re.compile(rf"{constants.LIGHT_NAME_PREFIX}[0-9A-Fa-f]{{16}}(_[0-9]+)*")),
    (Sdf.Path(constants.ROOTNODE_MESHES), re.compile(rf"{constants.MESH_NAME_PREFIX}[0-9A-Fa-f]{{16}}(_[0-9]+)*")),
)
# The light types the game draws from a mod (`LightData::toRtLight`).
_LIGHT_TYPES = frozenset(
    {
        LightTypes.CylinderLight,
        LightTypes.DiskLight,
        LightTypes.DistantLight,
        LightTypes.RectLight,
        LightTypes.SphereLight,
    }
)
# The game walks every active prim under an anchor, even one the mod only overrides (`rtx_mod_usd.cpp`).
_DRAWN_PREDICATE = Usd.PrimIsActive
_SHAPED_TYPES = frozenset({LightTypes.DiskLight, LightTypes.RectLight, LightTypes.SphereLight})
_TYPE_NAMES = frozenset(light_type.name for light_type in _LIGHT_TYPES)
# How many problems a refusal names before counting the rest.
_NAMED_PROBLEM_LIMIT = 10
# A light's radiance is color times intensity.
_RADIANCE = ("color", "intensity")

# The properties the game reads (`rtx_lights_data.h` `LIST_LIGHT_CONSTANTS`), by `LightValues` field, and the types
# that use each (`LightData::toRtLight`).
_PROPERTIES = {
    "intensity": LightProperty("inputs:intensity", Sdf.ValueTypeNames.Float, 1.0, _LIGHT_TYPES, minimum=0.0),
    "exposure": LightProperty("inputs:exposure", Sdf.ValueTypeNames.Float, 0.0, _LIGHT_TYPES),
    "color": LightProperty(
        "inputs:color", Sdf.ValueTypeNames.Color3f, (1.0, 1.0, 1.0), _LIGHT_TYPES, minimum=0.0, maximum=1.0
    ),
    "enable_color_temperature": LightProperty(
        "inputs:enableColorTemperature", Sdf.ValueTypeNames.Bool, False, _LIGHT_TYPES
    ),
    # The game turns a temperature into a color with `UsdLuxBlackbodyTemperatureAsRgb`, which clamps it to 1000-10000 K.
    "color_temperature": LightProperty(
        "inputs:colorTemperature", Sdf.ValueTypeNames.Float, 6500.0, _LIGHT_TYPES, minimum=1000.0, maximum=10000.0
    ),
    "radius": LightProperty(
        "inputs:radius",
        Sdf.ValueTypeNames.Float,
        0.0,
        frozenset({LightTypes.CylinderLight, LightTypes.DiskLight, LightTypes.SphereLight}),
        minimum=0.0,
        maximum=_HALF_FLOAT_MAX,
    ),
    "width": LightProperty(
        "inputs:width", Sdf.ValueTypeNames.Float, 0.0, frozenset({LightTypes.RectLight}), minimum=0.0
    ),
    "height": LightProperty(
        "inputs:height", Sdf.ValueTypeNames.Float, 0.0, frozenset({LightTypes.RectLight}), minimum=0.0
    ),
    "length": LightProperty(
        "inputs:length", Sdf.ValueTypeNames.Float, 0.0, frozenset({LightTypes.CylinderLight}), minimum=0.0
    ),
    "angle": LightProperty("inputs:angle", Sdf.ValueTypeNames.Float, 0.0, frozenset({LightTypes.DistantLight})),
    "shaping_cone_angle": LightProperty("inputs:shaping:cone:angle", Sdf.ValueTypeNames.Float, 180.0, _SHAPED_TYPES),
    "shaping_cone_softness": LightProperty(
        "inputs:shaping:cone:softness",
        Sdf.ValueTypeNames.Float,
        0.0,
        _SHAPED_TYPES,
        minimum=0.0,
        maximum=_HALF_FLOAT_MAX,
    ),
    "shaping_focus": LightProperty(
        "inputs:shaping:focus", Sdf.ValueTypeNames.Float, 0.0, _SHAPED_TYPES, minimum=0.0, maximum=_HALF_FLOAT_MAX
    ),
    "volumetric_radiance_scale": LightProperty(
        "inputs:volumetric_radiance_scale",
        Sdf.ValueTypeNames.Float,
        1.0,
        _LIGHT_TYPES,
        minimum=0.0,
        maximum=_HALF_FLOAT_MAX,
    ),
}


class LightsCore:
    """Read and change the lights the game draws from the project, with the values the game uses."""

    def __init__(self, context_name: str):
        """
        Build the core for one USD context.

        Args:
            context_name: The USD context whose project holds the lights.
        """
        self._context_name = context_name
        self._context = get_context(context_name)
        # Whether each layer file sits in a capture folder, by real path; a path's answer never changes.
        self._capture_layers: dict[str, bool] = {}

    @staticmethod
    def get_light_types() -> list[LightTypes]:
        """Get the light types the game draws, by name."""
        return sorted(_LIGHT_TYPES, key=lambda light_type: light_type.name)

    @staticmethod
    def get_property_names(light_type: LightTypes) -> list[str]:
        """Get the `LightValues` fields the game reads for a light type, in field order."""
        return [name for name, light_property in _PROPERTIES.items() if light_type in light_property.light_types]

    @staticmethod
    def get_property(name: str) -> LightProperty:
        """Get how the game reads a `LightValues` field: its USD name and type, default, and the range it clamps to."""
        return _PROPERTIES[name]

    @staticmethod
    def join_problems(problems: list[str]) -> str:
        """Join a refusal's problems, naming the first ten and counting the rest."""
        more = len(problems) - _NAMED_PROBLEM_LIMIT
        return "; ".join(problems[:_NAMED_PROBLEM_LIMIT]) + (f"; and {more} more" if more > 0 else "")

    def get_light_paths(self, prim_path: str | None = None) -> list[str]:
        """
        Get the lights the game draws, in stage order: those a layer it reads defines inside a game light
        (`/RootNode/lights/light_<HASH>`) or inside a model that draws a mesh (`/RootNode/meshes/mesh_<HASH>`).

        Args:
            prim_path: Only the lights at or under this prim. An instance, or a prim in one, gives the lights of the
                same prim in its model.

        Raises:
            ValueError: No prim exists at the path, or the path is under an instance and its model has no such prim.
        """
        stage = self._context.get_stage()
        within = Sdf.Path.absoluteRootPath
        if prim_path is not None:
            if not stage.GetPrimAtPath(prim_path).IsValid():
                raise ValueError(f"No prim exists at {prim_path}.")
            within = Sdf.Path(self._get_model_path(prim_path))
            if within.HasPrefix(constants.ROOTNODE_INSTANCES):
                raise ValueError(f"{self._get_instance_problem(prim_path)}.")
        ignored_layers = self._get_ignored_layers(stage)
        return [
            light_path
            for anchor in self._get_anchors(within)
            for light_path in self._get_anchor_light_paths(anchor, within, ignored_layers)
        ]

    def get_lights(self, light_paths: list[str]) -> list[Light]:
        """
        Get where each light comes from and the values the game uses for it, in the order given.

        Args:
            light_paths: Paths `get_light_paths` returns.
        """
        stage = self._context.get_stage()
        ignored_layers = self._get_ignored_layers(stage)
        lights = []
        for light_path in light_paths:
            prim = stage.GetPrimAtPath(light_path)
            # Only a light the project defines keeps the game's defaults for what no project layer sets: the game merges
            # an override of one of its own lights with that light (`LightData::merge`).
            defined_in_project = any(
                spec.specifier == Sdf.SpecifierDef
                and spec.layer.identifier not in ignored_layers
                and not self._is_capture_layer(spec.layer)
                for spec in prim.GetPrimStack()
            )
            light_type = LightTypes[prim.GetTypeName()]
            values = {
                name: self._read_value(prim, _PROPERTIES[name], defined_in_project, ignored_layers)
                for name in self.get_property_names(light_type)
            }
            lights.append(
                Light(
                    path=light_path,
                    light_type=light_type,
                    source=self._get_source(prim),
                    values=LightValues(**values),
                )
            )
        return lights

    def set_light_values(
        self, values_by_path: dict[str, LightValues], light_types: dict[str, LightTypes] | None = None
    ) -> list[str]:
        """
        Write light values into the edit target as one undo step, skipping values a light already uses.

        Args:
            values_by_path: The values to write, by light path; None keeps a value. A light in an instance gives the
                same light in its model.
            light_types: Each light's expected type, where the caller states one.

        Returns:
            The paths of the lights the write acted on, in their models, in the order given.

        Raises:
            ValueError: The write would not reach the game, or two paths name the same light; nothing is written and the
                first ten problems are named.
            RuntimeError: Kit could not write a value; earlier writes stay in the undo step.
        """
        LayerManagerCore(self._context_name).require_replacement_edit_target()
        model_paths = {path: self._get_model_path(path) for path in values_by_path}
        repeated = sorted(path for path, count in Counter(model_paths.values()).items() if count > 1)
        if repeated:
            raise ValueError(
                f"Each light can be listed once, also through an instance: {self.join_problems(repeated)}."
            )
        values_by_path = {model_paths[path]: values for path, values in values_by_path.items()}
        light_types = {self._get_model_path(path): light_type for path, light_type in (light_types or {}).items()}
        changes_by_path = self._get_changes_to_write(values_by_path, light_types)
        # Opening an undo group clears Kit's redo history, even when the group stays empty.
        if any(changes_by_path.values()):
            with group(remove_if_empty=True):
                self._write_values(changes_by_path)
        return list(values_by_path)

    def create_lights(self, new_lights: list[NewLight]) -> list[str]:
        """
        Create lights with the light creator's defaults and the given values, as one undo step.

        Args:
            new_lights: The lights to create; a taken name gets a number added. A parent in an instance gives the same
                prim in its model, so the light shows at every instance of that model.

        Returns:
            The new lights' paths, in the order given.

        Raises:
            ValueError: A light would not reach the game; nothing is created and the first ten problems are named.
            RuntimeError: Kit could not create a light or write a value; earlier changes stay in the undo step.
        """
        LayerManagerCore(self._context_name).require_replacement_edit_target()
        new_lights = [
            dataclasses.replace(new_light, parent_path=self._get_model_path(new_light.parent_path))
            for new_light in new_lights
        ]
        problems = []
        draws_mesh = {}
        for new_light in new_lights:
            problems.extend(self._get_new_light_problems(new_light, draws_mesh))
        if problems:
            raise ValueError(f"{self.join_problems(problems)}.")
        stage = self._context.get_stage()
        meters_per_unit = UsdGeom.GetStageMetersPerUnit(stage)
        light_paths = []
        with group(remove_if_empty=True):
            for new_light in new_lights:
                name = new_light.name if new_light.name is not None else new_light.light_type.name
                light_path = get_stage_next_free_path(
                    stage, str(Sdf.Path(new_light.parent_path).AppendChild(name)), False
                )
                created, _ = execute(
                    "CreatePrim",
                    prim_type=new_light.light_type.name,
                    prim_path=light_path,
                    attributes=default_light_attributes(new_light.light_type.name, meters_per_unit),
                    select_new_prim=False,
                    context_name=self._context_name,
                )
                if not created or not stage.GetPrimAtPath(light_path).IsValid():
                    raise RuntimeError(f"Could not create the light {light_path}. See the Kit log for the cause.")
                light_paths.append(light_path)
            self._write_values(
                {
                    light.path: self._get_changes(light, new_light.values)
                    for light, new_light in zip(self.get_lights(light_paths), new_lights)
                }
            )
        return light_paths

    @staticmethod
    def get_instance_light_path(parent_path: str, light_path: str) -> str | None:
        """
        Get where the instance a new light's parent was given in shows the light; None for a parent outside instances.

        Args:
            parent_path: The parent given to `create_lights`.
            light_path: The path `create_lights` returned for that light, in the model.
        """
        parent = Sdf.Path(parent_path)
        if not parent.HasPrefix(constants.ROOTNODE_INSTANCES):
            return None
        return str(parent.AppendChild(Sdf.Path(light_path).name))

    def delete_lights(self, light_paths: list[str]) -> list[str]:
        """
        Delete lights the project added from every layer that defines them, as one undo step.

        Args:
            light_paths: The lights' paths. A light in an instance gives the same light in its model.

        Returns:
            The layers the delete changed, for a caller that saves by hand.

        Raises:
            ValueError: A path is not a light the project added; nothing is deleted and the first ten are named.
            RuntimeError: Kit left a light in place.
        """
        stage = self._context.get_stage()
        light_paths = list(dict.fromkeys(self._get_model_path(light_path) for light_path in light_paths))
        problems = []
        not_added = False
        for light_path in light_paths:
            light = stage.GetPrimAtPath(light_path)
            if Sdf.Path(light_path).HasPrefix(constants.ROOTNODE_INSTANCES):
                problems.append(self._get_instance_problem(light_path))
            elif not light.IsValid() or light.GetTypeName() not in _TYPE_NAMES:
                problems.append(f"{light_path} is not a light")
            elif (source := self._get_source(light)) != LightSource.PROJECT:
                not_added = True
                problems.append(
                    f"{light_path} comes from {'the game' if source == LightSource.GAME else 'an asset file'}"
                )
        if problems:
            remedy = " Only lights the project added can be deleted: to turn a light off, set its intensity to 0."
            raise ValueError(f"{self.join_problems(problems)}.{remedy if not_added else ''}")
        changed_layers = [
            layer.identifier
            for layer in stage.GetLayerStack(includeSessionLayers=False)
            if any(layer.GetPrimAtPath(light_path) for light_path in light_paths)
        ]
        # Kit's delete, not `Setup.delete_prim`: its parent clean-up can drop a parent's whole spec, material binding
        # included.
        execute("DeletePrims", paths=light_paths, context_name=self._context_name)
        remaining = [light_path for light_path in light_paths if stage.GetPrimAtPath(light_path).IsValid()]
        if remaining:
            # Kit's delete skips a layer it cannot edit without raising, so there may be no log entry to point at.
            raise RuntimeError(
                f"Could not delete {', '.join(remaining)}: Kit left them in the stage. Check that the layers defining "
                "them can be edited."
            )
        return changed_layers

    def _get_changes_to_write(
        self, values_by_path: dict[str, LightValues], light_types: dict[str, LightTypes]
    ) -> dict[str, dict[str, LightPropertyValue]]:
        """
        Get the values each light's write changes, refusing a batch the game would not use.

        Raises:
            ValueError: A path is not a light the game draws, or a change would not reach the game.
        """
        stage = self._context.get_stage()
        ignored_layers = self._get_ignored_layers(stage)
        anchors = {}
        for light_path in values_by_path:
            if (anchor := self._get_anchor(Sdf.Path(light_path))) is not None:
                anchors[anchor.GetPath()] = anchor
        drawn = {
            light_path
            for anchor in anchors.values()
            for light_path in self._get_anchor_light_paths(anchor, Sdf.Path.absoluteRootPath, ignored_layers)
        }
        not_drawn = [
            self._get_instance_problem(light_path)
            if Sdf.Path(light_path).HasPrefix(constants.ROOTNODE_INSTANCES)
            else f"{light_path} is not a light the game draws"
            for light_path in values_by_path
            if light_path not in drawn
        ]
        if not_drawn:
            raise ValueError(f"Use the paths list_lights returns: {self.join_problems(not_drawn)}.")
        edit_target = stage.GetEditTarget().GetLayer()
        stronger_layers = []
        for layer in stage.GetLayerStack(includeSessionLayers=False):
            if layer == edit_target:
                break
            if layer.identifier not in ignored_layers:
                stronger_layers.append(layer)
        changes_by_path = {}
        problems = []
        for light in self.get_lights(list(values_by_path)):
            if light_types.get(light.path, light.light_type) != light.light_type:
                problems.append(f"{light.path} is a {light.light_type.name}, and a light's type cannot change")
                continue
            values = values_by_path[light.path]
            value_problems = self._get_value_problems(light.path, light.light_type, values, light.values)
            if value_problems:
                problems.extend(value_problems)
                continue
            changes_by_path[light.path] = self._get_changes(light, values)
            for name in changes_by_path[light.path]:
                property_path = Sdf.Path(light.path).AppendProperty(_PROPERTIES[name].usd_name)
                for layer in stronger_layers:
                    spec = layer.GetPropertyAtPath(property_path)
                    if spec and spec.HasDefaultValue():
                        problems.append(
                            f"{light.path}'s {name} is set in {layer.identifier}, a layer stronger than the edit "
                            "target, which would hide the change: make that layer the edit target"
                        )
                        break
        if problems:
            raise ValueError(f"{self.join_problems(problems)}.")
        return changes_by_path

    def _get_new_light_problems(self, new_light: NewLight, draws_mesh: dict[Sdf.Path, bool]) -> list[str]:
        """Find what keeps the game from drawing a new light; `draws_mesh` caches each model's mesh check."""
        label = f"The new light under {new_light.parent_path}"
        if new_light.light_type not in _LIGHT_TYPES:
            types = ", ".join(light_type.name for light_type in self.get_light_types())
            return [f"{label} is a {new_light.light_type.name}, which the game does not draw from a mod: use {types}"]
        problems = []
        name = new_light.name if new_light.name is not None else new_light.light_type.name
        if not name:
            problems.append(f"{label} has an empty name")
        # Sdf, unlike Tf, accepts UTF-8 identifiers, as USD prim names do.
        elif not Sdf.Path.IsValidIdentifier(name):
            suggested = Tf.MakeValidIdentifier(f"_{name}" if name[0].isdigit() else name)
            problems.append(
                f"{label} has the name '{name}', which USD refuses: use letters, digits and underscores, starting with "
                f"a letter or underscore, for example '{suggested}'"
            )
        parent_problem = self._get_parent_problem(new_light.parent_path, new_light.light_type, draws_mesh)
        if parent_problem:
            problems.append(parent_problem)
        # A new light's color temperature is off until the request turns it on.
        problems.extend(
            self._get_value_problems(
                label,
                new_light.light_type,
                new_light.values,
                LightValues(enable_color_temperature=False),
                require_change=False,
            )
        )
        return problems

    def _get_parent_problem(
        self, parent_path: str, light_type: LightTypes, draws_mesh: dict[Sdf.Path, bool]
    ) -> str | None:
        """Find what keeps the game from drawing a light of a type under a prim; `draws_mesh` caches mesh checks."""
        parent = self._context.get_stage().GetPrimAtPath(parent_path)
        if not parent.IsValid():
            return f"No prim exists at {parent_path}"
        if parent.GetPath().HasPrefix(constants.ROOTNODE_INSTANCES):
            return self._get_instance_problem(parent_path)
        if not parent.IsActive():
            return f"{parent_path} is inactive, so the game skips it and everything under it"
        anchor = self._get_anchor(parent.GetPath())
        if anchor is None:
            return (
                f"The game draws a new light only inside a model ({constants.MESH_PATH}<HASH>) or one of its own "
                f"lights ({constants.LIGHT_PATH}<HASH>), or under a prim inside one, and {parent_path} is neither"
            )
        anchor_path = anchor.GetPath()
        if anchor_path.HasPrefix(constants.ROOTNODE_MESHES):
            if light_type == LightTypes.DistantLight:
                return (
                    f"A distant light lights the whole scene, so it goes under one of the game's lights "
                    f"({constants.LIGHT_PATH}<HASH>), not inside a model such as {parent_path}, where it would "
                    "repeat at every instance"
                )
            if anchor_path not in draws_mesh:
                draws_mesh[anchor_path] = any(
                    prim.IsA(UsdGeom.Mesh) for prim in Usd.PrimRange(anchor, _DRAWN_PREDICATE)
                )
            if not draws_mesh[anchor_path]:
                return f"{anchor_path} draws no mesh, so the game drops the lights inside it"
        return None

    @staticmethod
    def _get_value_problems(
        label: str, light_type: LightTypes, values: LightValues, current: LightValues, require_change: bool = True
    ) -> list[str]:
        """
        Find what keeps the game from using values on a light of a type.

        Args:
            label: How the refusal names the light.
            light_type: The light's type.
            values: The values to write; None keeps a property.
            current: The values the light uses.
            require_change: Whether giving no property at all is a problem.
        """
        given = {name: value for name, value in dataclasses.asdict(values).items() if value is not None}
        if require_change and not given:
            return [f"{label} has no property to change"]
        names = LightsCore.get_property_names(light_type)
        foreign = sorted(given.keys() - set(names))
        if foreign:
            return [f"{label} is a {light_type.name}, which has no {', '.join(foreign)} (it has {', '.join(names)})"]
        problems = []
        for name, value in given.items():
            light_property = _PROPERTIES[name]
            if not light_property.is_in_range(value):
                problems.append(
                    f"{label}'s {name} {value} is outside the range the game uses, {light_property.minimum:g} to "
                    f"{light_property.maximum:g}"
                )
        enabled = (
            values.enable_color_temperature
            if values.enable_color_temperature is not None
            else current.enable_color_temperature
        )
        # A color temperature USD stores as the light's own, as a listed entry sent back carries, is no change.
        changes_temperature = values.color_temperature is not None and not LightsCore._is_same_value(
            values.color_temperature, current.color_temperature
        )
        if changes_temperature and not enabled:
            problems.append(
                f"{label} uses color_temperature only while enable_color_temperature is true: send both to change it"
            )
        return problems

    def _write_values(self, changes_by_path: dict[str, dict[str, LightPropertyValue]]) -> None:
        """
        Write the changed values into the edit target, one Kit command per value.

        Raises:
            RuntimeError: Kit could not write a value.
        """
        edit_target = self._context.get_stage().GetEditTarget().GetLayer()
        for light_path, changes in changes_by_path.items():
            for name, value in changes.items():
                light_property = _PROPERTIES[name]
                # prev=None: undo then restores the edit target's own spec, or removes the one this write created,
                # instead of writing the composed previous value into the edit target.
                changed, result = execute(
                    "ChangeProperty",
                    prop_path=Sdf.Path(light_path).AppendProperty(light_property.usd_name),
                    value=Gf.Vec3f(*value) if light_property.value_type == Sdf.ValueTypeNames.Color3f else value,
                    prev=None,
                    type_to_create_if_not_exist=light_property.value_type,
                    target_layer=edit_target,
                    usd_context_name=self._context_name,
                )
                if not changed or result is False:
                    raise RuntimeError(f"Could not set {name} on {light_path}. See the Kit log for the cause.")

    @staticmethod
    def _get_changes(light: Light, values: LightValues) -> dict[str, LightPropertyValue]:
        """
        Get the values that differ from what a light uses; None keeps a value. Changing a captured distant light's color
        or intensity writes both: the game re-splits that light's radiance (`LightData::createFromDirectional`) and
        would pair a lone value with its own other half.
        """
        current = dataclasses.asdict(light.values)
        changes = {
            name: value
            for name, value in dataclasses.asdict(values).items()
            if value is not None and not LightsCore._is_same_value(value, current[name])
        }
        if (
            light.source == LightSource.GAME
            and light.light_type == LightTypes.DistantLight
            and changes.keys() & _RADIANCE
        ):
            changes = {name: current[name] for name in _RADIANCE} | changes
        return changes

    @staticmethod
    def _is_same_value(requested: LightPropertyValue, current: LightPropertyValue | None) -> bool:
        """
        Get whether writing a value changes nothing, at the float precision USD stores; None is a property the type
        lacks.
        """
        if isinstance(requested, bool) or current is None:
            return requested == current
        if isinstance(requested, tuple):
            return all(LightsCore._is_same_value(wanted, used) for wanted, used in zip(requested, current))
        return struct.pack("f", requested) == struct.pack("f", current)

    @staticmethod
    def _get_instance_problem(path: str) -> str:
        """Say that a path is under an instance whose model has no prim for it."""
        return f"{path} is under an instance, and its model has no such prim"

    def _get_model_path(self, path: str) -> str:
        """Get the same prim in the model for a path in an instance; any other path stays as it is."""
        # `get_prototype` also maps a game light named with a suffix, `light_<HASH>_<n>`, to `mesh_<HASH>`.
        if not Sdf.Path(path).HasPrefix(constants.ROOTNODE_INSTANCES):
            return path
        prototype = get_prototype(self._context.get_stage().GetPrimAtPath(path))
        return str(prototype.GetPath()) if prototype else path

    def _get_anchor(self, path: Sdf.Path) -> Usd.Prim | None:
        """
        Get the active child of `/RootNode/lights` named for a game light, or of `/RootNode/meshes` named for a model,
        at or above a path, from the path alone; None when there is none.
        """
        for root_path, name_pattern in _ANCHOR_ROOTS:
            if path.HasPrefix(root_path) and path != root_path:
                anchor = self._context.get_stage().GetPrimAtPath(path.GetPrefixes()[root_path.pathElementCount])
                # The checks `GetChildren` makes, so this finds the anchors `_get_anchors` lists.
                if (
                    anchor.IsValid()
                    and anchor.IsActive()
                    and anchor.IsLoaded()
                    and anchor.IsDefined()
                    and not anchor.IsAbstract()
                    and name_pattern.fullmatch(anchor.GetName())
                ):
                    return anchor
                return None
        return None

    def _get_anchors(self, within: Sdf.Path) -> list[Usd.Prim]:
        """Get the anchors at or under a path, game lights first; a path inside an anchor gives that anchor alone."""
        anchor = self._get_anchor(within)
        if anchor is not None:
            return [anchor]
        stage = self._context.get_stage()
        anchors = []
        for root_path, name_pattern in _ANCHOR_ROOTS:
            if root_path.HasPrefix(within):
                root = stage.GetPrimAtPath(root_path)
                if root.IsValid():
                    anchors.extend(child for child in root.GetChildren() if name_pattern.fullmatch(child.GetName()))
        return anchors

    def _get_anchor_light_paths(self, anchor: Usd.Prim, within: Sdf.Path, ignored_layers: set[str]) -> list[str]:
        """Get the paths of the lights the game draws inside one anchor, at or under `within`, in stage order."""
        anchor_lights = []
        draws_mesh = anchor.GetPath().HasPrefix(constants.ROOTNODE_LIGHTS)
        for prim in Usd.PrimRange(anchor, _DRAWN_PREDICATE):
            draws_mesh = draws_mesh or prim.IsA(UsdGeom.Mesh)
            if (
                prim.GetTypeName() in _TYPE_NAMES
                and prim.GetPath().HasPrefix(within)
                # A light only the project file or the session layer defines does not exist for the game.
                and any(
                    spec.specifier == Sdf.SpecifierDef and spec.layer.identifier not in ignored_layers
                    for spec in prim.GetPrimStack()
                )
                # The game skips a game light whose references a layer it reads empties (`explicitlyNoReferences`), but
                # still draws the lights under it.
                and not (prim == anchor and self._has_no_references(anchor, ignored_layers))
            ):
                anchor_lights.append(prim)
        # The game drops the lights of a model that draws no mesh (`SceneManager::processReplacementLights`).
        return [str(prim.GetPath()) for prim in anchor_lights] if draws_mesh else []

    def _get_ignored_layers(self, stage: Usd.Stage) -> set[str]:
        """
        Get the identifiers of the layers the game never reads: the session layers, and the project file unless it is
        the mod.
        """
        local = {layer.identifier for layer in stage.GetLayerStack(includeSessionLayers=False)}
        ignored = {layer.identifier for layer in stage.GetLayerStack(includeSessionLayers=True)} - local
        root = stage.GetRootLayer()
        if root not in LayerManagerCore(self._context_name).get_replacement_layers():
            ignored.add(root.identifier)
        return ignored

    def _get_source(self, prim: Usd.Prim) -> LightSource:
        """
        Get where a light comes from: the game for one the capture holds, an asset for one an asset's file brings in,
        else the project.
        """
        if Setup.prim_is_from_a_capture_reference(prim, self._capture_layers):
            return LightSource.GAME
        if check_ancestral(prim):
            return LightSource.ASSET
        return LightSource.PROJECT

    def _is_capture_layer(self, layer: Sdf.Layer) -> bool:
        """Get whether a layer's file sits in a capture folder; the capture stands in for the game's own lights."""
        if not layer.realPath:
            return False
        if layer.realPath not in self._capture_layers:
            self._capture_layers[layer.realPath] = is_layer_from_capture(layer.realPath)
        return self._capture_layers[layer.realPath]

    def _has_no_references(self, prim: Usd.Prim, ignored_layers: set[str]) -> bool:
        """Get whether a layer the game reads gives a prim an explicitly empty reference list (`references = None`)."""
        return any(
            spec.referenceList.isExplicit and not spec.referenceList.explicitItems
            for spec in prim.GetPrimStack()
            if spec.layer.identifier not in ignored_layers and not self._is_capture_layer(spec.layer)
        )

    def _read_value(
        self, light: Usd.Prim, light_property: LightProperty, defined_in_project: bool, ignored_layers: set[str]
    ) -> LightPropertyValue:
        """
        Read the value the game uses for one property of a light, clamped to the game's range.

        The game reads the `inputs:` name once a layer it reads authors it, and the legacy name otherwise
        (`LightData::getLightAttribute`), taking the strongest value; a value block gives none, and a light the project
        defines falls back to the schema. With no project value, the capture's stands in for a game light the project
        overrides.

        Args:
            light: The light.
            light_property: How the game reads the property.
            defined_in_project: Whether a project layer defines the light, so the capture does not stand in for it.
            ignored_layers: The layers the game never reads, by identifier.
        """
        project_name = None
        project_found = False
        project_value = None
        capture_found = False
        capture_value = None
        for usd_name in (light_property.usd_name, light_property.legacy_name):
            attribute = light.GetAttribute(usd_name)
            reads_project = project_name is None
            for spec in attribute.GetPropertyStack():
                if spec.layer.identifier in ignored_layers:
                    continue
                if self._is_capture_layer(spec.layer):
                    if not capture_found and spec.HasDefaultValue():
                        capture_found = True
                        capture_value = light_property.read(spec.default, spec.typeName)
                elif reads_project:
                    project_name = usd_name
                    if not project_found and spec.HasDefaultValue():
                        project_found = True
                        project_value = light_property.read(spec.default, spec.typeName)
        if project_name is not None and not project_found and defined_in_project:
            fallback = light.GetPrimDefinition().GetAttributeFallbackValue(project_name)
            if fallback is not None:
                project_value = light_property.read(fallback, light_property.value_type)
        if project_value is not None:
            value = project_value
        elif capture_value is not None and not defined_in_project:
            value = capture_value
        else:
            value = light_property.default
        return light_property.clamp(value)
