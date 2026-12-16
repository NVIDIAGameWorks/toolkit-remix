# lightspeed.tool.material.core

## Material Overrides

The material panel's Create Material Override creates a material as a child of the prim (`<prim>/Looks`) and binds
the prim to it. `ToolMaterialCore.remove_material_override(context_name, prim)` undoes that:

- It returns `False` and changes nothing when the prim has no `material:binding` target of its own, for example when it
  only inherits an ancestor's material.
- Otherwise it removes the prim's binding from the edit target and returns `True`.
- It also deletes the targets that are child materials of the prim. A target elsewhere, such as an ancestor's override
  or a shared material, and a target that is not a material stay.
- A child material that a relationship of another prim still targets stays too, even when a stronger ancestor binding
  hides that relationship. Relationships on prims the stage does not compose, such as the descendants of an inactive
  prim or the contents of a muted layer, are not seen, and do not keep the material.
