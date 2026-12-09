# Flux Layer Tree Widget

This widget allows users to visualize and edit the different layers in the USD context.

![alt text](../data/images/preview.png)

## Responsibilities

- Display and edit layer hierarchies in the supplied USD context.
- Provide layer actions, including saving, locking, muting, and setting the edit target.
- Keep action icons within the visible panel while layer names scroll independently.
- Provide asynchronous framing of the current USD edit target on request.

## Non-Responsibilities

- Project-specific layer restrictions are supplied by callers through the model's callbacks.
- The containing window and panel layout are owned by the embedding application.
- The containing pane decides when to request edit-target framing and manages the request's lifetime.

## Architecture

`LayerTreeWidget` assembles the model and delegate inside a `ScrollingTreeWidget` with outer horizontal scrolling
disabled. The delegate provides separate scrolling frames for layer names and places action icons beside them.

`show()` manages model listeners and preserves row selection when redisplaying a populated tree. Callers await
`frame_edit_target()` to wait for the updated model and view, expand the target's ancestors, and scroll the
target into view while preserving row selection. Framing records the expanded ancestors for later refreshes,
retries if a refresh replaces the target row, and completes if there is no open stage.

The widget uses multiple components:
- an item class
- a model class
- a delegate class

### Item class

the `ItemBase` class inherits directly from `ui.AbstractItem` but should not be used directly. Instead, the children
classes should be used to display items in the tree:
- `LayerItem`

These items are the structures that will be used in the delegate to display UI items on screen.

### Model class

This class inherits from `ui.AbstractItemModel` and can be used directly as it implements all the important methods required to display the information.

The `ui.TreeView` uses the model class to populate the tree. The class holds all the items of type `ItemBase` mentioned
in the "Item class" section.

The model class listens to Layer events and will refresh the widget whenever a change occurs.

### Delegate class

This class inherits from `ui.AbstractItemDelegate`. The delegate will define how the `ItemBase` items should be displayed in
terms of UI. The existing delegate can be overridden or replaced completely depending on your needs.
