# M1.3 · Adaptive pearl portrait retouching

Build a local, non-generative portrait retouching module. Use the DSC_2692 pearl edit as a visual reference. Derive face and body masks from semantic segmentation and landmarks on each new image. Scale the effect to the subject, follow existing light, and preserve identity, eye makeup, body paint, jewelry, clothing and transparency. Expose bounded controls for smoothing, cool rose tint, sculpting and pearly highlights. Skip uncertain regions and report them. Save a reusable preset, frozen masks, a replayable recipe and a seven-step notebook. Validate on the original pose and two different poses, including a pixel-level check of protected regions.

## Visual brief

Blend broad cool rose shadows with luminous skin. Preserve the original red makeup and eye shape. Use restrained highlights on the upper cheeks and nose, with softer sheen on the shoulders and limbs. Keep natural folds and fine texture. Avoid artificial white strokes or glitter across the whole body. If the head is turned or feature placement is uncertain, favor the original lighting over guessed facial details.

## Agent review

Work locally on a single portrait. Keep the input and prior runs immutable. Review the actual influence mask and face crop before proposing stronger settings. Treat successful numerical checks as pending review. Do not learn a preference from an unconfirmed result.
