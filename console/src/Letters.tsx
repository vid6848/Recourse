import { useEffect, useRef, useState } from "react";
import still from "./pictures/letters.webp";

/** The letters of letters.ts, or a still of them if they cannot be drawn or motion is unwelcome. */
export function Letters() {
  const holder = useRef<HTMLDivElement>(null);
  const [isStill, setIsStill] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    if (isStill) return;
    const canvas = document.createElement("canvas"); // a new one each time, because a canvas cannot be used again once let go
    let [stopped, stop] = [false, () => {}];
    void Promise.all([import("./letters.ts"), document.fonts.load('700 60px "Special Gothic Variable"')])
      .then(([{ moveLetters }]) => {
        if (stopped) return;
        holder.current!.append(canvas);
        stop = moveLetters(canvas, () => { canvas.dataset.ready = "true"; });
      })
      .catch(() => { if (!stopped) setIsStill(true); });
    return () => {
      stopped = true;
      stop();
      canvas.remove();
    };
  }, [isStill]);
  return <div className="letters" ref={holder} aria-hidden="true">{isStill && <img src={still} alt="" />}</div>;
}
