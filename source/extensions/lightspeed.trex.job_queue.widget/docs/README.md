# lightspeed.trex.job_queue.widget

Lightspeed workspace extension that exposes `omni.flux.job_queue.widget` through RTX Remix workspace windows.

## Responsibilities

- Register the RTX Remix job queue and job details workspace windows.
- Wire the Flux `QueueWidget` to the shared queue and `ApplyExecutor`.
- Register generic presentation for the reusable `TextureOptimizationJob`; product-specific producer details remain in
  their owning extensions.
- Register the USD usage provider from `lightspeed.trex.asset_pipeline.core` for graph deletion.

## Non-Responsibilities

- Persisting jobs, results, callback events, or execution state.
- Rendering the generic queue tree, toolbar, filters, or details panel internals.
- Owning product-specific Apply handlers or producer display adapters.
- Discovering USD usage or deleting job files.
- Loading application layouts.

## Architecture

- **`JobQueueWorkspace`** creates the docked queue workspace, builds `QueueWidget`, and passes the Stagecraft
  `context_name` into the shared Flux UI.
- **`JobDetailsWindow`** embeds the Flux details panel and receives the queue model after the queue workspace creates it.
- **`TextureOptimizationDisplayAdapter`** describes shared processing, publication, and Apply lifecycle states. It derives
  an exact local input directory for Inputs and a processed-texture directory for the product section placed after
  Outputs. Each section opens only the directory it represents, without importing any producer product or promoting
  file actions to the graph row.
- **Apply routing** uses the single runtime owned by `omni.flux.job_queue.core.handlers`; product extensions register
  exact handler classes for concrete jobs.
- **USD usage** protects layers that open stages compose, their muted layers, and the files those layers refer to.
  The provider follows layer references even when the stage does not compose the referenced layer.
  It skips the capture layer. It reads other layers in the capture folder only if a project layer refers to them or
  a stage mutes them.
  The provider reports folders because the queue deletes whole folders. If the provider cannot read an existing layer,
  it reports no verified project roots. The queue then keeps all published output folders.

  **Warning:** A closed USD file that no open stage uses or refers to does not protect a job output.
