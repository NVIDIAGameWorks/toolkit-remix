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

import sys
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import omni.kit.commands
from omni.flux.prim_name.core import core as core_module
from omni.flux.prim_name.core.core import PrimNameCore
from omni.flux.utils.common import Event, weak_callback
from omni.kit.test import AsyncTestCase
from pxr import Sdf, Usd

__all__ = ["TestPrimNameCore"]


_CONTEXT_NAME = "TestContext"
_DEFAULT_PRIM_PATH = "/World/Door"
_DEFAULT_NICKNAME = "Front Door"
_DISPLAY_NICKNAMES_SETTING = "/exts/omni.flux.prim_name.core/display_nicknames"


def _make_stage():
    """Create a stage double that returns the prims created on it."""
    prims = {}
    stage = Mock(prims=prims)
    stage.GetPrimAtPath.side_effect = lambda path: prims.get(Sdf.Path(str(path)), Usd.Prim())
    return stage


def _make_prim(stage, path: str = _DEFAULT_PRIM_PATH, nickname: str | None = _DEFAULT_NICKNAME):
    """Create a prim double with a nickname attribute on the stage double."""
    prim = Mock(spec=Usd.Prim)
    prim.GetPath.return_value = Sdf.Path(path)
    prim.GetName.return_value = prim.GetPath.return_value.name
    prim.GetStage.return_value = stage
    prim.GetAttribute.return_value = Mock(
        IsValid=Mock(return_value=nickname is not None),
        HasValue=Mock(return_value=nickname is not None),
        Get=Mock(return_value=nickname),
    )
    stage.prims[prim.GetPath.return_value] = prim
    return prim


def _make_notice(changed=(), resynced=()):
    """Create a notice with the specified value and structure changes."""
    return Mock(GetChangedInfoOnlyPaths=Mock(return_value=changed), GetResyncedPaths=Mock(return_value=resynced))


class _Subscriber:
    """Own a subscription like a field does and forward its events to a test callback."""

    def __init__(self, core: PrimNameCore, callback):
        """Subscribe without letting the event own the receiver."""
        self._callback = callback
        self.subscription = core.subscribe_prim_name_changed(weak_callback(self._notify))

    def _notify(self, prim_paths: frozenset[str] | None, edit: bool) -> None:
        """Forward the notification to the test callback."""
        self._callback(prim_paths, edit)


