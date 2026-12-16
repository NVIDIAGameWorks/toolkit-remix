# omni.flux.prim_name.widget

`UsdPrimNameField` shows a USD prim name and provides an inline nickname editor.

## Responsibilities

- Show the prim name or nickname, with an optional ancestor name or nickname before it.
- Use italic text only for the parts that show nicknames. The slash and editor use regular text.
- Show a nickname indicator for each prim with a nickname, even if the field does not permit edits.
- Open the editor on a left double-click or an edit request when editing is enabled.

## Non-Responsibilities

- `omni.flux.prim_name.core` resolves the label, controls nickname visibility, and saves nicknames to USD.
- The core of the USD context holds the nickname state. The field sends local toggle requests to that core.

## Architecture

`UsdPrimNameField` is a `ui.Frame` that uses the `omni.flux.prim_name.core` core of its USD context. The field uses
the core to resolve the label, to save edits, and to subscribe to prim and parent name changes and edit requests. An
update for all paths redraws the label only if no edit is active
and the label or the global preference changed. Fields that show the same name do not redraw.
It cancels an unsaved edit only if the stage or the stored nickname of the prim changed after the edit started. The
field does not save an edit after such a change. An update for specific paths does not interrupt an edit. The field
releases the subscription when the caller destroys it.

## Usage

```python
from omni.flux.prim_name.widget import UsdPrimNameField

field = UsdPrimNameField(prim_path, context_name=context_name, prefix_depth=1, enabled=True)
```

- Pass the prim path as `prim_path`, and the name of its USD context as `context_name`. The field uses the core of
  that context, and the core resolves the path on the stage of the context. Always pass `context_name`. Its default
  is the default context `""`.
- Use `display_text_fn` to supply the fallback name from the prim path. The default is the USD prim name.
- Use `prefix_depth` to show ancestor names before the name, such as `mesh_AAA/mesh` with `prefix_depth=1` or
  `A/Props/Cube` with `prefix_depth=2`. The default `0` shows only the name, such as `mesh`. The field redraws when
  the nickname of one of these ancestors changes.
- Pass frame arguments such as `identifier` and `enabled` to the constructor. The name label and the editor use the
  identifier of the field.
- Set `enabled=False` to prevent editing.

The nickname indicator is yellow when the field shows the nickname and gray when it shows the prim name. Left-click
the indicator to switch the name in all fields for that prim path. The tooltip identifies the visible and alternate
names. When global nickname display is off, the tooltip says "Nicknames are hidden for all prims." A click has no
effect.

The field has the width of its parent and clips its content. The indicator follows the name. If the name is wider
than the field, the ancestor prefix elides first, then the name. The indicator moves to the right edge of the field.

To control a field from other code, call `toggle_local` or `request_edit` on the core of the same context:
`get_prim_name_core_instance(context_name)`. A call on the core of a different context does not reach the field.
`toggle_global` changes the display in all contexts.
Do not store a field in the tree to control nickname visibility or request edits.

## Migration

Import `UsdPrimNameField` from `omni.flux.prim_name.widget` instead of `omni.flux.utils.widget.usd.prims`.
The field uses the core of its `context_name`. To use a different core in a test, patch `get_prim_name_core_instance`.
Use the field directly instead of its former `.container` property.
The core functions moved to `omni.flux.prim_name.core`. Call them on the core instance.
