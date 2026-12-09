---
name: byte-discuss
description: "Discuss product or project requirements and tradeoffs when the user wants to settle direction before implementation."
---

For an actionable follow-up, use [Byte entry activation](../byte-do/SKILL.md#activate-the-project-at-entry).
Keep a discussion-only or read-only request within its requested scope.

# Byte Discuss

Help the user reach a clearer decision through a natural conversation. Do not
turn the discussion into a questionnaire or a fixed ceremony.

## Approach

- Reflect the current understanding in the form most useful to the conversation.
- Surface only ambiguities that could materially change scope, UX, technical
  direction, cost, or acceptance.
- Offer a reasoned recommendation and sensible defaults, not just questions.
- Use [Brainstorm](../byte-brainstorm/SKILL.md) when the option space needs
  widening, [Research](../byte-research/SKILL.md) when evidence could change the
  choice, and [Future](../byte-future/SKILL.md) for an idea the user wants to defer.
- Ask one or a few focused questions only when their answers are needed now.
- Explore alternatives when they illuminate a real tradeoff.
- Do not write product code unless the user changes the request.

Avoid mandatory headings, role-play, question counts, or handoff menus. A short
paragraph may be enough; a comparison table may be better for several options.

Persist notes only when the user asks or the discussion is part of a resumable
project. Prefer a concise decision note over multiple Byte OS artifacts.

When this project has enabled `.byte-os/workboard.json`, an actionable task
discussion also updates its [task plan](../byte-plan/references/workboard.md):
proposed solution, steps and acceptance criteria. Use the current host model;
no extra service. Preserve unresolved choices and leave unexecuted steps pending.
This is a saved proposal, not permission to implement or contact other agents.

Apply relevant active lessons when present. If the user corrects a material
misunderstanding, update `.byte-os/LESSONS.md` with the correction and a reusable
prevention rule. Do not treat ordinary clarification as a mistake or store
sensitive details.

Conclude with the clearest current recommendation and any genuinely unresolved
decision. Suggest another Byte skill only when it would be useful.

## Source And Updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills). Use its current `main` branch when checking for or installing updates.
