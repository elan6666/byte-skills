import test from "node:test";
import assert from "node:assert/strict";
import { studioModel, effortLabel } from "../public/studio.js";

test("unbound and active profiles share a model-only effort label", () => {
  assert.equal(effortLabel(), "推理由会话决定");
  assert.equal(effortLabel({ hard: "ultra", light: "low", standard: "high" }), "low / high / ultra");
});
const sessions = ["a", "b", "c"].map((i) => ({
  harness: "test",
  nativeId: i,
  title: i,
  id: i,
}));
const board = {
  agents: [{ id: "editor", displayName: "Coordinator", session: sessions[0] }],
  teamLead: "editor",
  items: [],
};
const doc = {
  id: "first",
  task: "demo",
  state: "reviewed",
  decision: "revise",
  from: "test:app:a",
  to: "test:app:b",
  createdAt: "2026-01-01",
  reviewedAt: "2026-01-02",
};
const follow = {
  id: "second",
  task: "demo",
  state: "claimed",
  from: "test:app:a",
  to: "test:app:b",
  createdAt: "2026-01-03",
};
const model = (...handoffs) => studioModel({ sessions, board, handoffs });
test("coordinator, real receipts and revision history are independent of plans", () => {
  const { lead, rows, history, crew } = model(doc, follow);
  assert.equal(lead.name, "Coordinator");
  assert.equal(crew.length, 2);
  assert.deepEqual(crew[0].own, [follow]);
  assert.equal(rows.length, 1);
  assert.deepEqual(history, [doc]);
  assert.equal(history[0].decision, "revise");
  assert.equal(
    model().totals.every(([, n]) => !n),
    true,
  );
});
test("no collapsing open, overlapping, differently routed or different-task receipts", () => {
  for (const patch of [
    { task: "different" },
    { to: "test:cli:b" },
    { to: "test:app:c" },
    { from: "test:app:c" },
    { createdAt: "2026-01-01" },
  ]) {
    assert.equal(model(doc, { ...follow, ...patch }).rows.length, 2);
  }
  assert.equal(
    model({ ...doc, state: "returned", decision: null }, follow).rows.length,
    2,
  );
  assert.equal(
    model({ state: "invalid", id: "broken" }, follow).rows[0].id,
    "broken",
  );
});
test("an outcome belongs to an exact reviewed handoff and result", () => {
  const sha256 = "a".repeat(64);
  const outcome = { handoffId: doc.id, sha256, text: "No gain" };
  const view = studioModel({ sessions, board: { ...board, items: [{ id: doc.task, outcome }] } });
  const reviewed = { ...doc, decision: "accept", result: { sha256 } };
  assert.equal(view.outcome(reviewed), "No gain");
  assert.equal(view.outcome({ ...reviewed, state: "returned" }), "");
  assert.equal(view.outcome({ ...reviewed, id: follow.id }), "");
  assert.equal(view.outcome({ ...reviewed, result: { sha256: "b".repeat(64) } }), "");
  assert.equal(view.outcome(doc), "");
});
