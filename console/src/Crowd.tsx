import { useEffect, useRef, useState } from "react";
import { Glass } from "./Glass.tsx";
import { type Area, type Label, type Scene, Stage } from "./stage.ts";
import { number } from "./words.ts";

const GROUPS: Record<Label["group"], (count: number) => string> = {
  same: (count) => `${number(count)} get the same answer`,
  lucky: (count) => `${number(count)} approved by mistake, left alone`,
  unclear: (count) => `${number(count)} need a person to look`,
  harmed: (count) => `${number(count)} refused by mistake`,
};

/** `codes` holds one letter for each person, as in answers.ts. Two more: "?" cannot be judged, "N" not replayed yet. */
export function Crowd({ codes, scene, area, repaired = Infinity, lens = false, label }: {
  codes: string;
  scene: Scene;
  area: (width: number, height: number, scene: Scene) => Area;
  repaired?: number;
  lens?: boolean;
  label: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const glass = useRef<HTMLDivElement>(null);
  const count = useRef<HTMLSpanElement>(null);
  const stage = useRef<Stage | null>(null);
  const [labels, setLabels] = useState<Label[]>([]);

  useEffect(() => {
    const made = new Stage(canvas.current!, codes, scene, {
      area,
      onLabels: setLabels,
      onLens: lens
        ? (x, y, radius, harmed) => {
            const element = glass.current;
            if (!element) return;
            element.style.width = element.style.height = `${radius * 2}px`;
            element.style.transform = `translate(${x - radius}px, ${y - radius}px)`;
            count.current!.textContent = `${harmed} refused by mistake`;
          }
        : undefined,
    });
    stage.current = made;
    return () => made.stop();
    // The stage is told about later changes below. A different number of people needs a new one.
  }, [codes.length, area, lens]);

  useEffect(() => stage.current?.update(codes, repaired), [codes, repaired]);
  useEffect(() => stage.current?.show(scene), [scene]);

  return (
    <div className="crowd">
      <canvas ref={canvas} role="img" aria-label={label} />
      {lens && (
        <div className="lens-at" ref={glass} data-shown={scene === "crowd"} aria-hidden="true">
          <Glass className="lens-glass" bezel={34} strength={60} frost={0}><span ref={count} /></Glass>
        </div>
      )}
      <div className="crowd-labels" data-shown={scene === "sorted"}>
        {labels.map(({ group, count, x, y }) => (
          <span key={group} className={`group-${group}`} style={{ transform: `translate(${x}px, ${y}px)` }}>{GROUPS[group](count)}</span>
        ))}
      </div>
    </div>
  );
}

/** A row of small people. Colour marks the first `right` of them. */
export function People({ right, of, label }: { right: number; of: number; label: string }) {
  return (
    <span className="people" role="img" aria-label={label}>
      {Array.from({ length: of }, (_, index) => (
        <svg key={index} viewBox="0 0 20 32" className={index < right ? "on" : ""} style={{ "--hue": 15 + (index / of) * 330, "--at": index } as React.CSSProperties}>
          <circle cx="10" cy="7.5" r="5" /><path d="M2 32V22a8 8 0 0 1 16 0v10z" />
        </svg>
      ))}
    </span>
  );
}
