# M6.0 — Make existing retouch tools callable from a job

Build a small local Python facade named changzhao for the existing Windows installation.
A retouch agent should write a task script without editing the engine, changing working
directories to the repository, or inserting internal paths. Keep the desk, its database,
existing CLI commands and job layout compatible. Do not move historical material.

1. Expose discoverable array operations for sRGB loading, masks, local adjustments,
   frequency separation, protected warps, previews and comparisons. Reuse existing
   kernels and GPU-only analysis. Document units, mutability and limitations.
2. Reuse retouch_job for creation, exact path lookup, rounds and exclusive retention.
   Preserve the task script, arguments and input identity for replay in a new round.
3. Run daily task code with reduced Windows write privileges. Verify protection before
   task execution, fail closed and leave developer permissions unchanged. Distinguish
   this runner from a sandbox for hostile code or a restriction on the parent agent.
4. Check imports from outside the repository, operation invariants, replay, no overwrite,
   denied source writes and existing job tests. Exercise a small DSC_2692 preview using
   existing CV routines only. Never alter originals, historical files or the desk.
5. Report observed results and limitations separately. Avoid a new service or UI.
