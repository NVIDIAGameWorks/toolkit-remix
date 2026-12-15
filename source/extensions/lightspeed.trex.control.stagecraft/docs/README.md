# lightspeed.trex.control.stagecraft

Controls the StageCraft USD context, workspace lifecycle, and StageCraft-owned navigation.

## Responsibilities

- Create and manage the StageCraft USD stage and its application event subscriptions.
- Validate project-open requests, present repair guidance, and transition valid or repaired projects to the workspace.
- Prefill the existing Project Wizard capture picker for project-open requests that require capture selection.
- Register the always-enabled Ingestion sidebar action separately from project-dependent StageCraft navigation.
- Open IngestCraft after on-demand activation completes, coalescing repeated requests and reporting activation timeouts.

## Non-Responsibilities

- Does not create the IngestCraft stage or UI; the IngestCraft control and widget extensions own them.
- Does not implement extension activation; it calls the loader in `lightspeed.trex.utils.widget`.
- Does not own Home card visibility, validity, or missing-path guards; `lightspeed.trex.home.widget` owns them.

## Architecture

`TrexStageCraftControlExtension` owns a `Setup` instance. `Setup` manages the StageCraft stage, event subscriptions,
and sidebar actions. The Modding and Ingestion actions use separate subscriptions so project state only controls
Modding. Ingestion awaits the shared IngestCraft loader before applying the IngestCraft layout. Project-open events are
fully validated once here before the unsaved-project prompt; the accepted callback opens the captured path without
revalidating it. Capture-selection requests open the prefilled Project Wizard instead, allowing the wizard core to save
the selected capture before StageCraft opens the project. `Setup` retains its deferred stage, layout, and IngestCraft tasks until they complete and cancels any
remaining work during teardown.

After project opening, StageCraft waits for USD loading and streaming to finish, then checks the composed capture's
file metadata for file type and read access before enabling Modding. Inconclusive storage errors offer Retry or Close Project.
An invalid or missing capture opens the existing modal Project Wizard for capture selection, including when USD
retains a deleted capture in memory. Cancel unloads that project and returns to Home. Successful repair keeps the
project open in the workspace. A cancelled wizard from an older project cannot unload a newer project.
Replacing a populated invalid dependencies directory still requires the existing rebuild confirmation; declining
preserves its contents and returns Home. An unsuccessful close is logged and capture validation is queued as a fresh
owned task, keeping Modding disabled without retaining recursive retry frames or showing another close-error dialog.
When the wizard repairs the current project without reopening its stage, StageCraft refreshes the capture through
the shared capture core so legacy render settings reach the active session layer before listeners are notified.
