import { type ReactNode, useEffect, useId, useRef, useState } from "react";

const BEZEL = 18; // width of the curved edge, in pixels
const STRENGTH = 46; // how far the edge bends the light, in pixels

// Only Chromium can bend what is behind an element. Other browsers get the frosted style from the stylesheet.
const bends = "userAgentData" in navigator;

/** A picture that tells the browser which way each pixel of the pane bends: red for across, green for down. */
function lens(width: number, height: number, radius: number): string {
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
      const bend = Math.max(0, 1 - inside / BEZEL) ** 2;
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

export function Glass({ as: Tag = "div", className = "", children, ...rest }: {
  as?: "div" | "nav" | "section" | "aside";
  className?: string;
  children: ReactNode;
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
        const radius = Number.parseFloat(getComputedStyle(element).borderTopLeftRadius) || 0;
        if (width && height) setMap({ width, height, url: lens(width, height, radius) });
      });
    });
    watcher.observe(pane.current!);
    return () => {
      cancelAnimationFrame(frame);
      watcher.disconnect();
    };
  }, []);

  return (
    <Tag
      {...rest}
      ref={pane as never}
      className={`glass ${className}`}
      style={map ? { backdropFilter: `url(#${id}) blur(3px) saturate(1.35)` } : undefined}
    >
      {map && (
        <svg className="lens" aria-hidden="true">
          <filter id={id} x="0" y="0" width={map.width} height={map.height} filterUnits="userSpaceOnUse" colorInterpolationFilters="sRGB">
            <feImage href={map.url} x="0" y="0" width={map.width} height={map.height} result="map" />
            <feDisplacementMap in="SourceGraphic" in2="map" scale={STRENGTH} xChannelSelector="R" yChannelSelector="G" />
          </filter>
        </svg>
      )}
      {children}
    </Tag>
  );
}
