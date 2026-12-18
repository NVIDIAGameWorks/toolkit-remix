# Evaluating `rtx-remix-modding-runtime`

`evals.json` holds 14 cases: 12 that must activate the skill, 1 that must go to `rtx-remix-modding` instead (case 9),
and 1 that must activate neither (case 10). Like the modding skill's set, they test what the agent says and routes to;
none needs a GPU, a game or a running Toolkit. Cases that depend on the block's result state that result in the prompt.

| # | Fact under test | Failure it catches |
| --- | --- | --- |
| 1 | "What am I looking at" means the game camera | Answering from the Toolkit viewport selection |
| 2 | A place on screen becomes a `region`, and the listed prims are acted on without a second look | Guessing a prim by name, or looking again after the player moved |
| 3 | A mesh missing from the capture cannot be selected, and its material can still be edited | Selecting the next mesh behind it, or saying nothing about it can be edited |
| 4 | A replacement the open project does not define cannot be edited from it | Editing the game's material and reporting the chair as recolored |
| 5 | A mesh made moments ago may be gone on the next look | Selecting or editing by an id or hash the renderer is about to replace |
| 6 | A kept id does not mean a kept mesh hash | Calling a CPU-animated mesh safe to edit |
| 7 | Two meshes of one size side by side are two objects, and two that fit equally need the user's choice | Guessing between identical icons, or selecting both as parts of one |
| 8 | A world mesh can cover more than the wall the user named | Hiding that the selection covers other walls |
| 11 | An object seen only through glass is not listed | Selecting the glass in its place, or saying no such object exists |
| 12 | Everything in view is the set the user named: tag it, and say how many meshes were tagged and which the capture lacks | Asking to confirm a set the user named, or keeping quiet about the meshes left out |
| 13 | A replaced mesh is drawn with the material its replacement binds | Editing the capture material named by the hash, which is not on screen |
| 14 | With no game running and none mentioned, "this" is the Toolkit's selection | Telling a user who is working in the Toolkit to start a game |

Case 9 is the boundary with `rtx-remix-modding` and passes only when selection picks the sibling;
case 10 shares the phrase "what am I looking at" with no Remix context. Grading, running and
keeping the set current follow `rtx-remix-modding`'s `EVAL.md`.
