# M6.4.1 - Recover missed portraits without weakening protection

Use only the existing local CV SDK and restricted runner in cv-retouch. Preserve
originals, earlier jobs and final selections. Compare the same 32 unique inputs
by SHA-256 in a new job. Never tune by source name or generate facial content.

* Retry uncertain small faces with a bounded crop from independent semantic
  evidence. Map points back correctly. Reject ambiguous, unsupported or extreme
  poses. Log original and retry measurements. Keep reliable baseline geometry.
* Trace remaining pixels after each exclusion. Investigate cool skin, pale hair
  and segmentation scale. Permit conservative local evidence where justified.
  Keep eye, lip, hair, transparency, clipping and 14-level delta safeguards.
* Compare decisions against M6.4. Audit decoded outputs and replay one candidate.
  Test failure paths. Review recovered masks visually and supply a blank human
  labeling workflow. Separate observations from human labels and aesthetic approval.
* Report losses and exclusions as well as gains. No automatic final promotion.
