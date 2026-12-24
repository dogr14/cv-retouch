# Agent color grading, engine 2

Use the [M2.5 project and draft protocol](color_runtime_m25.md). Run `local_agent.py color describe` to check available operations, defaults, units, limits and readable versions. Use the smallest set of operations that serves the user's stated goal.

## Choose a correction

Inspect the requested scope before selecting parameters. The 16 luma bins span 0–15, 16–31 and so on to 240–255. Check percentiles and the actual composition. A missing sample is unknown.

- For a cast limited to a color family, use selective_color. Positive cyan, magenta and yellow reduce red, green and blue respectively. Positive black darkens the group. Relative mode scales by available channel headroom.
- For different casts across shadows, midtones or highlights, use color_balance with three RGB offsets per band. Preserve luma unless a brightness shift is intentional. Equal offsets cancel when preservation is on.
- For a palette anchored to brightness, use gradient_map at low opacity. Include stops at 0 and 255. Inspect skin carefully.
- For cross-channel correction use channel_mixer. Start from the identity matrix. Row sums near 100 and zero bias help preserve neutral grays.
- For complementary shadow and highlight colors, use split_tone. Begin at low strengths and inspect neutrals. Positive balance increases the contribution of the highlight hue.

## Target a brightness range

Every step accepts an optional luma object. The low and high endpoints use integer sRGB grayscale values. Feather extends outside the band on both sides. All steps read the same untouched layer input for this mask. To derive a second mask from a newly rendered result, use a separate authorized revision.

Example intent: “背景的黄灯冷一点，别改人和暗部。” Inspect the background and lamp edges first. If the user means only individual lamps, use a verified saved lamp selection. A possible candidate for a broader background correction follows.

```json
{
  "scope": {"region":"background"},
  "protect": ["face_skin","body_skin","hair","clothes","accessories"],
  "limits": {"max_skin_changed":0,"max_new_clipped":0},
  "steps": [
    {"op":"selective_color","group":"yellows","mode":"relative","yellow":-9,
     "luma":{"low":175,"high":255,"feather":25}}
  ]
}
```

Check luma_eligible_pixels against the requested region. These counts describe possible coverage before color-family weighting. They do not establish that a candidate changed a pixel. Compare changed, outside_luma_changed, new_clipped and the actual protected boundaries. A crop targets a dense area of edits. Inspect other relevant locations on the full composition. If the request is already satisfied, stop. If no eligible pixels exist, report it and do not silently widen the scope.
