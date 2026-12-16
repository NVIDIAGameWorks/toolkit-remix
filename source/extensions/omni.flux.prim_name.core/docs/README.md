# Flux Prim Name Core

Manage USD prim nicknames and select which name to display.

## Responsibilities

- Read and edit the nickname on a prim's composition source.
- Resolve the visible name and an optional ancestor prefix.
- Manage the global preference and local display overrides.
- Notify subscribers of display updates and edit requests, and separately of stored nickname changes.

## Non-Responsibilities

The core does not create UI or rename USD prims. The prim name widget uses the core to show labels and open the editor.

## Architecture

Call `get_prim_name_core_instance(context_name="")` to get the `PrimNameCore` of a USD context. The first call for a
context creates its core, and later calls return the same core. Each USD context has one core. The getter raises
`RuntimeError` when the extension is not active.
Methods that refer to a prim take its path. The core resolves each path on the current stage of its context, which
`get_stage()` returns. `PrimNameCore` owns two `Event` objects:

- `subscribe_prim_name_changed()` receives display updates and edit requests. It receives `(None, False)` when the
  global preference changes, when a stage opens or closes, and when a USD edit changes a stored nickname.
- `subscribe_nickname_changed()` receives only USD edits to a stored nickname. It does not receive display toggles,
  edit requests, or stage open and close events. A consumer that caches data for a stage must also follow the stage
  events.

When the first subscriber arrives while the context exists, the core observes the `OPENED` and `CLOSING` stage events.
It subscribes to the shared USD `ObjectsChanged` listener and filters notices for the `nickname` property.
On `CLOSING`, the core revokes its listener. On `OPENED`, it subscribes to the new stage.
At shutdown, the extension calls `destroy()` on each core to remove observers, detach both events, and clear local
overrides.

## Prim nicknames

Use `get_nickname(prim_path)` to read the stored value without display preferences. Use `has_nickname(prim_path)` to
check for a nonempty stored value. An empty value from `clear_nickname()` counts as no nickname.
`set_nickname(prim_path, value)` and `clear_nickname(prim_path)` author changes on the composition source in the root
layer and support Undo.
To validate an edit, `set_nickname()` uses `display_name` if supplied. Otherwise, it uses the USD prim name.
It returns `False` if the value is blank or matches the original name or the composed nickname.
`clear_nickname()` writes an empty value to hide a nickname from a weaker layer. It returns `False` if there is no nickname.
Both methods return `False` if the prim does not exist, the command fails, or the root layer lacks the requested value.

`get_label(prim_path, prefix_depth=0)` returns the full visible label, such as `Door_01/mesh` with a depth of 1.

`get_display_name(prim_path, display_text_fn=None)` returns the visible name: the nickname if the display preference
and the path override show it, or the fallback name. The fallback is `display_text_fn(prim_path)` if supplied, or the
USD prim name. The method returns `""` if the prim does not exist.
`get_display_nickname(prim_path)` returns the nickname as a label shows it, or `None`. The display preferences do not
apply, so a consumer can show the hidden nickname in a tooltip or find it in a search.
`get_prefix(prim_path, prefix_depth=1)` returns the visible names of `prefix_depth` ancestors joined with `/`, nearest
last, such as `A/Props` for `/World/A/Props/Cube` with `prefix_depth=2`. The prefix stops at the root. A depth of 0 or
less gives `""`. `PrimNameCore.get_prefix_paths(prim_path, prefix_depth)` returns these ancestor paths.
The package root exports only `PrimNameCoreExtension` and `get_prim_name_core_instance()`.
The core resolves each nickname on the composition source of the prim.
A prim that shows the nickname of a different source, such as an instance, keeps the `_<index>` at the end of its own
name after the nickname. Thus, `inst_<HASH>_0` and `inst_<HASH>_1` show `Nickname_0` and `Nickname_1`. The stored
nickname and the editor value do not include the index.

`toggle_local(*prim_paths)` shows the nicknames for the listed paths if any are hidden. Otherwise, it hides them.
Views share each path override. The global preference takes precedence: when it is off, the core hides
all nicknames and ignores local toggles. `toggle_global()` changes the global preference. All USD contexts share it,
so the call clears the local overrides of every core and updates the subscribers of every core.
`is_nickname_shown(prim_path)` reports whether the preference and override allow a nickname.
The indicator in the prim name field uses `toggle_local()` for its own prim path.

`request_edit(prim_path)` asks the visible fields for that path to open their editor.
`subscribe_prim_name_changed(callback)` returns an `EventSubscription`. The callback receives the affected prim paths
and `True` for an edit request or `False` for an update. The paths are `None` for global updates, stage changes,
and USD nickname changes. Release the subscription to stop notifications. The event holds the callback while the
subscription exists, so wrap a bound method of the subscription owner in `weak_callback()`.
`subscribe_nickname_changed(callback)` calls the callback with no arguments only when a USD edit changes a stored
nickname. Display preference changes and edit requests do not call it. Use it for data that depends on the stored
values, such as search results.

## Settings

- `/exts/omni.flux.prim_name.core/display_nicknames` is the global display preference. It defaults to `true` and is
  not saved across sessions.
