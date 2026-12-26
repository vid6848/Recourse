import { useEffect, useRef, useState } from "react";
import { type Area, type Label, type Scene, Stage } from "./stage.ts";
import { number } from "./words.ts";

const GROUPS: Record<Label["group"], (count: number) => string> = {
  same: (count) => `${number(count)} get the same answer`,
  lucky: (count) => `${number(count)} approved by mistake, left alone`,
  unclear: (count) => `${number(count)} need a person to look`,
  harmed: (count) => `${number(count)} refused by mistake`,
};

/** `codes` holds one letter for each person, as in answers.ts. Two more: "?" cannot be judged, "N" not replayed yet. */
export function Crowd({ codes, scene, area, repaired = Infinity, label }: {
  codes: string;
  scene: Scene;
  area: (width: number, height: number, scene: Scene) => Area;
  repaired?: number;
  label: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<Stage | null>(null);
  const [labels, setLabels] = useState<Label[]>([]);

  useEffect(() => {
    const made = new Stage(canvas.current!, codes, scene, {
      area,
      onLabels: setLabels,
    });
    stage.current = made;
    return () => made.stop();
    // The stage is told about later changes below. A different number of people needs a new one.
  }, [codes.length, area]);

  useEffect(() => stage.current?.update(codes, repaired), [codes, repaired]);
  useEffect(() => stage.current?.show(scene), [scene]);

  return (
    <div className="crowd">
      <canvas ref={canvas} role="img" aria-label={label} />
      <div className="crowd-labels" data-shown={scene === "sorted"}>
        {labels.map(({ group, count, x, y }) => (
          <span key={group} className={`group-${group}`} style={{ transform: `translate(${x}px, ${y}px)` }}>{GROUPS[group](count)}</span>
        ))}
      </div>
    </div>
  );
}