class TestPrimNameCore(AsyncTestCase):
    """Test display preferences, USD edits, and nickname notifications."""

    async def setUp(self):
        """Create a core on a mock USD context and mock Carbonite settings and USD subscriptions for each test."""
        stack = ExitStack()
        self.addCleanup(stack.close)
        self._settings_values = {_DISPLAY_NICKNAMES_SETTING: False}
        self._settings = Mock(get=Mock(side_effect=self._settings_values.get))
        self._settings.set_bool.side_effect = self._settings_values.__setitem__
        self._register = Mock()
        self._stage = _make_stage()
        self._context_exists = True
        self._context = Mock(get_stage=Mock(side_effect=lambda: self._stage))
        self._get_context = stack.enter_context(
            patch.object(
                core_module,
                "get_context",
                side_effect=lambda _name: self._context if self._context_exists else None,
            )
        )
        self._observe_event = Mock()
        carb = SimpleNamespace(
            settings=SimpleNamespace(get_settings=Mock(return_value=self._settings)),
            eventdispatcher=SimpleNamespace(
                get_eventdispatcher=Mock(return_value=Mock(observe_event=self._observe_event))
            ),
        )
        stack.enter_context(patch.object(core_module, "carb", carb))
        stack.enter_context(patch.object(core_module, "_register_objects_changed_listener", self._register))
        # Keep the global toggles of the tests away from the cores of the Kit process.
        stack.enter_context(patch.object(PrimNameCore, "_GLOBAL_DISPLAY_CHANGED", Event(copy=True)))
        self._resolve_source = stack.enter_context(
            patch.object(core_module, "get_proto_from_prim", side_effect=lambda prim: prim)
        )
        self._core = PrimNameCore(context_name=_CONTEXT_NAME)

    async def tearDown(self):
        """Release observers and listeners before restoring the SDK functions."""
        self._core.destroy()

    async def test_get_display_name_and_prefix_resolve_source_nickname(self):
        """Use the source nickname but keep the ancestor of the represented prim."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        source = _make_prim(self._stage, path="/Prototypes/Door")
        prim = _make_prim(self._stage, path="/World/Room/Door", nickname=None)
        self._resolve_source.side_effect = lambda candidate: source if candidate is prim else candidate

        # Act
        prefix = self._core.get_prefix(prim.GetPath())
        name = self._core.get_display_name(prim.GetPath())

        # Assert
        self.assertEqual((prefix, name), ("Room", _DEFAULT_NICKNAME))
        self.assertTrue(self._core.has_nickname(prim.GetPath()))

    async def test_get_prefix_uses_source_nickname_only_when_ancestor_shows_it(self):
        """Use the ancestor's source nickname only when that path shows nicknames."""
        for visible, expected in ((True, "Front Room"), (False, "Room")):
            with self.subTest(title=f"ancestor visible={visible}"):
                # Arrange
                self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
                source = _make_prim(self._stage, path="/Prototypes/Room", nickname="Front Room")
                ancestor = _make_prim(self._stage, path="/World/Room", nickname=None)
                child = _make_prim(self._stage, path="/World/Room/Door")
                self._resolve_source.side_effect = lambda prim, ancestor=ancestor, source=source: (
                    source if prim is ancestor else prim
                )
                core = PrimNameCore(context_name=_CONTEXT_NAME)
                self.addCleanup(core.destroy)
                if not visible:
                    core.toggle_local(ancestor.GetPath())

                # Act
                prefix = core.get_prefix(child.GetPath())
                name = core.get_display_name(child.GetPath())

                # Assert
                self.assertEqual((prefix, name), (expected, _DEFAULT_NICKNAME))

    async def test_get_prefix_depth_joins_ancestor_names_and_stops_at_root(self):
        """Join the names of each ancestor up to the depth or the root, and give no prefix for a depth below 1."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        _make_prim(self._stage, path="/World/A", nickname="Area A")
        _make_prim(self._stage, path="/World/A/Props", nickname=None)
        prim = _make_prim(self._stage, path="/World/A/Props/Cube", nickname=None)

        # Act
        prefixes = [self._core.get_prefix(prim.GetPath(), depth) for depth in (2, 10, sys.maxsize, 0, -2)]

        # Assert
        self.assertEqual(prefixes, ["Area A/Props", "World/Area A/Props", "World/Area A/Props", "", ""])

    async def test_display_nickname_keeps_instance_index_after_shared_nickname(self):
        """Add the index of the instance name to the source nickname, but not to a nickname on the prim itself."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        source = _make_prim(self._stage, path="/Prototypes/mesh_0AB745B8BEE1F16B")
        instance = _make_prim(self._stage, path="/World/inst_0AB745B8BEE1F16B_0", nickname=None)
        child = _make_prim(self._stage, path="/World/inst_0AB745B8BEE1F16B_0/mesh", nickname=None)
        own = _make_prim(self._stage, path="/World/Door_01")
        self._resolve_source.side_effect = lambda prim: source if prim is instance else prim

        # Act
        shown = (
            self._core.get_display_name(instance.GetPath()),
            self._core.get_prefix(child.GetPath()),
            self._core.get_display_name(child.GetPath()),
            self._core.get_display_name(own.GetPath()),
        )
        self._core.toggle_local(instance.GetPath())
        hidden = (self._core.get_display_name(instance.GetPath()), self._core.get_display_nickname(instance.GetPath()))

        # Assert
        indexed = f"{_DEFAULT_NICKNAME}_0"
        self.assertEqual(shown, (indexed, indexed, "mesh", _DEFAULT_NICKNAME))
        self.assertEqual(hidden, ("inst_0AB745B8BEE1F16B_0", indexed))
        self.assertEqual(self._core.get_nickname(instance.GetPath()), _DEFAULT_NICKNAME)

    async def test_get_display_name_without_nickname_uses_supplied_fallback(self):
        """Use the consumer's fallback when the prim has no nickname."""
        # Arrange
        prim = _make_prim(self._stage, nickname=None)

        # Act
        name = self._core.get_display_name(prim.GetPath(), display_text_fn=lambda _path: "door.usda")

        # Assert
        self.assertEqual(name, "door.usda")
        self.assertIsNone(self._core.get_display_nickname(prim.GetPath()))
        self.assertFalse(self._core.has_nickname(prim.GetPath()))

    async def test_has_nickname_treats_empty_override_as_no_nickname(self):
        """Report no nickname for an empty value, as `clear_nickname()` writes."""
        for nickname, expected in ((_DEFAULT_NICKNAME, True), ("", False), (None, False)):
            with self.subTest(nickname=nickname):
                # Arrange
                prim = _make_prim(self._stage, nickname=nickname)

                # Act
                result = self._core.has_nickname(prim.GetPath())

                # Assert
                self.assertIs(result, expected)

    async def test_path_without_prim_returns_empty_names_and_rejects_edits(self):
        """Return empty names and reject edits if no context, stage, or prim exists."""
        operations = (
            ("name", lambda: self._core.get_display_name(_DEFAULT_PRIM_PATH), ""),
            ("display nickname", lambda: self._core.get_display_nickname(_DEFAULT_PRIM_PATH), None),
            ("prefix", lambda: self._core.get_prefix(_DEFAULT_PRIM_PATH), "World"),
            ("read", lambda: self._core.get_nickname(_DEFAULT_PRIM_PATH), None),
            ("has", lambda: self._core.has_nickname(_DEFAULT_PRIM_PATH), False),
            ("set", lambda: self._core.set_nickname(_DEFAULT_PRIM_PATH, _DEFAULT_NICKNAME), False),
            ("clear", lambda: self._core.clear_nickname(_DEFAULT_PRIM_PATH), False),
        )
        for state, context_exists, stage_exists in (
            ("no_context", False, False),
            ("no_stage", True, False),
            ("missing_prim", True, True),
        ):
            for operation_name, operation, expected in operations:
                with self.subTest(title=f"{operation_name}: {state}"):
                    # Arrange
                    self._context_exists = context_exists
                    self._stage = _make_stage() if stage_exists else None

                    with patch.object(omni.kit.commands, "execute") as execute:
                        # Act
                        result = operation()

                    # Assert
                    self.assertEqual(result, expected)
                    execute.assert_not_called()

    async def test_toggle_local_shares_display_state_for_one_path(self):
        """Toggle all rows with the same path, in Sdf.Path or string form."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        prim = _make_prim(self._stage)
        other = _make_prim(self._stage, path="/World/Other")

        # Act
        self._core.toggle_local(prim.GetPath())

        # Assert
        self.assertEqual(self._core.get_display_name(prim.GetPath()), "Door")
        self.assertTrue(self._core.has_nickname(prim.GetPath()))
        self.assertEqual(self._core.get_display_name(str(prim.GetPath())), "Door")
        self.assertEqual(self._core.get_display_name(other.GetPath()), _DEFAULT_NICKNAME)

    async def test_toggle_local_notifies_only_paths_that_change_visibility(self):
        """Show a mixed group or hide a group that is already visible."""
        paths = (Sdf.Path(_DEFAULT_PRIM_PATH), "/World/Window")
        for hidden_paths, expected in (((paths[0],), True), ((), False)):
            with self.subTest(title=f"show group={expected}"):
                # Arrange
                self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
                core = PrimNameCore(context_name=_CONTEXT_NAME)
                self.addCleanup(core.destroy)
                core.toggle_local(*hidden_paths)
                callback = Mock()
                subscribers = [_Subscriber(core, callback)]
                self.addCleanup(subscribers.clear)

                # Act
                core.toggle_local(*paths)

                # Assert
                self.assertEqual([core.is_nickname_shown(path) for path in paths], [expected, expected])
                callback.assert_called_once_with(frozenset(map(str, hidden_paths or paths)), False)

    async def test_toggle_global_resets_local_overrides(self):
        """Clear local overrides when the global preference changes."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        self._core.toggle_local(_DEFAULT_PRIM_PATH)
        # Start with a local override while the global preference is off.
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = False

        # Act
        self._core.toggle_global()

        # Assert
        self.assertTrue(self._core.is_nickname_shown(_DEFAULT_PRIM_PATH))

    async def test_toggle_global_when_off_enables_the_declared_preference(self):
        """Read and update the display preference at the key in the extension configuration."""
        # Arrange
        display_on = self._core.is_global_display_on()
        callback = Mock()
        nickname_callback = Mock()
        subscribers = [_Subscriber(self._core, callback)]
        nickname_subscription = self._core.subscribe_nickname_changed(nickname_callback)
        self.addCleanup(subscribers.clear)

        # Act
        self._core.toggle_global()

        # Assert
        self.assertFalse(display_on)
        self.assertIs(self._settings_values[_DISPLAY_NICKNAMES_SETTING], True)
        callback.assert_called_once_with(None, False)
        nickname_callback.assert_not_called()
        del nickname_subscription

    async def test_toggle_global_updates_the_core_of_every_context(self):
        """Refresh and reset the views of another USD context when one context changes the shared preference."""
        # Arrange
        self._settings_values[_DISPLAY_NICKNAMES_SETTING] = True
        other_core = PrimNameCore(context_name="OtherContext")
        self.addCleanup(other_core.destroy)
        other_core.toggle_local(_DEFAULT_PRIM_PATH)
        other_callback = Mock()
        subscribers = [_Subscriber(other_core, other_callback)]
        self.addCleanup(subscribers.clear)

        # Act
        self._core.toggle_global()
        self._core.toggle_global()

        # Assert
        self.assertEqual(other_callback.call_args_list, [call(None, False), call(None, False)])
        self.assertTrue(other_core.is_nickname_shown(_DEFAULT_PRIM_PATH))

    async def test_toggle_local_does_not_notify_when_global_is_off(self):
        """Do not apply local changes or send updates while the global preference is off."""
        # Arrange
        callback = Mock()
        subscribers = [_Subscriber(self._core, callback)]
        self.addCleanup(subscribers.clear)

        # Act
        self._core.toggle_local(_DEFAULT_PRIM_PATH)

        # Assert
        self.assertFalse(self._core.is_nickname_shown(_DEFAULT_PRIM_PATH))
        callback.assert_not_called()

    async def test_request_edit_after_subscription_release_notifies_only_retained_subscriber(self):
        """Stop delivery when the subscription ends even if the receiver stays alive."""
        # Arrange
        released, retained = Mock(), Mock()
        removed_row = _Subscriber(self._core, released)
        subscribers = [_Subscriber(self._core, retained)]
        self.addCleanup(subscribers.clear)
        del removed_row.subscription

        # Act
        self._core.request_edit(Sdf.Path(_DEFAULT_PRIM_PATH))

        # Assert
        released.assert_not_called()
        retained.assert_called_once_with(frozenset((_DEFAULT_PRIM_PATH,)), True)

    async def test_nickname_notice_matches_only_the_nickname_property(self):
        """Notify every path and the stored nickname subscribers once for a nickname change only."""
        callback = Mock()
        nickname_callback = Mock()
        subscribers = [_Subscriber(self._core, callback)]
        nickname_subscription = self._core.subscribe_nickname_changed(nickname_callback)
        self.addCleanup(subscribers.clear)
        dispatch = self._register.call_args.args[1]

        nickname = Sdf.Path(_DEFAULT_PRIM_PATH).AppendProperty("nickname")
        unrelated = (Sdf.Path(f"{_DEFAULT_PRIM_PATH}.not_nickname"), Sdf.Path("/World/nickname"))
        for title, changed, resynced, expected in (
            ("changed only", (nickname,), (), [call(None, False)]),
            ("resynced only", (), (nickname,), [call(None, False)]),
            ("unrelated", unrelated, unrelated, []),
            ("overlapping", (nickname,), (nickname,), [call(None, False)]),
        ):
            with self.subTest(title=title):
                # Arrange
                callback.reset_mock()
                nickname_callback.reset_mock()
                notice = _make_notice(changed=changed, resynced=resynced)

                # Act
                dispatch(notice, self._stage)

                # Assert
                self.assertEqual(callback.call_args_list, expected)
                self.assertEqual(nickname_callback.call_count, len(expected))
        del nickname_subscription

    async def test_request_edit_without_context_notifies_subscriber_without_listening_to_usd(self):
        """Deliver edit requests even if the USD context does not exist yet."""
        # Arrange
        self._context_exists = False
        callback = Mock()
        subscribers = [_Subscriber(self._core, callback)]
        self.addCleanup(subscribers.clear)

        # Act
        self._core.request_edit(_DEFAULT_PRIM_PATH)

        # Assert
        callback.assert_called_once_with(frozenset((_DEFAULT_PRIM_PATH,)), True)
        self._register.assert_not_called()
        self._observe_event.assert_not_called()

    async def test_subscribe_again_after_context_appears_registers_the_usd_listener(self):
        """Start listening on the next subscription if the context now exists."""
        # Arrange
        self._context_exists = False
        subscribers = [_Subscriber(self._core, Mock())]
        self.addCleanup(subscribers.clear)
        self._context_exists = True

        # Act
        subscribers.append(_Subscriber(self._core, Mock()))

        # Assert
        self._register.assert_called_once()
        self.assertEqual(self._observe_event.call_count, 2)

    async def test_destroy_revokes_listener(self):
        """Revoke the stage listener when the core is destroyed."""
        # Arrange
        subscribers = [_Subscriber(self._core, Mock())]
        self.addCleanup(subscribers.clear)

        # Act
        self._core.destroy()

        # Assert
        self._register.return_value.revoke.assert_called_once_with()

    async def test_request_edit_after_destroy_does_not_notify_old_subscriber(self):
        """Detach the core from subscribers that still hold their handles."""
        # Arrange
        callback = Mock()
        subscribers = [_Subscriber(self._core, callback)]
        self.addCleanup(subscribers.clear)
        self._core.destroy()

        # Act
        self._core.request_edit(_DEFAULT_PRIM_PATH)

        # Assert
        callback.assert_not_called()

    async def test_set_nickname_with_invalid_edit_does_not_author(self):
        """Reject blank edits and edits equal to the original or saved nickname."""
        for value, display_name in (
            ("  ", None),
            ("Door", None),
            (_DEFAULT_NICKNAME, None),
            ("door.usda", "door.usda"),
        ):
            with self.subTest(title=f"{value=!r}, {display_name=!r}"):
                # Arrange
                prim = _make_prim(self._stage)
                with patch.object(omni.kit.commands, "execute") as execute:
                    # Act
                    saved = self._core.set_nickname(prim.GetPath(), value, display_name=display_name)

                # Assert
                self.assertFalse(saved)
                execute.assert_not_called()

    async def test_clear_nickname_on_instance_resolves_the_source_once(self):
        """Read and write the same source when clearing a nickname through an instance path."""
        # Arrange
        source = _make_prim(self._stage, path="/SourceDoor")
        instance = _make_prim(self._stage, nickname=None)
        self._resolve_source.side_effect = lambda _prim: source
        self._stage.GetRootLayer.return_value.GetAttributeAtPath.return_value = SimpleNamespace(default="")
        with patch.object(omni.kit.commands, "execute", return_value=(True, None)) as execute:
            # Act
            cleared = self._core.clear_nickname(instance.GetPath())

        # Assert
        self.assertTrue(cleared)
        self._get_context.assert_called_with(_CONTEXT_NAME)
        self._resolve_source.assert_called_once_with(instance)
        execute.assert_called_once_with(
            "ChangeProperty",
            prop_path="/SourceDoor.nickname",
            value="",
            prev=None,
            target_layer=self._stage.GetRootLayer(),
            usd_context_name=_CONTEXT_NAME,
            type_to_create_if_not_exist=Sdf.ValueTypeNames.String,
            is_custom=True,
        )

    async def test_clear_nickname_when_command_fails_returns_false(self):
        """Report failure even if the root layer already has the requested override."""
        # Arrange
        _make_prim(self._stage)
        # A stronger layer can supply the composed nickname when the root opinion is empty.
        self._stage.GetRootLayer.return_value.GetAttributeAtPath.return_value = SimpleNamespace(default="")
        with patch.object(omni.kit.commands, "execute", return_value=(False, None)) as execute:
            # Act
            cleared = self._core.clear_nickname(_DEFAULT_PRIM_PATH)

        # Assert
        self.assertFalse(cleared)
        execute.assert_called_once()

    async def test_clear_nickname_when_command_leaves_root_opinion_unchanged_returns_false(self):
        """Report failure if the command succeeds but the root opinion does not change."""
        # Arrange
        _make_prim(self._stage)
        self._stage.GetRootLayer.return_value.GetAttributeAtPath.return_value = SimpleNamespace(
            default=_DEFAULT_NICKNAME
        )
        with patch.object(omni.kit.commands, "execute", return_value=(True, None)) as execute:
            # Act
            cleared = self._core.clear_nickname(_DEFAULT_PRIM_PATH)

        # Assert
        self.assertFalse(cleared)
        execute.assert_called_once()
