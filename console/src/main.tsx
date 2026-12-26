import "@fontsource-variable/special-gothic/wdth.css";
import "./style.css";
import { IconContext, MoonIcon, SunIcon } from "@phosphor-icons/react";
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

function ThemeButton() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const other = theme === "dark" ? "light" : "dark";
  const change = () => {
    document.documentElement.dataset.theme = other;
    localStorage.setItem("theme", other);
    setTheme(other);
  };
  return <button type="button" onClick={change} aria-label={`Use ${other} mode`}>{theme === "dark" ? <SunIcon /> : <MoonIcon />}</button>;
}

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
        <ThemeButton />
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
  <StrictMode><IconContext.Provider value={{ size: "1em", weight: "regular", "aria-hidden": true }}><App /></IconContext.Provider></StrictMode>,
);
