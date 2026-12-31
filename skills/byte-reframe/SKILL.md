---
name: byte-reframe
description: Unanchored problem reframing, anti-sycophancy premise checks, MECE dimension expansion, task sharpening, and verified cross-field terminology mapping.
---

# Byte Reframe · Unanchored Reframing & Sharpen

Standalone entry for `/byte-reframe` (also invoked automatically by `/byte-do` before analysis, planning, brainstorming, and research). Break anchoring bias on user-supplied categories (`A`, `B`), challenge flawed premises instead of flattering them, expand into a MECE dimension framework, deepen the task (`sharpen`), and translate it into verified expert vocabulary (`reframe`).

## 1. Core Protocol

Follow [unanchored-reframe](references/unanchored-reframe.md) end-to-end:

1. **Anti-Sycophancy & Premise Audit**: Challenge hidden assumptions; explicitly state what is **merged**, **dropped**, or **revised** from the user's initial `A / B` framing while honoring hard constraints.
2. **MECE Dimension Expansion**: Step back to first principles, diverge to uncover missing dimensions (`C, D, E, F, G...`), and synthesize an orthogonal MECE taxonomy with one-line rationales.
3. **Sharpen (Deeper, Not Bigger)**: Answer the 4 expert questions (missed angle, rawest source, exact tools/methods, external judge); recommend settling empirical questions via cheap prototypes first.
4. **Reframe (Expert Vocabulary & Analogy Boundaries)**: Disambiguate interpretations, map high-leverage verified terms (never invent unverified links), borrow 2–3 cross-field analogies with explicit **where-analogy-breaks** limits, and output a crisp restated problem.

## 2. Mode Selection & Verification

| Need | Depth | Reference / Script |
| --- | --- | --- |
| Quick premise & MECE reset | Light (Steps 1–2 + external check) | [unanchored-reframe](references/unanchored-reframe.md) |
| Full research / architecture / deep dive | Full (Steps 1–4) | [prompt-patterns](references/prompt-patterns.md) |
| Structural completeness self-check | Scripted check (no network) | `python3 -B "$HOME/.agents/skills/byte-reframe/scripts/reframe_check.py" --check-file <report.md> --mode full` |

- Repo checkout path when not globally installed: `skills/byte-reframe/scripts/reframe_check.py`.
- Keep all external citations strictly verified from opened files or pages (`unslop`: no filler, no ungrounded claims).
