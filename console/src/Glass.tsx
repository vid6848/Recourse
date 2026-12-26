import { type ReactNode, useEffect, useId, useRef, useState } from "react";

// Only Chromium can bend what is behind an element. Other browsers get the frosted style from the stylesheet.
const bends = "userAgentData" in navigator;

/** A picture that tells the browser which way each pixel of the pane bends: red for across, green for down. */
function lens(width: number, height: number, radius: number, bezel: number): string {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(width, height);
  const [halfWidth, halfHeight] = [width / 2, height / 2];
  const corner = Math.min(radius, halfWidth, halfHeight);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const [px, py] = [x + 0.5 - halfWidth, y + 0.5 - halfHeight];
      const qx = Math.abs(px) - (halfWidth - corner);
      const qy = Math.abs(py) - (halfHeight - corner);
      const inside = corner - Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) - Math.min(Math.max(qx, qy), 0);
      const bend = Math.max(0, 1 - inside / bezel) ** 2;
      const [nx, ny] = qx > 0 && qy > 0 ? [qx / Math.hypot(qx, qy), qy / Math.hypot(qx, qy)] : qx > qy ? [1, 0] : [0, 1];
      const at = (y * width + x) * 4;
      image.data[at] = 128 - Math.sign(px) * nx * bend * 127;
      image.data[at + 1] = 128 - Math.sign(py) * ny * bend * 127;
      image.data[at + 2] = 128;
      image.data[at + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

// Red bends least and blue most, as in a prism, so a rainbow appears along the edge.
const PRISM = [
  ["red", 0.72, "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"],
  ["green", 1, "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0"],
  ["blue", 1.28, "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0"],
] as const;

export function Glass({ as: Tag = "div", className = "", bezel = 20, strength = 54, frost = 2, children, ...rest }: {
  as?: "div" | "nav" | "section" | "aside" | "article";
  className?: string;
  bezel?: number; // width of the curved edge, in pixels
  strength?: number; // how far the edge bends the light, in pixels
  frost?: number; // blur, in pixels
  children?: ReactNode;
  "aria-label"?: string;
  id?: string;
}) {
  const id = `lens${useId().replace(/\W/g, "")}`;
  const pane = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<{ width: number; height: number; url: string } | null>(null);

  useEffect(() => {
    if (!bends) return;
    let frame = 0;
    const watcher = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const element = pane.current;
        if (!element) return;
        const [width, height] = [element.offsetWidth, element.offsetHeight];
        const corner = getComputedStyle(element).borderTopLeftRadius;
        const radius = corner.endsWith("%") ? (width * Number.parseFloat(corner)) / 100 : Number.parseFloat(corner) || 0;
        if (width && height) setMap({ width, height, url: lens(width, height, radius, bezel) });
      });
    });
    watcher.observe(pane.current!);
    return () => {
      cancelAnimationFrame(frame);
      watcher.disconnect();
    };
  }, [bezel]);

  return (
    <Tag {...rest} ref={pane as never} className={`glass ${className}`} style={map ? { backdropFilter: `url(#${id})` } : undefined}>
      {map && (
        <svg className="lens" aria-hidden="true">
          <filter id={id} x="0" y="0" width={map.width} height={map.height} filterUnits="userSpaceOnUse" colorInterpolationFilters="sRGB">
            <feImage href={map.url} x="0" y="0" width={map.width} height={map.height} result="map" />
            <feGaussianBlur in="SourceGraphic" stdDeviation={frost} result="behind" />
            {PRISM.map(([name, share]) => (
              <feDisplacementMap key={name} in="behind" in2="map" scale={strength * share} xChannelSelector="R" yChannelSelector="G" result={`${name}-bent`} />
            ))}
            {PRISM.map(([name, , only]) => <feColorMatrix key={name} in={`${name}-bent`} values={only} result={name} />)}
            <feBlend in="red" in2="green" mode="screen" result="two" />
            <feBlend in="two" in2="blue" mode="screen" />
          </filter>
        </svg>
      )}
      {children}
    </Tag>
  );
}
