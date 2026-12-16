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

from unittest.mock import patch

import omni.kit.undo
from carb.input import KEYBOARD_MODIFIER_FLAG_CONTROL, KeyboardInput
from carb.settings import get_settings as _get_settings
from omni import ui
from omni.flux.prim_name.core.core import PrimNameCore
from omni.flux.prim_name.widget import UsdPrimNameField
from omni.kit import ui_test
from omni.kit.test import AsyncTestCase
from omni.usd import create_context as _create_context
from omni.usd import destroy_context as _destroy_context
from pxr import Sdf, Usd

__all__ = ["TestNicknameIndicator"]

_CONTEXT_NAME = "prim_name_widget_indicator_test"
_INDICATOR_SELECTOR = "VStack[*].identifier=='prim_nickname_indicator'"


class TestNicknameIndicator(AsyncTestCase):
    """Test nickname display and editing with real fields and stages."""

    async def setUp(self) -> None:
        """Create a prim with a nickname and a window for the fields."""
        settings = _get_settings()
        setting_path = "/exts/omni.flux.prim_name.core/display_nicknames"
        previous_setting = settings.get(setting_path)
        if previous_setting is None:
            self.addCleanup(settings.destroy_item, setting_path)
        else:
            self.addCleanup(settings.set, setting_path, previous_setting)
        settings.set_bool(setting_path, True)

        self._context = _create_context(_CONTEXT_NAME)
        self.addCleanup(omni.kit.undo.clear_history)
        self.addCleanup(_destroy_context, _CONTEXT_NAME)
        opened, error = await self._context.new_stage_async()
        self.assertTrue(opened, error)
        self._core = PrimNameCore(context_name=_CONTEXT_NAME)
        self.addCleanup(self._core.destroy)
        self._prim_path = self._define_prim("/World/Door", "Front Door").GetPath()
        title = self.id().rsplit(".", 1)[-1]
        self._window = ui.Window(
            title, width=ui.Pixel(300), height=ui.Pixel(150), flags=ui.WINDOW_FLAGS_NO_SAVED_SETTINGS
        )
        self.addCleanup(self._window.destroy)
        self.addCleanup(setattr, self._window, "visible", False)

    async def tearDown(self) -> None:
        """Close the test stage."""
        await self._context.close_stage_async()

    async def test_click_indicator_when_editing_is_disabled_toggles_shared_name(self):
        """Switch both fields for the clicked prim and leave the other prim unchanged."""
        neighbor = self._define_prim("/World/Window", "Side Window")
        readonly_label = "Label[*].identifier=='readonly_door'"
        editable_label = "Label[*].identifier=='editable_door'"
        neighbor_label = "Label[*].identifier=='neighbor'"
        row_selector = "VStack[*].identifier=='readonly_row'"
        dot_selector = "**/Circle[*].identifier=='has_nickname_state_widget_image'"

        # Show two fields for the door and one for a different prim.
        with self._window.frame, ui.VStack():
            with ui.VStack(identifier="readonly_row"):
                self._create_field(self._prim_path, "readonly_door", enabled=False)
            self._create_field(self._prim_path, "editable_door")
            self._create_field(neighbor.GetPath(), "neighbor")

        # Both door fields show the nickname. The read-only field has an active dot.
        await self._wait_for_widget(readonly_label, text="Front Door")
        await self._wait_for_widget(editable_label, text="Front Door")
        await self._wait_for_widget(neighbor_label, text="Side Window")
        row = await self._wait_for_widget(row_selector)
        dot = row.find(dot_selector)
        self.assertTrue(dot.widget.visible)
        self.assertEqual(dot.widget.name, "PrimNicknameIndicatorActive")

        # Click the dot. The door fields show the prim name and the neighbor still shows its nickname.
        await dot.click()
        await ui_test.human_delay()
        await self._wait_for_widget(readonly_label, text="Door")
        await self._wait_for_widget(editable_label, text="Door")
        await self._wait_for_widget(neighbor_label, text="Side Window")
        row = await self._wait_for_widget(row_selector)
        self.assertEqual(row.find(dot_selector).widget.name, "PrimNicknameIndicatorInactive")

    async def test_click_ancestor_indicators_refreshes_child_prefixes(self):
        """Update the parent and grandparent in the prefix without changing the child name."""
        # Show a door with two prefix depths. Each prefix shows the nicknames of the ancestors in its range.
        room = self._define_prim("/World/Room", "Living Room")
        shelf = self._define_prim("/World/Room/Shelf", "Top Shelf")
        door = self._define_prim("/World/Room/Shelf/Door", "Cabinet Door")
        with self._window.frame, ui.VStack():
            self._create_field(room.GetPath(), "room")
            self._create_field(shelf.GetPath(), "shelf")
            short_door = self._create_field(door.GetPath(), "short_door", prefix_depth=1)
            full_door = self._create_field(door.GetPath(), "full_door", prefix_depth=2)
        nickname_prefix = "Label[*].name=='PrimNamePrefixWithNickname'"
        prim_name_prefix = "Label[*].name=='PrimNamePrefix'"
        await self._wait_for_widget(nickname_prefix, field="short_door", text="Top Shelf")
        await self._wait_for_widget(nickname_prefix, field="full_door", text="Living Room/Top Shelf")
        await self._wait_for_label("short_door", "Cabinet Door")
        await self._wait_for_label("full_door", "Cabinet Door")

        # Click the grandparent dot. Only the two-level prefix changes. Both views still show the door nickname.
        # The room is outside the one-level prefix, so that field does not rebuild.
        room_dot = await self._wait_for_widget(_INDICATOR_SELECTOR, field="room")
        with (
            patch.object(short_door, "rebuild", wraps=short_door.rebuild) as short_rebuild,
            patch.object(full_door, "rebuild", wraps=full_door.rebuild) as full_rebuild,
        ):
            await room_dot.click()
            await ui_test.human_delay()
            await self._wait_for_widget(nickname_prefix, field="full_door", text="Room/Top Shelf")
        self.assertEqual(short_rebuild.call_count, 0)
        self.assertEqual(full_rebuild.call_count, 1)
        await self._wait_for_widget(nickname_prefix, field="short_door", text="Top Shelf")
        await self._wait_for_label("short_door", "Cabinet Door")
        await self._wait_for_label("full_door", "Cabinet Door")

        # Click the parent dot. Both prefixes now show prim names, but the door nickname stays visible.
        shelf_dot = await self._wait_for_widget(_INDICATOR_SELECTOR, field="shelf")
        await shelf_dot.click()
        await ui_test.human_delay()
        await self._wait_for_widget(prim_name_prefix, field="short_door", text="Shelf")
        await self._wait_for_widget(prim_name_prefix, field="full_door", text="Room/Shelf")
        await self._wait_for_label("short_door", "Cabinet Door")
        await self._wait_for_label("full_door", "Cabinet Door")

    async def test_indicator_tooltip_reports_local_and_global_display_states(self):
        """Describe each display state and ignore clicks while all nicknames are hidden."""
        # Show two nicknames. The door tooltip offers the prim name.
        neighbor = self._define_prim("/World/Window", "Side Window")
        with self._window.frame, ui.VStack():
            self._create_field(self._prim_path, "door")
            self._create_field(neighbor.GetPath(), "window")
        shown_tooltip = 'Nickname shown: "Front Door". Click the dot to show the prim name "Door".'
        indicator = await self._wait_for_widget(_INDICATOR_SELECTOR, field="door", tooltip=shown_tooltip)

        # Click the indicator. The tooltip now offers the nickname.
        await indicator.click()
        await ui_test.human_delay()
        await self._wait_for_label("door", "Door")
        indicator = await self._wait_for_widget(
            _INDICATOR_SELECTOR,
            field="door",
            tooltip='Prim name shown: "Door". Click the dot to show the nickname "Front Door".',
        )

        # Show the door nickname again. Both fields show nicknames before the global toggle.
        await indicator.click()
        await ui_test.human_delay()
        await self._wait_for_label("door", "Front Door")
        await self._wait_for_label("window", "Side Window")

        # Hide all nicknames. Both fields show prim names, and both tooltips report the global setting.
        self._core.toggle_global()
        hidden_tooltip = "Nicknames are hidden for all prims."
        await self._wait_for_label("door", "Door")
        await self._wait_for_label("window", "Window")
        indicator = await self._wait_for_widget(_INDICATOR_SELECTOR, field="door", tooltip=hidden_tooltip)
        await self._wait_for_widget(_INDICATOR_SELECTOR, field="window", tooltip=hidden_tooltip)

        # Click the indicator. The label, the global preference, and the stored nickname do not change.
        await indicator.click()
        await ui_test.human_delay()
        await self._wait_for_label("door", "Door")
        await self._wait_for_widget(_INDICATOR_SELECTOR, field="door", tooltip=hidden_tooltip)
        self.assertFalse(self._core.is_global_display_on())
        self.assertEqual(self._core.get_nickname(self._prim_path), "Front Door")

    async def test_long_name_elides_and_keeps_indicator_in_field(self):
        """Elide a name that is wider than the field, and show the full name again when it fits."""
        # Show the field in a column that is narrower than the nickname.
        long_nickname = "A very long front door nickname that does not fit in the field"
        self._core.set_nickname(self._prim_path, long_nickname)
        with self._window.frame, ui.HStack():
            with ui.Frame(width=ui.Pixel(120), identifier="narrow_column"):
                self._create_field(self._prim_path, "door")
            ui.Spacer()
        label = await self._wait_for_widget("Label[*].identifier=='door'", text=long_nickname)
        column = await self._wait_for_widget("Frame[*].identifier=='narrow_column'")
        indicator = await self._wait_for_widget(_INDICATOR_SELECTOR)
        await ui_test.human_delay()

        # The label elides and the dot is at the right edge of the column.
        column_right = column.widget.screen_position_x + column.widget.computed_width
        indicator_right = indicator.widget.screen_position_x + indicator.widget.computed_width
        self.assertTrue(label.widget.elided_text)
        self.assertAlmostEqual(indicator_right, column_right, delta=1)

        # Set a short nickname. The label shows the full text and the dot follows the text.
        self._core.set_nickname(self._prim_path, "Door A")
        label = await self._wait_for_widget("Label[*].identifier=='door'", text="Door A")
        await ui_test.human_delay()
        indicator = await self._wait_for_widget(_INDICATOR_SELECTOR)
        self.assertFalse(label.widget.elided_text)
        self.assertLess(indicator.widget.screen_position_x, column_right - 40)

    async def test_long_prefix_elides_and_keeps_child_indicator_clickable(self):
        """Elide a long ancestor nickname before the child name, so that the child dot stays in the field."""
        child = self._define_prim(self._prim_path.AppendChild("Handle"), "Knob")
        self._core.set_nickname(self._prim_path, "A very long front door nickname that does not fit in the field")
        with self._window.frame, ui.HStack():
            with ui.Frame(width=ui.Pixel(120), identifier="narrow_column"):
                self._create_field(child.GetPath(), "handle", prefix_depth=1)
            ui.Spacer()
        await self._wait_for_widget("Label[*].identifier=='handle'", text="Knob")
        column = await self._wait_for_widget("Frame[*].identifier=='narrow_column'")
        indicator = await self._wait_for_widget(_INDICATOR_SELECTOR)
        await ui_test.human_delay()

        # The prefix elides, and the child name and its dot stay in the column.
        column_right = column.widget.screen_position_x + column.widget.computed_width
        indicator_right = indicator.widget.screen_position_x + indicator.widget.computed_width
        self.assertLessEqual(indicator_right, column_right + 1)
        prefix = await self._wait_for_widget("Label[*].name=='PrimNamePrefixWithNickname'")
        self.assertTrue(prefix.widget.elided_text)

        # A click on the dot shows the prim name of the child.
        await indicator.click()
        await ui_test.human_delay()
        await self._wait_for_widget("Label[*].identifier=='handle'", text="Handle")

    async def test_external_nickname_change_refreshes_fallback_tooltip(self):
        """Refresh both the edited nickname and the tooltip of an unchanged nickname."""
        # Show the door nickname with a file name as its alternative. The window shows its own nickname.
        fallback = "door.usda"
        neighbor = self._define_prim("/World/Window", "Side Window")
        with self._window.frame, ui.VStack():
            self._create_field(self._prim_path, "door", display_text_fn=lambda _path: fallback)
            self._create_field(neighbor.GetPath(), "window")
        await self._wait_for_label("door", "Front Door")
        await self._wait_for_label("window", "Side Window")
        await self._wait_for_widget(
            _INDICATOR_SELECTOR,
            field="door",
            tooltip='Nickname shown: "Front Door". Click the dot to show the prim name "door.usda".',
        )

        # Change the file name, then edit the window nickname in USD. The door label stays the same.
        # The USD edit updates the window label and makes the door tooltip offer the new file name.
        fallback = "door_v2.usda"
        self.assertTrue(neighbor.GetAttribute("nickname").Set("New Window"))
        await self._wait_for_label("window", "New Window")
        await self._wait_for_label("door", "Front Door")
        await self._wait_for_widget(
            _INDICATOR_SELECTOR,
            field="door",
            tooltip='Nickname shown: "Front Door". Click the dot to show the prim name "door_v2.usda".',
        )

    async def test_save_instance_nickname_after_other_prim_changes(self):
        """Keep the instance editor open through a separate nickname edit and save its draft."""
        # Reference the source door from an instance. The instance label includes its index.
        source = self._define_prim(self._prim_path, "My Door")
        instance = self._define_prim("/World/inst_Door_0")
        self.assertTrue(instance.GetReferences().AddInternalReference(self._prim_path))
        instance.SetInstanceable(True)
        self.assertTrue(instance.IsInstance())
        neighbor = self._define_prim("/World/Window", "Side Window")
        with self._window.frame, ui.VStack():
            self._create_field(instance.GetPath(), "instance")
            self._create_field(neighbor.GetPath(), "window")
        label = await self._wait_for_label("instance", "My Door_0")
        await self._wait_for_label("window", "Side Window")

        # Double-click the instance label. The editor contains the stored nickname without the index.
        await label.double_click()
        await ui_test.human_delay()
        await self._wait_for_editor("instance", "My Door")

        # Type a draft, but do not save it. Then change the window nickname in USD.
        # The window label changes. The instance editor keeps its draft and the source nickname stays the same.
        await self._type_draft("Draft Door")
        await self._wait_for_editor("instance", "Draft Door")
        self.assertTrue(neighbor.GetAttribute("nickname").Set("New Window"))
        await self._wait_for_label("window", "New Window")
        await self._wait_for_editor("instance", "Draft Door")
        self.assertEqual(source.GetAttribute("nickname").Get(), "My Door")

        # Press Enter. USD stores the draft on the source, and the instance label adds the index again.
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        await self._wait_for_label("instance", "Draft Door_0")
        self.assertEqual(source.GetAttribute("nickname").Get(), "Draft Door")

    async def test_request_edit_with_shared_views_saves_one_nickname(self):
        """Keep the disabled view read-only and cancel the other editor when one view saves."""
        # Show the same door in two editable views and one read-only view.
        with self._window.frame, ui.VStack():
            self._create_field(self._prim_path, "readonly_door", enabled=False)
            self._create_field(self._prim_path, "other_door")
            self._create_field(self._prim_path, "saving_door")
        readonly_label = await self._wait_for_label("readonly_door", "Front Door")
        await self._wait_for_label("other_door", "Front Door")
        await self._wait_for_label("saving_door", "Front Door")

        # Double-click the read-only label. It does not open an editor.
        await readonly_label.double_click()
        await ui_test.human_delay()
        self._assert_editor_closed("readonly_door")

        # Request an edit as the rename action does. Only the editable views open with the current nickname.
        self._core.request_edit(self._prim_path)
        await self._wait_for_editor("other_door", "Front Door")
        editor = await self._wait_for_editor("saving_door", "Front Door")
        self._assert_editor_closed("readonly_door")

        # Type a new nickname in one view. The other editor still contains the old value.
        await editor.click()
        await ui_test.human_delay()
        await self._type_draft("Saved Door")
        await self._wait_for_editor("saving_door", "Saved Door")
        await self._wait_for_editor("other_door", "Front Door")
        self.assertEqual(self._core.get_nickname(self._prim_path), "Front Door")

        # Press Enter. The save cancels the other edit, and all three views show the saved nickname.
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        await self._wait_for_label("saving_door", "Saved Door")
        await self._wait_for_label("other_door", "Saved Door")
        await self._wait_for_label("readonly_door", "Saved Door")
        self._assert_editor_closed("other_door")
        self.assertEqual(self._core.get_nickname(self._prim_path), "Saved Door")

    async def test_end_edit_after_stage_change_or_prim_removal_discards_draft(self):
        """Do not save a draft after a stage change or the removal of its prim."""
        # Show a door with a nickname and a handle with only its USD name.
        handle_path = self._define_prim("/World/Handle").GetPath()
        # Keep the old stage alive in a local USD cache so the test can check its data after it closes.
        old_stage = self._context.get_stage()
        stage_cache = Usd.StageCache()
        stage_cache.Insert(old_stage)
        with self._window.frame, ui.VStack():
            self._create_field(self._prim_path, "door")
            self._create_field(
                handle_path,
                "handle",
                display_text_fn=lambda path: self._context.get_stage().GetPrimAtPath(path).GetName(),
            )
        await self._wait_for_label("door", "Front Door")

        # Request an edit as the rename action does. Type a draft and keep the editor active.
        self._core.request_edit(self._prim_path)
        editor = await self._wait_for_editor("door", "Front Door")
        await editor.click()
        await ui_test.human_delay()
        await self._type_draft("Stale Door")
        await self._wait_for_editor("door", "Stale Door")

        # Open a new stage with the same door path and nickname. The old editor closes without a save.
        opened, error = await self._context.new_stage_async()
        self.assertTrue(opened, error)
        self._define_prim(handle_path)
        replacement_door = self._define_prim(self._prim_path, "Front Door")
        await self._wait_for_label("door", "Front Door")
        self._assert_editor_closed("door")

        # Press Enter. Neither stage stores the draft.
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        self.assertEqual(replacement_door.GetAttribute("nickname").Get(), "Front Door")
        self.assertEqual(old_stage.GetPrimAtPath(self._prim_path).GetAttribute("nickname").Get(), "Front Door")

        # Start a nickname for the handle on the new stage. The editor starts with the prim name.
        await self._wait_for_label("handle", "Handle")
        self._core.request_edit(handle_path)
        editor = await self._wait_for_editor("handle", "Handle")
        await editor.click()
        await ui_test.human_delay()
        await self._type_draft("Stale Handle")
        await self._wait_for_editor("handle", "Stale Handle")

        # Remove the handle before Enter. The editor closes without creating a new prim spec in the root layer.
        stage = self._context.get_stage()
        self.assertTrue(stage.RemovePrim(handle_path))
        await ui_test.emulate_keyboard_press(KeyboardInput.ENTER)
        await ui_test.human_delay()
        self._assert_editor_closed("handle")
        self.assertIsNone(stage.GetRootLayer().GetPrimAtPath(handle_path))

    async def test_fields_for_two_contexts_show_the_nickname_of_their_own_stage(self):
        """Resolve the same prim path on the stage of the USD context that each field names."""
        # A second context has the same door path with a different nickname.
        other_name = f"{_CONTEXT_NAME}_other"
        other_context = _create_context(other_name)
        self.addCleanup(_destroy_context, other_name)
        opened, error = await other_context.new_stage_async()
        self.assertTrue(opened, error)
        try:
            other_door = other_context.get_stage().DefinePrim(self._prim_path, "Xform")
            other_door.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True).Set("Back Door")
            other_core = PrimNameCore(context_name=other_name)
            self.addCleanup(other_core.destroy)
            cores = {_CONTEXT_NAME: self._core, other_name: other_core}

            # Create one field for each context. Each field asks the getter for the core of its context.
            with (
                patch(
                    "omni.flux.prim_name.widget.prim_name_field._get_prim_name_core_instance",
                    side_effect=lambda context_name="": cores[context_name],
                ),
                self._window.frame,
                ui.VStack(),
            ):
                for identifier, context_name in (("door", _CONTEXT_NAME), ("other_door", other_name)):
                    field = UsdPrimNameField(self._prim_path, identifier=identifier, context_name=context_name)
                    self.addCleanup(field.destroy)

            await self._wait_for_label("door", "Front Door")
            await self._wait_for_label("other_door", "Back Door")
        finally:
            await other_context.close_stage_async()

    def _define_prim(self, path: Sdf.Path | str, nickname: str | None = None) -> Usd.Prim:
        """Define a prim with an optional nickname on the current stage."""
        prim = self._context.get_stage().DefinePrim(path, "Xform")
        if nickname is not None:
            prim.CreateAttribute("nickname", Sdf.ValueTypeNames.String, custom=True).Set(nickname)
        return prim

    def _create_field(self, prim_path: Sdf.Path, identifier: str, **kwargs) -> UsdPrimNameField:
        """Create a field for the given prim. Only this field receives the test core."""
        with patch("omni.flux.prim_name.widget.prim_name_field._get_prim_name_core_instance", return_value=self._core):
            field = UsdPrimNameField(prim_path, identifier=identifier, **kwargs)
        self.addCleanup(field.destroy)
        return field

    async def _wait_for_label(self, identifier: str, text: str) -> ui_test.WidgetRef:
        return await self._wait_for_widget(f"Label[*].identifier=='{identifier}'", text=text)

    async def _wait_for_editor(self, identifier: str, value: str) -> ui_test.WidgetRef:
        editor = await self._wait_for_widget(f"StringField[*].identifier=='{identifier}'")
        self.assertEqual(editor.widget.name, "PrimNameEditor")
        self.assertEqual(editor.model.get_value_as_string(), value)
        return editor

    def _assert_editor_closed(self, identifier: str) -> None:
        query = f"{self._window.title}//Frame/**/StringField[*].identifier=='{identifier}'"
        self.assertFalse(ui_test.find_all(query), f"The editor for {identifier} is still open.")

    @staticmethod
    async def _type_draft(text: str) -> None:
        """Replace the text in the active editor without pressing Enter."""
        await ui_test.emulate_keyboard_press(KeyboardInput.A, KEYBOARD_MODIFIER_FLAG_CONTROL)
        await ui_test.human_delay()
        await ui_test.emulate_char_press(text)
        await ui_test.human_delay()

    async def _wait_for_widget(
        self,
        selector: str,
        *,
        field: str | None = None,
        text: str | None = None,
        tooltip: str | None = None,
    ) -> ui_test.WidgetRef:
        """Wait for the widget and its expected label or tooltip after Kit draws the window."""
        root = f"{self._window.title}//Frame/**/"
        expected_value = text if text is not None else tooltip
        last_value = None
        for _ in range(20):
            if field is None:
                matches = ui_test.find_all(root + selector)
            else:
                # Kit supports a predicate only at the end of a path. Find the field before its children.
                row = ui_test.find(f"{root}UsdPrimNameField[*].identifier=='{field}'")
                matches = row.find_all(f"**/{selector}") if row is not None else ()
            for match in matches:
                widget = match.widget
                last_value = widget.text if text is not None else widget.tooltip
                if widget.computed_height > 0 and (expected_value is None or last_value == expected_value):
                    return match
            await ui_test.human_delay()
        raise AssertionError(f"{selector} in {self._window.title} ({field=}): {expected_value=!r}, {last_value=!r}")
