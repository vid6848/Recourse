import { type Demo, type Overview as Data, RECORDED, useLive } from "./api.ts";
import { kinds, number, percent } from "./words.ts";

function suppliers(answers: Data["answers"]) {
  const found = new Map<string, { total: number; approved: number }>();
  for (const { supplier, answer, count } of answers) {
    const name = supplier ?? "Not recorded";
    const each = found.get(name) ?? { total: 0, approved: 0 };
    each.total += count;
    if (answer === "approved") each.approved += count;
    found.set(name, each);
  }
  return [...found];
}

export function Overview({ demo, checking, problem, check }: {
  demo: Demo | null;
  checking: boolean;
  problem: string | null;
  check: () => void;
}) {
  const { data, error } = useLive<Data>("/v1/overview");
  const rows = suppliers(data?.answers ?? []);
  const total = rows.reduce((sum, [, { total }]) => sum + total, 0);

  return (
    <main className="overview">
      <section className="opening">
        <h1>{data ? (total ? `${number(total)} decisions on record` : "No decisions yet") : "Reading the record"}</h1>
        <p className="lead">
          {total || !data
            ? "Each one can be replayed exactly, so a wrong one can be found and put right."
            : demo
              ? "Send the healthy applications to begin."
              : "Send an application to the decision API and it will appear here."}
        </p>
        <button className="primary" onClick={check} disabled={!total || checking || demo?.sending}>
          {checking ? "Checking the record" : "Check for problems"}
        </button>
        {RECORDED && (
          <p className="quiet">
            This is a recording of a real run on 5,238 public mortgage applications, played back in your browser. Your clicks
            and the names you type stay on this page. Refresh to start again.
          </p>
        )}
        {(problem || error) && <p className="failed" role="alert">{problem ?? error?.message}</p>}
      </section>

      {rows.length > 0 && (
        <section className="sheet" aria-labelledby="suppliers">
          <h2 id="suppliers">Approvals by data supplier</h2>
          <table>
            <thead>
              <tr><th>Supplier</th><th className="figure">Decisions</th><th className="figure">Approved</th><th aria-hidden="true" /></tr>
            </thead>
            <tbody>
              {rows.map(([name, { total, approved }]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td className="figure">{number(total)}</td>
                  <td className="figure">{percent(approved / total)}</td>
                  <td className="wide" aria-hidden="true">
                    <span className="bar-line"><i style={{ width: percent(approved / total) }} /></span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {data && (
        <section className="sheet" aria-labelledby="cases">
          <h2 id="cases">Recall cases</h2>
          {data.cases.length ? (
            <table>
              <thead><tr><th>Case</th><th>Fault</th><th>Opened by</th><th>Status</th></tr></thead>
              <tbody>
                {data.cases.map((each) => (
                  <tr key={each.id}>
                    <th scope="row"><a href={`#/case/${each.id}`}>Case {each.id}</a></th>
                    <td>{kinds[each.kind]}</td>
                    <td className="name">{each.proposed_by}</td>
                    <td>{each.closed_at ? "Closed" : "Open"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>No cases yet. Check for problems, then open a case for a confirmed fault.</p>
          )}
        </section>
      )}

      {data && data.dismissed.length > 0 && (
        <section className="sheet" aria-labelledby="dismissed">
          <h2 id="dismissed">Changes left alone</h2>
          <table>
            <thead><tr><th>Change</th><th>Reason given</th><th>Decided by</th></tr></thead>
            <tbody>
              {data.dismissed.map(({ change, reason, by }, index) => <tr key={index}><th scope="row">{change}</th><td>{reason}</td><td className="name">{by}</td></tr>)}
            </tbody>
          </table>
        </section>
      )}
    </main>
  );
}
