"""
* SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

__all__ = ["LightGizmosLayer"]

import carb
import omni.usd
from carb.eventdispatcher import get_eventdispatcher
from lightspeed.common.constants import VIEWPORT_MENU_SHOW_BY_TYPE
from lightspeed.trex.viewports.manipulators.global_selection import GlobalSelection
from omni.flux.utils.widget.opengl_scene_view import OpenGLSceneViewRefresher
from omni.kit.scene_view.opengl import ViewportOpenGLSceneView
from omni.kit.viewport.menubar.core import CategoryCollectionItem, CategoryStateItem
from omni.kit.viewport.menubar.display import get_instance as _get_menubar_instance
from pxr import Tf, Usd, UsdGeom, UsdLux

from .manipulator import LightGizmosManipulator
from .model import LightGizmosModel

CARB_SETTING_GIZMO_SCALE = "/persistent/app/viewport/gizmo/scale"
CARB_SETTING_CONST_GIZMO_SCALE = "/persistent/app/viewport/gizmo/constantScale"
CARB_SETTING_CONST_SCALE_ENABLED = "/persistent/app/viewport/gizmo/constantScaleEnabled"
SETTING_LIGHT_MANIPULATOR_VISIBLE = "/persistent/app/viewport/manipulator/lightManipulatorsVisible"
SETTING_LIGHT_INTENSITY_CONTROLS_VISIBLE = "/persistent/app/viewport/manipulator/lightIntensityControlsVisible"
SETTING_SPOTLIGHT_CONE_VISIBLE = "/persistent/app/viewport/manipulator/spotlightConeVisible"


class LightGizmosLayer:
    """The Object Info Manupulator, placed into a Viewport"""

    def __init__(self, desc: dict):
        self._scene_view = None
        self._scene_view_refresher = None
        self._viewport_api = desc.get("viewport_api")

        # Save the UsdContext name (we currently only work with single Context)
        self._usd_context_name = self._viewport_api.usd_context_name
        usd_context = self._get_context()

        # Track selection
        self._stage_event_sub = [
            get_eventdispatcher().observe_event(
                event_name=usd_context.stage_event_name(omni.usd.StageEventType.SELECTION_CHANGED),
                on_event=self._on_selection_changed,
                observer_name="lightspeed.light.gizmos:LightGizmosLayer._on_selection_changed",
            ),
            get_eventdispatcher().observe_event(
                event_name=usd_context.stage_event_name(omni.usd.StageEventType.OPENED),
                on_event=self._on_stage_opened,
                observer_name="lightspeed.light.gizmos:LightGizmosLayer._on_stage_opened",
            ),
            get_eventdispatcher().observe_event(
                event_name=usd_context.stage_event_name(omni.usd.StageEventType.HIERARCHY_CHANGED),
                on_event=self._on_hierarchy_changed,
                observer_name="lightspeed.light.gizmos:LightGizmosLayer._on_hierarchy_changed",
            ),
            get_eventdispatcher().observe_event(
                event_name=usd_context.stage_event_name(omni.usd.StageEventType.ACTIVE_LIGHT_COUNTS_CHANGED),
                on_event=self._on_hierarchy_changed,
                observer_name="lightspeed.light.gizmos:LightGizmosLayer._on_hierarchy_changed",
            ),
            get_eventdispatcher().observe_event(
                event_name=usd_context.stage_event_name(omni.usd.StageEventType.CLOSED),
                on_event=self._on_stage_closed,
                observer_name="lightspeed.light.gizmos:LightGizmosLayer._on_stage_closed",
            ),
        ]
        self._stage_listener = None
        self._current_stage = None
        self._ignore_update = False

        self._gizmo_scale = 1.0

        self._light_visible_setting = f"/persistent/app/viewport/{self._viewport_api.id}/scene/lights/visible"

        isettings = carb.settings.get_settings()
        isettings.set_default(self._light_visible_setting, True)
        isettings.set_default(SETTING_LIGHT_MANIPULATOR_VISIBLE, True)
        isettings.set_default(SETTING_LIGHT_INTENSITY_CONTROLS_VISIBLE, False)
        isettings.set_default(SETTING_SPOTLIGHT_CONE_VISIBLE, True)
        isettings.subscribe_to_node_change_events(self._light_visible_setting, self._light_gizmo_setting_change)
        isettings.subscribe_to_node_change_events(CARB_SETTING_GIZMO_SCALE, self._light_gizmo_setting_change)
        isettings.subscribe_to_node_change_events(CARB_SETTING_CONST_GIZMO_SCALE, self._light_gizmo_setting_change)
        isettings.subscribe_to_node_change_events(CARB_SETTING_CONST_SCALE_ENABLED, self._light_gizmo_setting_change)

        # Create a default SceneView (it has a default camera-model)
        self._scene_view = ViewportOpenGLSceneView(self._viewport_api, visible=True)
        self._scene_view_refresher = OpenGLSceneViewRefresher(self._scene_view)

        # Register the SceneView with the Viewport to get projection and view updates
        self._viewport_api.add_scene_view(self._scene_view)

        self._manipulators = {}

        # Trigger a settings update to obtain defaults
        self._light_gizmo_setting_change(None, carb.settings.ChangeEventType.CHANGED)
        self._add_menubar_items()

    def __del__(self):
        self.destroy()

    def _add_menubar_items(self):
        inst = _get_menubar_instance()
        if not inst:
            self.__menubar_items = []
            return
        # The viewport menubar API only supports registering custom top-level items in Show By Type.
        # Keep both light-related toggles under one owner here so we can expose a single Lights section.
        lights_collection_item = CategoryCollectionItem(
            "Lights",
            [
                CategoryStateItem("Gizmos", setting_path=self._light_visible_setting, hotkey_text="Ctrl + L"),
                CategoryStateItem("Manipulators", setting_path=SETTING_LIGHT_MANIPULATOR_VISIBLE),
                CategoryStateItem("Intensity Controls", setting_path=SETTING_LIGHT_INTENSITY_CONTROLS_VISIBLE),
                CategoryStateItem("Spotlight Cones", setting_path=SETTING_SPOTLIGHT_CONE_VISIBLE),
            ],
        )
        self.__menubar_items = [lights_collection_item]
        for menubar_item in self.__menubar_items:
            inst.register_custom_category_item(VIEWPORT_MENU_SHOW_BY_TYPE, menubar_item)

    def _remove_menubar_items(self):
        inst = _get_menubar_instance()
        if not inst:
            return
        for item in self.__menubar_items:
            inst.deregister_custom_category_item(VIEWPORT_MENU_SHOW_BY_TYPE, item)

    def _light_gizmo_setting_change(self, item: carb.dictionary.Item, event_type: carb.settings.ChangeEventType):
        if event_type != carb.settings.ChangeEventType.CHANGED:
            return
        self.visible = bool(carb.settings.get_settings().get(self._light_visible_setting))
        self.gizmo_scale = self._get_global_gizmo_scale()

    def _get_global_gizmo_scale(self):
        try:
            if bool(carb.settings.get_settings().get(CARB_SETTING_CONST_SCALE_ENABLED)):
                return float(carb.settings.get_settings().get(CARB_SETTING_CONST_GIZMO_SCALE)) * 0.1
            return float(carb.settings.get_settings().get(CARB_SETTING_GIZMO_SCALE))
        except TypeError:  # for when carb setting hasn't been initialized yet
            return 1.0

    @property
    def name(self):
        return "Light Gizmos"

    @property
    def categories(self):
        return ["scene"]

    @property
    def visible(self):
        return self._scene_view.visible if self._scene_view is not None else False

    @visible.setter
    def visible(self, value):
        if self._scene_view is not None:
            self._scene_view.visible = value

    @property
    def gizmo_scale(self):
        return self._gizmo_scale

    @gizmo_scale.setter
    def gizmo_scale(self, value):
        if self._gizmo_scale != value:
            self._gizmo_scale = value
            for manipulator in self._manipulators.values():
                manipulator.model.set_gizmo_scale(value)

    def _get_context(self) -> Usd.Stage:
        # Get the UsdContext we are attached to
        return omni.usd.get_context(self._usd_context_name)

    def destroy(self):
        if self._scene_view_refresher:
            self._scene_view_refresher.destroy()
            self._scene_view_refresher = None
        if self._scene_view and self._viewport_api:
            # Be a good citizen, and un-register the SceneView from Viewport updates
            self._viewport_api.remove_scene_view(self._scene_view)
        self._remove_menubar_items()
        self._revoke_listeners()
        self._destroy_manipulators()
        # Remove our references to these objects
        self._viewport_api = None
        self._scene_view = None
        self._stage_event_sub = None

    def _revoke_listeners(self):
        # Revoke any existing listeners
        if self._stage_listener:
            self._stage_listener.Revoke()
            self._stage_listener = None

    def _on_selection_changed(self, _event):
        """Update global selection when the scene view exists.

        Args:
            _event: Unused selection event.
        """
        if not self._scene_view:
            return
        # TODO: There may be a better place to wire up this event. The list of manipulators is not used.
        GlobalSelection.get_instance().on_selection_changed(
            self._get_context(), self._viewport_api, list(self._manipulators.values())
        )

    def _on_stage_opened(self, _event):
        """Store the open stage and create its listener when the scene view exists.

        Args:
            _event: Unused stage event.
        """
        if not self._scene_view:
            return
        self._current_stage = self._get_context().get_stage()
        self._create_listener(self._current_stage)

    def _on_hierarchy_changed(self, _event):
        """Recreate light manipulators for the context stage when the scene view exists.

        Args:
            _event: Unused hierarchy event.
        """
        if not self._scene_view:
            return
        stage = self._get_context().get_stage()
        # Create the manipulators
        self._create_manipulators(stage)

    def _on_stage_closed(self, _event):
        """Revoke listeners and destroy manipulators when the scene view exists.

        Args:
            _event: Unused stage event.
        """
        if not self._scene_view:
            return
        self._revoke_listeners()
        self._destroy_manipulators()

    def _create_listener(self, stage):
        # Do no work if there is no stage
        if not stage:
            return
        # Add a Tf.Notice listener to update the transforms of all lights
        if self._stage_listener:
            self._revoke_listeners()
        self._stage_listener = Tf.Notice.Register(Usd.Notice.ObjectsChanged, self._notice_changed, stage)

    def _notice_changed(self, notice, stage):
        """Called by Tf.Notice"""
        # Check to see if we need to update some transforms
        if self._ignore_update or stage != self._current_stage:
            return
        self._ignore_update = True
        for path in notice.GetChangedInfoOnlyPaths():
            if not path.IsPropertyPath():
                continue
            prim_path = str(path.GetPrimPath())
            if prim_path in self._manipulators:
                self._manipulators[prim_path].model.update_from_prim()
            else:
                # Update on any parent transformation changes too
                for manipulator in self._manipulators.values():
                    if not manipulator.model.get_prim_path().startswith(prim_path):
                        continue
                    if UsdGeom.Xformable.IsTransformationAffectedByAttrNamed(path.name):
                        manipulator.model.update_from_prim()
        self._ignore_update = False

    def _create_manipulators(self, stage):
        # Do no work if there is no stage
        if not stage:
            return

        # Release stale manipulators
        self._destroy_manipulators()

        # trigger settings update
        self._light_gizmo_setting_change(None, carb.settings.ChangeEventType.CHANGED)

        # Add the manipulator into the SceneView's scene
        with self._scene_view.scene:
            lights = [
                prim
                for prim in stage.TraverseAll()
                if (prim.HasAPI(UsdLux.LightAPI) if hasattr(UsdLux, "LightAPI") else prim.IsA(UsdLux.Light))
            ]
            for light in lights:
                manipulator = LightGizmosManipulator(
                    self._viewport_api, model=LightGizmosModel(light, self._usd_context_name, self._gizmo_scale)
                )
                self._manipulators[str(light.GetPrimPath())] = manipulator
            GlobalSelection.get_instance().set_manipulators(self._manipulators)

    def _destroy_manipulators(self):
        if self._scene_view:
            self._scene_view.scene.clear()

        # Release stale manipulators
        for manipulator in self._manipulators.values():
            manipulator.destroy()
        self._manipulators = {}
        GlobalSelection.get_instance().set_manipulators(self._manipulators)
