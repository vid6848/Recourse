import "@fontsource/special-gothic-expanded-one";
import "@fontsource-variable/special-gothic";
import "./style.css";
import { IconContext } from "@phosphor-icons/react";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { type Demo, type Investigation as Found, post, useAction, useLive } from "./api.ts";
import { CasePage } from "./CasePage.tsx";
import { DemoDock } from "./DemoDock.tsx";
import { Glass } from "./Glass.tsx";
import { Home } from "./Home.tsx";
import { Investigation } from "./Investigation.tsx";
import { Overview } from "./Overview.tsx";
import { Results } from "./Results.tsx";

const PAGES = [["#/", "What it is"], ["#/results", "Results"], ["#/console", "Console"], ["#/investigation", "Investigation"]];

function App() {
  const [hash, setHash] = useState(location.hash || "#/");
  const [found, setFound] = useState<Found | null>(null);
  const { data: demo, reload } = useLive<Demo>("/demo/state");
  const { busy: checking, error: problem, run } = useAction();

  useEffect(() => {
    const move = () => {
      setHash(location.hash || "#/");
      scrollTo({ top: 0, behavior: "instant" });
    };
    addEventListener("hashchange", move);
    return () => removeEventListener("hashchange", move);
  }, []);

  const check = () =>
    void run(async () => {
      setFound(await post<Found>("/v1/investigations"));
      location.hash = "#/investigation";
    });

  const caseId = /^#\/case\/(\d+)$/.exec(hash)?.[1];
  const asked = { demo, checking, problem, check };
  return (
    <>
      <Glass as="nav" className="bar" aria-label="Pages">
        <a className="wordmark" href="#/">Recourse</a>
        {PAGES.map(([to, name]) => (
          <a key={to} href={to} aria-current={hash === to ? "page" : undefined}>{name}</a>
        ))}
      </Glass>
      {caseId ? <CasePage key={caseId} id={caseId} demo={demo} />
        : hash === "#/investigation" ? <Investigation found={found} {...asked} />
        : hash === "#/results" ? <Results />
        : hash === "#/console" ? <Overview {...asked} />
        : <Home />}
      {demo && /^#\/(console|investigation|case)/.test(hash) && <DemoDock demo={demo} reload={reload} />}
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode><IconContext.Provider value={{ size: "1em", weight: "duotone", "aria-hidden": true }}><App /></IconContext.Provider></StrictMode>,
);
