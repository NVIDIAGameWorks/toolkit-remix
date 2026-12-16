---
name: rtx-remix-modding-runtime
description: Find out what the player is seeing in a running RTX Remix game - find the object under the crosshair or visible in the game window, and use that information to edit or make changes to them with the Remix Toolkit. Use for "what am I looking at", "select the door on the left", "replace this with x". Toolkit edits that do not start from the game view can go directly to use rtx-remix-modding.
metadata:
  author: nkendallbar <nkendallbar@nvidia.com>
  tags: rtx-remix, game-modding, mcp, runtime
---

# RTX Remix Modding Runtime

## When to Use This Skill

Use this when the user points at something in the running game: "what am I looking at", "this",
"under my crosshair", "in front of me", "the door on the left". Those words mean the game camera,
not the Toolkit viewport selection. This skill finds that object as prims of the open project.
Every change to it follows `rtx-remix-modding`, from those prims or from the selection.

It needs:

- the Remix Toolkit with its `remix` MCP server and a project open whose capture covers the area
  the player is in;
- the game running with `rtx.visibleSetDump.enable = True` in its `rtx.conf`.

## 1. From the Request to a Call

`remix_get_meshes_in_view` reads one frame of the game. Choose its arguments from the request:

| The user says | Arguments | Read |
| --- | --- | --- |
| "this", "what am I looking at", "under my crosshair" | `{}` | `center_hit` |
| "this door", "the sign I'm aiming at": a named object under the crosshair | `{"region": "center"}` | `center_hit`, and the `meshes` that are its other parts |
| "the door on the left", "the sign at the top" | `{"region": "left"}`, `{"region": "top"}` | `meshes` |
| "everything on screen" | `{"limit": 100}` | `meshes`, returning only the fields the request needs |

`region` is `left`, `right`, `top` or `bottom`, each a third of the screen, or one of the nine
names `where` uses, each a ninth. `limit` is 25 unless given. Every call returns both `center_hit`
and `meshes`.

## 2. From the Answer to Prims

`center_hit` is the mesh under the crosshair: the first surface the camera sees, so through glass
it is the glass. `meshes` lists the meshes the frame shows, the one that fills most of the screen,
or of the `region`, first. An object the frame shows nothing of, behind a wall or seen only
through glass, is in neither: say it cannot be found from the game's frame, and that the user can
select it in the Toolkit's viewport instead. Each mesh says where it is and gives the prims the
Toolkit's tools take:

| Field | What it is |
| --- | --- |
| `instance_id`, `mesh_hash`, `material_hash` | The renderer's id for the mesh, and the hashes its capture prims are named by. |
| `where` | The ninths of the screen that show it: the one holding most of it, then each one holding more than half as much. The ninths are `top left`, `top middle`, `top right`, `middle left`, `center`, `middle right`, `bottom left`, `bottom middle`, `bottom right`. |
| `at` | The middle of the box around what is drawn of it, as `[x, y]`: `[0, 0]` is the crosshair, x grows to the right and y upward, and 1 is the edge of the screen. For scattered patches, such as a batch of decals, `where` says more. |
| `coverage` | The fraction of the screen, or of the `region` when one was asked for, that it fills. |
| `distance` | From the camera to the middle of its bounding box, in game units. |
| `instance_prim` | The prim to select or tag: `remix_set_selection` takes it in its `prim_paths` list. Of the instances of the mesh that the capture holds, it is the one nearest where the game draws the mesh now. |
| `mesh_prim` | The prim to replace the model of, or to add a reference or a light to. Every instance of the mesh changes: `remix_get_model_instances` with it as `prim_path` lists the ones the capture holds. |
| `material_prim` | The material it is drawn with. `remix_get_material_textures` with it as `prim_path` returns `textures`, a list of `[shader input path, file]` pairs, and `remix_set_material_inputs` takes such pairs, with new ingested files, as `inputs`. Everything drawn with that material changes. |
| `replacement_prim_path` | The mesh a mod already draws in place of the game's, when one does. The names in its path are the ones the mod's asset gives its prims, and can be as plain as `mesh`. |
| `tags` | The project's tags that hold `instance_prim`, `mesh_prim` or a prim under them, such as the instance's `mesh` prim. |
| `categories` | The Remix categories it is drawn with, such as `decal_Static` or `particle`. A mesh with none has no `categories`. A decal or a particle is a mesh of its own, drawn over the surface behind it. |
| `caveats` | What limits acting on it, as below. |

A capture names meshes by hash, so nothing in it says what an object is. Describe a mesh by where
it is and how much of the screen it fills. Selecting it shows the user which one it is, in the
Toolkit's viewport.

A mesh with a `replacement_prim_path` is one a mod already replaces: the game draws that prim, and
`material_prim` is the material it binds. Say so when the user wants an edit. A replacement with
several materials comes as several meshes with one `replacement_prim_path`, each drawn with its
own: select `instance_prim` and read them all with `remix_get_prim_paths`, given
`{"selection": True, "prim_types": ["materials"]}`.

Relay the caveats that bear on what the user asked: one about editing matters when they want an
edit, not when they asked what something is.

- `not_in_capture`: the capture has no prim for the mesh, so nothing selects or tags it. It can
  still have a `material_prim`, whose textures can be edited. A new capture taken where the player
  stands adds the mesh, unless the game animates it on the CPU: its `mesh_hash` then differs
  between two looks while its `instance_id` holds, and no capture prim stays matched to it.
