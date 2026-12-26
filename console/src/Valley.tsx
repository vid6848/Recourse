import { useEffect, useRef } from "react";
import moves from "./pictures/valley-moves.webp";
import valley from "./pictures/valley.webp";

const CORNERS = "attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }";

// The mask is red where there is fog and green where there is sky. Hills, trees and fields have neither, so they stay still.
// Fog cannot slide for ever without smearing, so two copies slide in turn and each fades out before it jumps back.
const DRIFT = `
precision highp float;
uniform sampler2D photo, mask;
uniform vec2 size, focus;
uniform float time;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float mist(vec2 p) { return noise(p) * 0.5 + noise(p * 2.1 + 7.0) * 0.27 + noise(p * 4.3 + 3.0) * 0.15 + noise(p * 8.7) * 0.08; }
vec3 drifted(vec2 at, vec2 by, vec3 still) {
  vec2 from = at - by;
  vec2 source = texture2D(mask, from).rg;
  return mix(still, texture2D(photo, from).rgb, smoothstep(0.15, 0.6, max(source.r, source.g * 2.0)));
}
void main() {
  float wide = size.x / size.y / 2.0; // the photo is twice as wide as it is tall
  vec2 shown = wide > 1.0 ? vec2(1.0, 1.0 / wide) : vec2(wide, 1.0);
  vec2 at = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) / size;
  at = at * shown + (1.0 - shown) * focus;
  vec3 still = texture2D(photo, at).rgb;
  vec2 moving = texture2D(mask, at).rg;
  float near = smoothstep(0.38, 1.0, at.y);
  vec2 curl = vec2(noise(at * vec2(5, 11) + time * 0.03), noise(at * vec2(6, 9) - time * 0.025 + 40.0)) - 0.5;
  vec2 flow = moving.r * (vec2(0.06 + 0.13 * near, -0.01) + curl * vec2(0.04, 0.06) * (0.4 + near)) + moving.g * vec2(0.09, 0.0);
  float turn = time / 14.0, one = fract(turn), two = fract(turn + 0.5);
  vec3 colour = mix(drifted(at, flow * (one - 0.5), still), drifted(at, flow * (two - 0.5), still), abs(2.0 * one - 1.0));
  // Banks of mist pass over, wider and faster near the viewer, with sunlight between them.
  vec2 bank = vec2(at.x * 3.2 - time * 0.055, at.y * 13.0 / (0.6 + near) + time * 0.012);
  float thick = smoothstep(0.42, 0.72, mist(bank + curl * 0.8));
  colour = mix(colour, vec3(0.93, 0.9, 0.85), moving.r * thick * 0.42);
  colour *= 1.0 - moving.r * (1.0 - thick) * 0.2 * vec3(0.7, 0.8, 1.0);
  gl_FragColor = vec4(colour, 1.0);
}`;

const picture = (src: string) => new Promise<HTMLImageElement>((done, fail) => {
  const image = new Image();
  image.onload = () => done(image);
  image.onerror = fail;
  image.src = src;
});

/** Draws the valley until the returned function is called. Does nothing if the browser has no WebGL. */
function drift(canvas: HTMLCanvasElement): () => void {
  const gl = canvas.getContext("webgl", { antialias: false });
  if (!gl) return () => {};
  const program = gl.createProgram()!;
  for (const [kind, source] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, DRIFT]] as const) {
    const shader = gl.createShader(kind)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return () => {};
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(gl.getAttribLocation(program, "at"), 2, gl.FLOAT, false, 0, 0);
  const place = (name: string) => gl.getUniformLocation(program, name);
  const [size, time] = [place("size"), place("time")];

  let [frame, last, seen, ready, stopped] = [0, 0, true, false, false];
  const draw = (now: number) => {
    frame = requestAnimationFrame(draw);
    if (now - last < 30) return; // fog this slow looks the same at half the frames
    last = now;
    const scale = Math.min(devicePixelRatio, 1.5);
    const [width, height] = [Math.round(canvas.clientWidth * scale), Math.round(canvas.clientHeight * scale)];
    if (canvas.width !== width || canvas.height !== height) {
      [canvas.width, canvas.height] = [width, height];
      gl.viewport(0, 0, width, height);
    }
    gl.uniform2f(size, width, height);
    gl.uniform1f(time, now / 1000);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    canvas.dataset.ready = "true";
  };
  const wake = () => {
    cancelAnimationFrame(frame);
    if (seen && ready && !stopped) frame = requestAnimationFrame(draw);
  };
  const watcher = new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; wake(); });
  watcher.observe(canvas);

  void Promise.all([picture(valley), picture(moves)]).then((images) => {
    if (stopped) return;
    images.forEach((image, unit) => {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
      for (const wrap of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, wrap, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    });
    gl.uniform1i(place("photo"), 0);
    gl.uniform1i(place("mask"), 1);
    gl.uniform2f(place("focus"), 0.35, 0.5); // the same as object-position in the stylesheet
    ready = true;
    wake();
  }, () => {}); // the still photograph stays

  return () => {
    stopped = true;
    cancelAnimationFrame(frame);
    watcher.disconnect();
  };
}

/** A photograph of fog in a valley, in which the fog and clouds move. */
export function Valley() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => (matchMedia("(prefers-reduced-motion: reduce)").matches ? undefined : drift(canvas.current!)), []);
  return (
    <div className="valley" aria-hidden="true">
      <img src={valley} alt="" fetchPriority="high" />
      <canvas ref={canvas} />
    </div>
  );
}
