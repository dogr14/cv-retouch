# M6.5.2 - Apply confirmed spot decisions to new full-resolution trials

Turn the audited M6.5.1 spot gallery into a selective repair workflow within
cv-retouch. Keep historical jobs, originals, final selections and preferences
read-only. Use the project's restricted runner for every image-producing step.
Do not infer human intent or re-detect faces.

1. Validate the complete exported review against the exact audit, subject,
   source, report proof and ordered points, including skipped records. Allow
   the existing M6.5.1 export. Bind new selection files to a particular preview
   audit. Reject stale inputs, conflicting identities and malformed labels.
2. Apply only individual soften decisions for points with a reviewed trial.
   Leave keep, uncertain, unmarked and previously processed points alone.
   Honor original/none as a whole-image veto. Use the selected level, or
   produce all three matched levels when no strength was explicitly chosen.
   Show the plan before export. A blank plan must produce no portraits.
3. Compose the exact decoded differences from the reviewed trial tiles on
   matching candidates, including multiple nearby spots with overlapping
   context. Reject overlapping changed pixels. Preserve orientation, alpha,
   protected areas and non-target subjects. No new clipping. Retain the total
   channel limit of 14 relative to the source. Recheck decoded pixels against
   the approved runs and the source. Produce an audit and replay evidence.
4. Provide a local review page, a desktop handoff and a CLI. Write results to
   fresh jobs only. Distinguish trials from final delivery and from tests.
5. Cover identity rejection, vetoes, selection combinations, rotations,
   overlapping contexts, empty plans and replay. If no human labels exist,
   exercise real assets in memory without writing selected portraits. Exercise
   the actual saving path on controlled synthetic fixtures. Test the browser,
   run full regression, and explain the workflow and outstanding human choices.
