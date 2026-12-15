# lightspeed.trex.project_wizard.core

Provides project-wizard schemas and project creation or repair services shared by Toolkit workflows.

## Responsibilities

- Validate project, mod, capture, and RTX Remix dependency paths.
- Distinguish missing project-layer metadata from other path validation failures.
- Create or repair project layers and their linked resources.
- Replace and save an existing project's selected capture before handing it to StageCraft.

## Non-Responsibilities

- Does not render wizard pages or windows.
- Does not own StageCraft workspace transitions.

## Architecture

- `ProjectWizardSchema` validates wizard inputs and raises `ProjectFileMetadataError` for missing project metadata.
- `ProjectWizardCore` creates or repairs project files from validated wizard data. Existing-project capture changes run
  in its isolated USD context so the selected capture is saved before the StageCraft context opens the project.
- Context-bound helper cores are released before that isolated context is destroyed on success, failure, or cancellation.
- Capture helpers in that temporary context opt out of global capture-import notifications; StageCraft publishes after live-stage reconciliation.
