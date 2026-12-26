import { type Demo, post, RECORDED, useAction } from "./api.ts";
import { Glass } from "./Glass.tsx";
import { number } from "./words.ts";

/** The simulated bank's buttons. The real server has no such addresses, so there this never appears. */
export function DemoDock({ demo, reload }: { demo: Demo; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const press = (path: string) => () => run(async () => { await post(path); await reload(); });
  const { sent, of, workers } = demo;
  const arriving = sent.broken || (sent.healthy === of.healthy && demo.sending) ? "broken" : "healthy";

  return (
    <Glass as="aside" className="dock" aria-label="Demo controls">
      <span className="dock-name">{RECORDED ? "Recorded demo" : "Simulated bank"}</span>
      {demo.sending ? (
        <span role="status">{number(sent[arriving])} of {number(of[arriving])} applications sent</span>
      ) : !sent.healthy ? (
        <button onClick={press("/demo/send/healthy")} disabled={busy}>Send healthy applications</button>
      ) : !sent.broken ? (
        <button onClick={press("/demo/send/broken")} disabled={busy}>Break supplier B's income feed</button>
      ) : (
        <>
          <span>{workers.length === 1 ? "1 worker" : `${workers.length} workers`} running</span>
          <button onClick={press("/demo/workers/kill")} disabled={busy || !workers.length}>Kill a worker</button>
          {workers.length < 2 && <button onClick={press("/demo/workers/start")} disabled={busy}>Start a worker</button>}
        </>
      )}
      {(error ?? demo.problem) && <span className="failed" role="alert">{error ?? demo.problem}</span>}
    </Glass>
  );
}
