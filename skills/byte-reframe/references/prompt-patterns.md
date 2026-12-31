# Byte Reframe · Reusable Prompt Patterns & Anti-Sycophancy Checklist

## Pattern 1 · Light Reset (Default in `/byte-do` Analysis & Planning)

Use before committing to an architecture, experiment plan, or multi-step fix:

1. **Premise check**: Which part of the prompt is an unverified assumption vs. a hard constraint? Should any named items (`A`, `B`) be merged, split, or dropped?
2. **MECE dimensions**: Reorganize the space into orthogonal dimensions (`1..N`), listing newly added dimensions (`C, D, E...`) separately from the original prompt.
3. **External judge**: Name the single observation, test, or counterexample outside our own prose that proves which option is right.

## Pattern 2 · Full Deep Reframing (`/byte-reframe` & Research Initiation)

1. **Ambiguity split**: List 2–3 possible problem definitions, their exact field names, and the distinguishing test; select one and justify why.
2. **MECE delta table**: Columns `Dimension | Origin (User A/B vs. Added) | Disposition (Keep/Merge/Drop/Add) | Rationale | Primary Evidence`.
3. **Sharpen 4 questions**: Specialist blind spot · Rawest primary artifact · Concrete method/tool · Independent verification gate.
4. **Terminology & cross-field transfer**: 8–12 verified terms + 2–3 neighboring fields with explicit **Analogy Breaks When** boundary notes.
5. **Restated brief**: Compact action prompt ready for direct execution or `byte-do` routing.

## Anti-Sycophancy Self-Check

- Did I merely re-label `A` and `B` without testing whether they overlap or miss the bottleneck?
- Did I keep a flawed assumption just because the user suggested it?
- Does every borrowed analogy state where it fails?
- Are all cited URLs/papers actually opened and verified, with unverified ones removed?
