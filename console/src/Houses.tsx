type Look = { x: number; width: number; height: number; roof: "gable" | "hip" | "barn"; tone: 1 | 2 | 3; at: number };

/** One house standing on y = 0. Its windows light up, and its chimney smokes when pointed at. */
function House({ x, width: w, height: h, roof, tone, at }: Look) {
  const top = -h;
  const peak = top - w * (roof === "hip" ? 0.32 : 0.5);
  const shape = roof === "gable" ? `M${-w * 0.07} ${top}L${w / 2} ${peak}L${w * 1.07} ${top}z`
    : roof === "hip" ? `M${-w * 0.07} ${top}L${w * 0.24} ${peak}H${w * 0.76}L${w * 1.07} ${top}z`
    : `M${-w * 0.05} ${top}L${w * 0.14} ${top - w * 0.3}L${w / 2} ${peak}L${w * 0.86} ${top - w * 0.3}L${w * 1.05} ${top}z`;
  const pane = w * 0.17;
  const floors = Math.max(1, Math.floor(h / (pane * 2.3)));
  return (
    <g transform={`translate(${x} 0)`}>
      <g className={`house tone-${tone}`} style={{ "--at": at } as React.CSSProperties}>
        <path className="chimney" d={`M${w * 0.7} ${peak - 4}h${w * 0.13}V${top}h${-w * 0.13}z`} />
        <g className="smoke"><circle cx={w * 0.77} cy={peak - 12} r="4" /><circle cx={w * 0.81} cy={peak - 22} r="6" /><circle cx={w * 0.76} cy={peak - 35} r="8" /></g>
        <path className="wall" d={`M0 ${top}H${w}V0H0z`} />
        <path className="roof" d={shape} />
        {Array.from({ length: floors * 3 }, (_, index) => {
          const [column, floor] = [index % 3, Math.floor(index / 3)];
          if (floor === floors - 1 && column === 1) return <path key={index} className="door" d={`M${w / 2 - pane * 0.6} 0v${-pane * 1.9}h${pane * 1.2}V0z`} />;
          return <rect key={index} className="window" style={{ "--lit": (index * 5 + at * 3) % 11 } as React.CSSProperties}
            x={w * (0.13 + column * 0.285)} y={top + pane * (0.7 + floor * 2.1)} width={pane} height={pane * 1.25} rx="1.5" />;
        })}
      </g>
    </g>
  );
}

const pine = (x: number, height: number, key: number) => (
  <path key={key} className="pine" d={`M${x} ${-height}l${height * 0.2} ${height * 0.38}h${-height * 0.09}l${height * 0.17} ${height * 0.44}h${-height * 0.23}V0h${-height * 0.1}v${-height * 0.18}h${-height * 0.23}l${height * 0.17} ${-height * 0.44}h${-height * 0.09}z`} />
);

const ROOFS = ["gable", "hip", "gable", "barn"] as const;
const STREET: Look[] = [];
for (let x = 20, at = 0; x < 1960; at++) {
  const width = 74 + ((at * 37) % 46);
  STREET.push({ x, width, height: 52 + ((at * 53) % 50), roof: ROOFS[at % 4], tone: ((at * 2) % 3 + 1) as Look["tone"], at });
  x += width + 26 + ((at * 29) % 44);
}

export function Street() {
  return (
    <svg className="street" viewBox="0 -170 1960 170" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      {STREET.map((house) => pine(house.x + house.width + 14, 46 + ((house.at * 31) % 44), house.at))}
      {STREET.map((house) => <House key={house.at} {...house} />)}
    </svg>
  );
}

/** Green hills, a white farmhouse and a red barn. */
export function Vermont() {
  return (
    <svg className="scene vermont" viewBox="0 0 560 300" preserveAspectRatio="xMidYMax slice" role="img" aria-label="A farmhouse and a red barn below the Green Mountains">
      <circle className="sun" cx="440" cy="72" r="34" />
      <path className="far" d="M0 190Q70 96 150 150T300 120T430 150T560 104V300H0z" />
      <path className="middle" d="M0 222Q110 152 230 200T430 186T560 206V300H0z" />
      <g transform="translate(0 246)">{[30, 62, 96, 500, 534].map((x, index) => pine(x, 62 + ((index * 17) % 30), index))}</g>
      <path className="near" d="M0 252Q150 222 300 240T560 232V300H0z" />
      <g className="maples">{[[150, 214, 24], [184, 224, 17], [474, 214, 21]].map(([x, y, r], index) => <g key={x} className={`maple maple-${index}`}><path d={`M${x - 2} ${y}h4v${r + 18}h-4z`} /><circle cx={x} cy={y} r={r} /></g>)}</g>
      <g transform="translate(214 258)"><House x={0} width={92} height={62} roof="gable" tone={1} at={2} /></g>
      <g transform="translate(334 254)" className="barn"><House x={0} width={104} height={56} roof="barn" tone={2} at={5} /></g>
      <path className="fence" d="M0 276H560M20 266v22M70 266v22M120 266v22M170 266v22M220 266v22M270 266v22M320 266v22M370 266v22M420 266v22M470 266v22M520 266v22" />
    </svg>
  );
}

/** Granite peaks, a lake and a house on its shore. */
export function NewHampshire() {
  return (
    <svg className="scene hampshire" viewBox="0 0 560 300" preserveAspectRatio="xMidYMax slice" role="img" aria-label="A lakeside house below the White Mountains">
      <circle className="sun" cx="118" cy="66" r="28" />
      <path className="far" d="M0 206L92 112L150 158L262 52L352 142L420 88L560 206V300H0z" />
      <path className="snow" d="M262 52L229 84L248 80L262 96L280 78L299 90zM92 112L72 133L92 128L108 134L112 128zM420 88L399 107L420 103L436 114L443 108z" />
      <path className="middle" d="M0 200Q140 172 280 194T560 184V300H0z" />
      <g transform="translate(0 214)">{[24, 58, 90, 126, 402, 440, 476, 512, 542].map((x, index) => pine(x, 54 + ((index * 23) % 34), index))}</g>
      <g transform="translate(206 218)"><House x={0} width={124} height={58} roof="hip" tone={3} at={3} /></g>
      <path className="lake" d="M0 218H560V300H0z" />
      <path className="ripples" d="M40 240h90M210 236h130M420 246h100M110 262h140M330 268h120M20 284h100M230 286h150" />
      <g className="canoe"><path d="M396 262q34 16 72 0q-6 15-36 15t-36-15z" /></g>
    </svg>
  );
}
