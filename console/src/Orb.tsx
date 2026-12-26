import type { Rings } from "./api.ts";
import { number } from "./words.ts";

export type RingName = "exposed" | "touched" | "changed" | "harmed";
const NAMES: RingName[] = ["exposed", "touched", "changed", "harmed"];

/** Four suns, one inside another. The area of each is its true share of the exposed decisions. */
export function Orb({ rings, exposed, focus }: { rings: Rings; exposed: number; focus?: RingName | null }) {
  const size = (name: RingName) => (name === "exposed" ? 1 : Math.sqrt(rings[name] / Math.max(exposed, 1)));
  const said = `${number(exposed)} exposed, ${number(rings.touched)} touched, ${number(rings.changed)} changed, ${number(rings.harmed)} harmed`;
  return (
    <div className="orb" role="img" aria-label={`Rings sized by count: ${said}`} data-focus={focus ?? undefined}>
      {NAMES.map((name) => (
        <div key={name} className={`ring ring-${name}`}>
          <i style={{ transform: `scale(${size(name)})` }} />
        </div>
      ))}
    </div>
  );
}
