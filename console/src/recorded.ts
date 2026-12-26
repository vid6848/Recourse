import type { Case, Demo, Investigation, Overview } from "./api.ts";

type Timed<T> = (T & { at: number })[];
type Look = { workers: string[]; case: Case };

/** What faultlab/record.py saved. */
export type Recording = {
  recorded: string;
  of: Demo["of"];
  batches: Record<"healthy" | "broken", Timed<{ sending: boolean; sent: Demo["sent"]; answers: Overview["answers"] }>>;
  found: Record<"healthy" | "broken", { took: number; report: Investigation }>;
  replay: Timed<Look>;
  repair: Timed<Look>;
  crash: { killed: { killed: string; in_the_middle_of_a_job: boolean }; started: string; repair: Timed<Look> };
  verifying: number;
  accepted: unknown;
  rejected: unknown;
  edited: number;
};

const answer = (body: unknown, status = 200) => Response.json(body, { status });
const refuse = (detail: string, status = 409) => answer({ detail }, status);
const person = (name: string) => name.trim().toLowerCase();

/** Answers like the demo's server, from a recording. Everything a visitor does stays in this tab until it is refreshed. */
export function player(tape: Recording, now = () => performance.now()) {
  const sentAt: { healthy?: number; broken?: number } = {};
  const approved: string[] = [];
  const dismissed: Overview["dismissed"] = [];
  let opened: { at: number; by: string } | null = null;
  let repairing: { at: number; frames: Timed<Look> } | null = null;
  let killed = false;
  let started = false;
  let edited = false;

  /** The last thing the server had said by this moment. */
  const seen = <T extends { at: number }>(frames: T[], since: number) =>
    frames.findLast(({ at }) => at <= now() - since) ?? frames[0];
  const wait = (time: number) => new Promise((done) => setTimeout(done, time));

  const bank = () => {
    if (sentAt.broken !== undefined) return seen(tape.batches.broken, sentAt.broken);
    if (sentAt.healthy !== undefined) return seen(tape.batches.healthy, sentAt.healthy);
    return { sending: false, sent: { healthy: 0, broken: 0 }, answers: [] };
  };

  const workers = () => [
    ...(repairing ? seen(repairing.frames, repairing.at) : tape.replay[0]).workers,
    ...(started ? [tape.crash.started] : []),
  ];

  const current = (): Case | null => {
    if (!opened) return null;
    const found = seen(tape.replay, opened.at).case;
    const mine = { ...found, proposed_by: opened.by, approved_by: approved };
    if (!repairing) return mine;
    // Only the progress comes from here: the crash was recorded in a second run.
    const { jobs, remedies, closed_at } = seen(repairing.frames, repairing.at).case;
    return { ...mine, jobs, remedies, closed_at };
  };

  function send(name: "healthy" | "broken") {
    if (bank().sending) return refuse("the bank is already sending applications");
    if (sentAt[name] !== undefined || (name === "broken" && sentAt.healthy === undefined)) {
      return refuse("send the healthy applications first, and each batch once");
    }
    sentAt[name] = now();
    return answer(null, 202);
  }

  function approve(name: string) {
    const one = current();
    if (!one) return refuse("no such case");
    if (name === one.proposed_by) return refuse("the person who proposed a case cannot approve it");
    if (one.replayed < one.exposed) return refuse("replay has not finished");
    if (one.closed_at) return refuse("the case is closed");
    if (approved.includes(name)) return refuse("this person has already approved");
    approved.push(name);
    if (approved.length === one.approvals_needed) repairing = { at: now(), frames: tape.repair };
    return answer({ approvals: approved.length }, 201);
  }

  function kill() {
    if (killed || !repairing || current()?.closed_at) {
      return refuse("This recording holds one crash, while the repairs go out.");
    }
    killed = true;
    repairing = { at: now(), frames: tape.crash.repair };
    return answer(tape.crash.killed);
  }

  return async function reply(path: string, init?: RequestInit): Promise<Response> {
    const body = init?.body ? JSON.parse(init.body as string) : {};
    const one = current();
    switch (`${init?.method ?? "GET"} ${path}`) {
      case "GET /demo/state": {
        const { sending, sent } = bank();
        return answer({ sending, sent, of: tape.of, problem: null, workers: workers(), edited: edited ? tape.edited : null } satisfies Demo);
      }
      case "GET /v1/overview": {
        const cases = one
          ? [{ id: one.id, proposed_by: one.proposed_by, opened_at: one.opened_at, closed_at: one.closed_at, kind: one.fault.kind }]
          : [];
        return answer({ answers: bank().answers, dismissed, cases } satisfies Overview);
      }
      case "POST /demo/send/healthy":
        return send("healthy");
      case "POST /demo/send/broken":
        return send("broken");
      case "POST /v1/investigations": {
        const { took, report } = tape.found[sentAt.broken === undefined ? "healthy" : "broken"];
        await wait(took);
        return answer(report);
      }
      case "POST /v1/dismissals":
        dismissed.unshift(body);
        return answer(null, 201);
      case "POST /v1/cases":
        if (one) return refuse("a case is already open for this exact fault");
        opened = { at: now(), by: person(body.by) };
        return answer({ id: tape.replay[0].case.id }, 201);
      case "POST /demo/workers/kill":
        return kill();
      case "POST /demo/workers/start":
        started = killed;
        return answer(null);
    }
    if (!one || !path.includes(`/cases/${one.id}`)) {
      return refuse("This is a recording, and it starts again when the page is refreshed. Open the case again from the console.", 404);
    }
    if (path.endsWith("/approvals")) return approve(person(body.by));
    if (path.endsWith("/edit")) {
      edited = !edited;
      return answer(null);
    }
    if (path.endsWith("/verify")) {
      await wait(tape.verifying);
      return answer(edited ? tape.rejected : tape.accepted);
    }
    return answer(one);
  };
}
