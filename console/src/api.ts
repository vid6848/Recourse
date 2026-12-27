import { useCallback, useEffect, useRef, useState } from "react";

export type Rings = { exposed: number; touched: number; changed: number; harmed: number; "cannot tell": number; "not harmed"?: number };

export type Single = {
  kind: "unit_error" | "swapped_fields" | "lost_values" | "wrong_cutoff" | "wrong_model" | "bad_training";
  field?: string;
  fields?: string[];
  where: { supplier: string } | null;
  window: { from: string; to: string };
  correction?: { multiply_by?: number; set_cutoff?: number; use_model?: string };
};

export type Fault = Single | { kind: "combined"; faults: Single[] };

export const parts = (fault: Fault) => (fault.kind === "combined" ? fault.faults : [fault]);

export type Job = {
  kind: "replay" | "send";
  first: number;
  last: number;
  worker: string | null;
  claim_ended: boolean | null;
  done: boolean;
};

export type Case = {
  id: number;
  proposed_by: string;
  fault: Fault;
  opened_at: string;
  closed_at: string | null;
  exposed: number;
  replayed: number;
  rings: Rings;
  reasons: Record<string, number>;
  remedies: { action: "reconsider" | "specialist"; owed: number; sent: number }[];
  elsewhere: { case: number; count: number }[];
  approved_by: string[];
  approvals_needed: number;
  list: string;
  jobs: Job[];
};

export type Overview = {
  answers: { supplier: string | null; answer: string; count: number }[];
  dismissed: { by: string; change: string; reason: string }[];
  cases: { id: number; proposed_by: string; opened_at: string; closed_at: string | null; kind: Fault["kind"] }[];
};

type Shift = {
  kind: "input";
  supplier: string;
  field: string;
  before: number;
  during: number;
  missing_before: number;
  missing_during: number;
};
type Release = { kind: "model" | "cutoff"; old: string | number; new: string | number; changed: number };

export type Alarm = {
  name: string;
  about: (Shift | Release) & { start: string; end: string };
  ai_faults: Single[];
  ai_intended: string | null;
  rule_faults: Single[];
};

export type Investigation = {
  decisions: number;
  ai_problem: string | null;
  alarms: Alarm[];
  notes: { at: string; note: string }[];
  conversation: { role: string; content: string }[];
};

export type Demo = {
  sending: boolean;
  sent: { healthy: number; broken: number };
  of: { healthy: number; broken: number };
  problem: string | null;
  workers: string[];
  edited: number | null;
};

/** True only in the public website, where a recording of the demo answers instead of a server. */
export const RECORDED = import.meta.env.MODE === "website";

async function load() {
  const [{ player }, tape] = await Promise.all([import("./recorded.ts"), fetch("recording.json")]);
  return player(await tape.json());
}
const recording = RECORDED ? load() : null;
recording?.catch(() => {}); // each question below reports it

export class Failed extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let reply: Response;
  try {
    reply = await (recording ? (await recording)(path, init) : fetch(path, init));
  } catch {
    throw new Failed(0, RECORDED ? "The recording did not load. Refresh the page to try again." : "The Recourse server is not answering. Check that it is still running.");
  }
  const body = await reply.json().catch(() => null);
  if (!reply.ok) {
    const detail = body?.detail;
    const text = Array.isArray(detail) ? detail.map((each) => each.msg).join(", ") : detail;
    throw new Failed(reply.status, text ?? `The server answered with error ${reply.status}.`);
  }
  return body;
}

export const post = <T>(path: string, body?: unknown) =>
  call<T>(path, {
    method: "POST",
    headers: body === undefined ? {} : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

/** Reads an address now and again every second. An address that does not exist is asked only once. */
export function useLive<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Failed | null>(null);
  const reload = useRef<() => Promise<void>>(async () => {});

  useEffect(() => {
    let timer = 0;
    let current = true;
    setData(null);
    setError(null);
    const read = async () => {
      window.clearTimeout(timer);
      let again = true;
      try {
        const fresh = await call<T>(path);
        if (!current) return;
        setData(fresh);
        setError(null);
      } catch (failed) {
        if (!current) return;
        setError(failed as Failed);
        again = (failed as Failed).status !== 404;
      }
      window.clearTimeout(timer); // another read may have finished first
      if (again) timer = window.setTimeout(read, 1000);
    };
    reload.current = read;
    void read();
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [path]);

  return { data, error, reload: useCallback(() => reload.current(), []) };
}

/** Runs one action at a time and keeps its error for the page to show. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failed) {
      setError((failed as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}
