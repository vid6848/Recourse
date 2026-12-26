// Run: node --test console/recorded.test.ts
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { player, type Recording } from "./src/recorded.ts";

const tape: Recording = JSON.parse(readFileSync(new URL("recording/recording.json", import.meta.url), "utf8"));

function visitor() {
  let clock = 0;
  const reply = player(tape, () => clock);
  const get = async (path: string) => (await reply(path)).json();
  const post = async (path: string, body?: unknown) => {
    const done = await reply(path, { method: "POST", body: body && JSON.stringify(body) });
    return { status: done.status, ...(await done.json()) };
  };
  const refused = async (path: string, body?: unknown) => assert.equal((await post(path, body)).status, 409, path);
  return { get, post, refused, later: (time: number) => (clock += time), reply };
}

async function untilApproved(me: ReturnType<typeof visitor>) {
  await me.refused("/demo/send/broken");
  await me.post("/demo/send/healthy");
  await me.refused("/demo/send/broken"); // still sending
  me.later(60_000);
  await me.refused("/demo/send/healthy");
  assert.equal((await me.post("/v1/investigations")).alarms.length, 0);
  await me.post("/demo/send/broken");
  me.later(60_000);
  const [alarm] = (await me.post("/v1/investigations")).alarms;
  assert.equal(alarm.ai_faults[0].correction.multiply_by, 12);

  await me.refused("/demo/workers/kill");
  assert.equal((await me.reply("/v1/cases/1")).status, 404);
  assert.equal((await me.post("/v1/cases", { fault: alarm.ai_faults[0], by: " Asha " })).id, 1);
  await me.refused("/v1/cases", { fault: alarm.ai_faults[0], by: "asha" });
  await me.refused("/v1/cases/1/approvals", { by: "ravi" }); // still replaying
  me.later(60_000);
  await me.refused("/v1/cases/1/approvals", { by: "ASHA" });
  assert.equal((await me.post("/v1/cases/1/approvals", { by: "Ravi" })).approvals, 1);
  await me.refused("/v1/cases/1/approvals", { by: "ravi " });
  assert.equal((await me.get("/v1/cases/1")).jobs.some((job: { kind: string }) => job.kind === "send"), false);
  assert.equal((await me.post("/v1/cases/1/approvals", { by: "meera" })).approvals, 2);
}

async function untilProved(me: ReturnType<typeof visitor>) {
  me.later(60_000);
  const one = await me.get("/v1/cases/1");
  assert.ok(one.closed_at);
  assert.deepEqual([one.exposed, one.rings.touched, one.rings.changed, one.rings.harmed], [1053, 1005, 410, 409]);
  assert.deepEqual(one.remedies, [{ action: "reconsider", owed: 409, sent: 409 }]);
  assert.deepEqual([one.proposed_by, one.approved_by], ["asha", ["ravi", "meera"]]);
  await me.refused("/demo/workers/kill");

  const verify = async () => (await me.post("/demo/cases/1/verify")).accepted;
  assert.equal(await verify(), true);
  await me.post("/demo/cases/1/edit");
  assert.equal((await me.get("/demo/state")).edited, tape.edited);
  assert.equal(await verify(), false);
  await me.post("/demo/cases/1/edit");
  assert.equal(await verify(), true);
}

test("the whole recall, undisturbed", async () => {
  const me = visitor();
  await untilApproved(me);
  assert.equal((await me.get("/demo/state")).workers.length, 2);
  await untilProved(me);
});

test("a worker killed while the repairs go out", async () => {
  const me = visitor();
  await untilApproved(me);
  me.later(3_000);
  const { killed } = await me.post("/demo/workers/kill");
  const { workers } = await me.get("/demo/state");
  assert.equal(workers.length, 1);
  const { jobs } = await me.get("/v1/cases/1");
  assert.ok(jobs.some((job: { worker: string; done: boolean }) => job.worker === killed && !job.done));
  await me.refused("/demo/workers/kill");
  await me.post("/demo/workers/start");
  assert.equal(new Set((await me.get("/demo/state")).workers).size, 2);
  await untilProved(me);
});

test("a change that was left alone, and two visitors who do not see each other", async () => {
  const [me, other] = [visitor(), visitor()];
  await me.post("/v1/dismissals", { by: "asha", change: "a change", reason: "planned" });
  await me.post("/demo/send/healthy");
  assert.equal((await me.get("/v1/overview")).dismissed[0].reason, "planned");
  assert.deepEqual(await other.get("/v1/overview"), { answers: [], dismissed: [], cases: [] });
  assert.equal((await other.get("/demo/state")).sending, false);
});
