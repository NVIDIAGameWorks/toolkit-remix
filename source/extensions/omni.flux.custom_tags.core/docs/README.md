# omni.flux.custom_tags.core

Core API for querying and editing USD collection tags in a named USD context.

## Responsibilities

- Find tags by name or path and report which prims they hold.
- Create, rename and delete tags, and add or remove prims one at a time or in batches. Empty names, names that are
  not USD identifiers and names USD collections reserve are refused.
- Write every tag edit to the stage's root layer as one undo step.

## Non-Responsibilities

- Does not build tag-editing UI; `omni.flux.custom_tags.window` owns the tag window.
- Does not render, filter, or group Stage Manager rows; the USD widget, filter, and tree plugin extensions own
  those behaviors.
- Does not expose REST endpoints or save projects; `lightspeed.trex.service.core` owns the StageCraft tag routes
  and project persistence.

## Architecture

- `CustomTagsCore` is the API for one USD context. Tags are USD collections on the `CustomTags` scope in the root
  layer; new tags use `explicitOnly`, so tagging a prim does not tag its descendants.
- `EditCustomTagsCommand` runs an edit's Kit commands as one undo step, keeping do, undo and redo in the root layer.
- `EditCustomTagMembersCommand` adds or removes prims on an `explicitOnly` tag of prims with one write per
  collection relationship, authoring what USD's per-prim `IncludePath` and `RemoveTarget` would. Tags that expand to
  descendants or include other collections keep Kit's per-prim collection commands.
- Stage Manager's USD plugins, the tag window and the StageCraft tag routes call this core rather than authoring
  tag collections themselves.

## Known limitations

- Edits change only root-layer opinions, except that undoing the edit that created the tags prim deletes that prim
  from every layer of the stage's layer stack. Other layers retain their collection properties: a stronger layer
  can keep a deleted tag listed; weaker properties can remain after the tag is hidden. Kit's undo can drop a
  renamed tag without restoring its original name when that name's properties remain, or restore a deleted tag
  under a numbered name.
- Tags without an authored expansion rule use USD's `expandPrims` fallback and include descendants. Adding an
  already included descendant is a no-op. `get_tag_prims` and the routes' `prim_paths` list only direct includes
  targets; `get_prim_tags` and `list_tags_for_prim` still report the descendant's expanded membership.