- `not_in_project`: the project open in the Toolkit does not define `replacement_prim_path`.
  Possible reason: the game's `rtx-remix/mods` folder loaded different mod layers than the open
  project contains — they could be files the project does not include, or different versions of
  those files altogether. A new capture does not add replacement prims, and the open project
  cannot edit a prim it does not define. Name the prim. `material_prim` is then the game's own
  material for the mesh, which the replacement may not use, so an edit to it may not show.
- `unstable_hash`: the renderer made it under 100 frames ago, so it may be gone on the next look,
  as a particle remade every frame is. A mesh the game only just began to draw reads the same,
  until a later look. A mesh without this caveat can still change its `mesh_hash` between two
  looks, as one the game animates on the CPU does.
- `player`: the player's own model, not an object in the world.

How to choose from `meshes`:

- A region lists every mesh that shows in it, so the walls and floors that reach into it come
  first. The object is a mesh whose `where` lies in the region: match the user's word for it
  against the names in `replacement_prim_path`, then compare `at`. When none fits, "on the right"
  may mean right of the crosshair: list the whole screen.
- A mark on a surface, such as a sign, a stripe or a stain, can be a mesh with a decal category:
  check the listed meshes for one before choosing the surface behind it.
- One object is often several meshes: a door is its frame and two halves, a sign its face, frame
  and backing. Parts overlap or sit inside one another: their `at` nearly coincide, at about the
  same `distance`, often with one `material_hash`. Take them all. When it is unclear that a
  neighbor belongs to it, leave it out and say so.
- Two meshes of one size side by side, such as two identical icons on one panel, are two objects,
  not parts of one. When both fit the user's words, ask which one they mean instead of guessing.
- A mod can replace one mesh with several models, such as a table and what stands on it. They come
  as several meshes with one `instance_prim`, so a selection or a tag takes them all: say what
  else it holds.
- Games often batch walls, floors and ceilings by material rather than by wall. A mesh chosen for
  one wall whose `where` reaches well past the place the user named covers more than that wall:
  say so.
- `left_out` counts the meshes the request matches that were not returned. When the object is not
  listed, narrow `region` or raise `limit`, or ask the user to face it or come closer, then look
  again. An `unstable_hash` mesh that fills much of the region is an effect passing in front of
  it: look once more.
- `truncated` counts possibly visible first-hit meshes the game left off its own list, which no
  `limit` returns. When it is not 0 and the object is not listed, the user can raise
  `rtx.visibleSetDump.maxInstances` in the game's `rtx.conf`.
- The frame lists meshes, not lights. `remix_list_lights` with a mesh's `mesh_prim` as `prim_path`
  lists the lights inside its model; nothing matches a light of the game's own to the screen.

The prims describe the frame the user pointed into. A follow-up about the same object, such as
"retexture it", uses the prims already found. A request that points again looks again: the game
moves on its own, so a new look is not the repeated query `rtx-remix-modding` warns against.

## 3. From Prims to the Change

The blocks below are for `execute`, which the `remix` server lists in code mode. When it lists
`remix_get_meshes_in_view` itself, call the same tools directly with the same arguments.

Run the look and the selection as one block. This one finds what the crosshair is on and selects
it:

```python
SELECT = True  # False for a question, which needs no selection
view = await call_tool("remix_get_meshes_in_view", {})
if not view["available"]:
    return {"unavailable": view["reason"]}
found = view["center_hit"]
selected = found["instance_prim"] if SELECT and found else None
if selected:
    await call_tool("remix_set_selection", {"prim_paths": [selected]})
return {"selected": selected, "found": found}
```

- `unavailable`: no answer came. Its text says why and, where there is one, the remedy: relay it
  as written. When it ends with "Ask again", run the block once more first. When it says no
  running game answered and the user never mentioned a game, their "this" is the Toolkit's
  selection: carry on in `rtx-remix-modding` with `selection: True`.
- Nothing `found`: the crosshair is on nothing the game traces, such as sky. Ask the user to aim
  at the object.

A request that names a place, or an object of several meshes, takes two blocks. The first lists
that part of the screen:

```python
view = await call_tool("remix_get_meshes_in_view", {"region": "left"})
if not view["available"]:
    return {"unavailable": view["reason"]}
return {key: view[key] for key in ("center_hit", "meshes", "left_out", "truncated")}
```

Choose the meshes yourself, then act on their prims in a second block, without looking again. A
block returns up to 20,000 characters, about 40 meshes.

- Selecting the meshes you chose needs no confirmation.
- A read, such as a material's textures, can go in the block that looks.
- A write goes in a later block, once you have read the mesh's `caveats`: they say whether the
  edit reaches what the game draws.
- A write to several meshes the user did not name one by one, such as the parts you took for one
  object or everything in view, is to a set the user has not seen. Reply with what would change,
  ask, and end the turn, as `rtx-remix-modding` says for any group. Selecting the set first shows
  it to the user in the Toolkit.

`remix_set_selection` replaces the Toolkit's selection with the prims in its `prim_paths` list. The
Toolkit reads a selected instance back as its mesh and its material, which is what the
`selection: True` recipes of `rtx-remix-modding` act on. For a `not_in_project` mesh those are the
game's own, not the replacement that is drawn.

For anything past selecting and reading, follow `rtx-remix-modding` with these prims. Its tag
recipe takes the `instance_prim`s.

End with a short plain reply, in the user's words rather than field names: the answer, or what
changed, first; then what else the selection or the edit covers, such as other walls, the other
models of a replacement or a part left out; then the caveats that bear on the request. Together
these are the closing sentence `rtx-remix-modding` asks for: none is dropped to keep it short.
