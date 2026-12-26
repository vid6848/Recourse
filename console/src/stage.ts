/** Draws a crowd on a canvas and walks it from one arrangement to the next. */

export type Scene =
  | "crowd" // standing together, showing the answers the AI gave
  | "answered" // the same, without the lens
  | "sorted" // the four groups of a recall
  | "repaired" // only the wrongly denied, each getting colour back
  | "record"; // everyone in rank and file

export type Area = { x: number; y: number; width: number; height: number };
export type Label = { group: "same" | "lucky" | "unclear" | "harmed"; count: number; x: number; y: number };
export type Options = {
  area: (width: number, height: number, scene: Scene) => Area;
  onLens?: (x: number, y: number, radius: number, harmed: number) => void;
  onLabels?: (labels: Label[]) => void;
};

type Person = {
  code: string;
  shape: number;
  phase: number;
  x: number; y: number; size: number; colour: number; alpha: number;
  toX: number; toY: number; toSize: number; toColour: number; toAlpha: number;
  wait: number;
  hop: number;
};

const HUES = 60;
const SHAPES = 4;
const TALL = 96; // pixels in one drawing of a person, before the screen's own scale
const GAP = 4; // empty pixels between drawings, so that neighbours do not bleed in
const WIDE = 0.62; // width of a person, as a share of their height
const PAPER = "oklch(0.97 0.025 150)"; // inside the lens
const GREY = ["oklch(0.8 0.004 265)", "oklch(0.72 0.006 265)"];

const still = matchMedia("(prefers-reduced-motion: reduce)");
const approved = (code: string) => code === "T" || code === "U" || code === "C";

function drawPerson(context: CanvasRenderingContext2D, shape: number, body: string, head: string) {
  const [w, h] = [TALL * WIDE, TALL];
  const middle = w / 2;
  context.fillStyle = body;
  context.beginPath();
  context.roundRect(w * 0.1, h * 0.42, w * 0.8, h * 0.7, [w * 0.38, w * 0.38, 0, 0]);
  context.fill();
  if (shape === 1) { // long hair
    context.beginPath();
    context.roundRect(middle - w * 0.29, h * 0.06, w * 0.58, h * 0.42, w * 0.26);
    context.fill();
  }
  if (shape === 2) { // hair tied up
    context.beginPath();
    context.arc(middle, h * 0.065, w * 0.12, 0, 7);
    context.fill();
  }
  context.fillStyle = head;
  context.beginPath();
  context.arc(middle, h * 0.24, w * 0.24, 0, 7);
  context.fill();
  if (shape === 3) { // a cap
    context.fillStyle = body;
    context.beginPath();
    context.arc(middle, h * 0.21, w * 0.25, Math.PI, 0);
    context.rect(middle - w * 0.25, h * 0.2, w * 0.62, h * 0.035);
    context.fill();
  }
}

/** Every person the page can need, drawn once on one sheet. Row 0 is grey. */
function drawSheet(): HTMLCanvasElement {
  const sheet = document.createElement("canvas");
  sheet.width = (Math.ceil(TALL * WIDE) + GAP) * SHAPES;
  sheet.height = (TALL + GAP) * (HUES + 1);
  const context = sheet.getContext("2d")!;
  for (let row = 0; row <= HUES; row++) {
    const hue = ((row - 1) / HUES) * 330 + 15;
    const light = 0.68 + 0.13 * Math.max(0, Math.cos(((hue - 95) * Math.PI) / 110)); // yellow has to be lighter to look yellow
    const [body, head] = row ? [`oklch(${light} 0.19 ${hue})`, `oklch(${light + 0.12} 0.12 ${hue})`] : [GREY[1], GREY[0]];
    for (let shape = 0; shape < SHAPES; shape++) {
      context.save();
      context.translate(shape * (Math.ceil(TALL * WIDE) + GAP), row * (TALL + GAP));
      context.beginPath();
      context.rect(0, 0, TALL * WIDE, TALL);
      context.clip();
      drawPerson(context, shape, body, head);
      context.restore();
    }
  }
  return sheet;
}

let sheet: HTMLCanvasElement | null = null;

export class Stage {
  private people: Person[];
  private scene: Scene;
  private width = 0;
  private height = 0;
  private frame = 0;
  private last = 0;
  private seen = true;
  private pointer: { x: number; y: number } | null = null;
  private lens = { x: 0, y: 0, radius: 0 };
  private repaired = Infinity; // how many of the wrongly denied have colour again
  private context: CanvasRenderingContext2D;
  private watchers: (() => void)[] = [];

  constructor(private canvas: HTMLCanvasElement, codes: string, scene: Scene, private options: Options) {
    sheet ??= drawSheet();
    this.context = canvas.getContext("2d")!;
    this.scene = scene;
    this.people = Array.from(codes, (code, index) => ({
      code,
      shape: (index * 7919) % SHAPES,
      phase: (index * 2.399) % 6.283,
      x: 0, y: 0, size: 0, colour: 0, alpha: 1, toX: 0, toY: 0, toSize: 0, toColour: 0, toAlpha: 1, wait: 0, hop: 0,
    }));

    const resize = new ResizeObserver(() => this.measure());
    resize.observe(canvas);
    const view = new IntersectionObserver(([entry]) => {
      this.seen = entry.isIntersecting;
      this.wake();
    });
    view.observe(canvas);
    const move = (event: PointerEvent) => {
      const box = canvas.getBoundingClientRect();
      this.pointer = { x: event.clientX - box.left, y: event.clientY - box.top };
      this.wake();
    };
    const leave = () => { this.pointer = null; };
    // The canvas can lie under the page's text, so follow the pointer over the whole section.
    const section = canvas.parentElement!.parentElement ?? canvas;
    section.addEventListener("pointermove", move);
    section.addEventListener("pointerleave", leave);
    this.watchers = [
      () => resize.disconnect(),
      () => view.disconnect(),
      () => section.removeEventListener("pointermove", move),
      () => section.removeEventListener("pointerleave", leave),
    ];
  }

  stop() {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    for (const end of this.watchers) end();
  }

  show(scene: Scene) {
    if (scene === this.scene) return;
    this.scene = scene;
    this.arrange(false);
  }

  /** The same people with new results, or with some of them repaired. */
  update(codes: string, repaired: number) {
    this.repaired = repaired;
    this.people.forEach((person, index) => { person.code = codes[index]; });
    this.arrange(false);
  }

  private measure() {
    const [width, height] = [this.canvas.clientWidth, this.canvas.clientHeight];
    if (!width || !height) return;
    const first = !this.width;
    const scale = Math.min(devicePixelRatio, 2);
    [this.width, this.height] = [width, height];
    [this.canvas.width, this.canvas.height] = [width * scale, height * scale];
    this.context.setTransform(scale, 0, 0, scale, 0, 0);
    this.arrange(first);
  }

  private arrange(jump: boolean) {
    if (!this.width) return;
    const area = this.options.area(this.width, this.height, this.scene);
    const labels: Label[] = [];
    let inOrder = 0;

    if (this.scene === "crowd" || this.scene === "answered") this.stand(this.people, area);
    else if (this.scene === "record") this.rank(this.people, area);
    else if (this.scene === "repaired") {
      const harmed = this.people.filter(({ code }) => code === "H");
      this.stand(this.people.filter(({ code }) => code !== "H"), { ...area, height: area.height * 0.14 });
      this.stand(harmed, { ...area, y: area.y + area.height * 0.24, height: area.height * 0.76 });
    } else {
      const groups: [Label["group"], Person[]][] = [
        ["same", this.people.filter(({ code }) => "UuTt".includes(code))],
        ["lucky", this.people.filter(({ code }) => code === "C")],
        ["unclear", this.people.filter(({ code }) => code === "?")],
        ["harmed", this.people.filter(({ code }) => code === "H")],
      ];
      const waiting = this.people.filter(({ code }) => code === "N");
      const shown = groups.filter(([, people]) => people.length);
      const gap = 46;
      const room = area.height - gap * shown.length;
      const cell = Math.sqrt((area.width * room * 0.8) / (this.people.length * WIDE));
      let y = area.y;
      for (const [group, people] of shown) {
        labels.push({ group, count: people.length, x: area.x, y });
        const used = this.rank(people, { x: area.x, y: y + gap - 8, width: area.width, height: room }, cell);
        y += gap + used;
      }
      this.rank(waiting, { x: area.x, y: y + (shown.length ? 18 : 0), width: area.width, height: room }, cell);
    }

    for (const person of this.people) {
      const { code } = person;
      const answer = approved(code) ? 1 : 0;
      person.toAlpha = 1;
      person.wait = still.matches || jump ? 0 : (person.toX / this.width) * 0.5 + ((person.phase * 0.35) % 0.25);
      switch (this.scene) {
        case "sorted":
          person.toColour = code === "C" ? 1 : answer;
          person.toAlpha = code === "H" || code === "C" || code === "?" || code === "N" ? 1 : 0.42;
          break;
        case "repaired":
          person.toColour = code === "H" ? (inOrder++ < this.repaired ? 1 : 0) : answer;
          person.toAlpha = code === "H" ? 1 : 0.22;
          if (code === "H" && person.toColour && person.colour < 0.5 && !still.matches && !jump) {
            person.wait = Math.min(1.6, person.wait + 0.5);
            person.hop = 1;
          }
          break;
        case "record":
          person.toColour = answer || code === "H" ? 1 : 0;
          break;
        default:
          person.toColour = answer;
      }
      if (jump || still.matches) this.land(person);
      if (jump && !still.matches && this.scene === "crowd") { // on arrival they walk in from both sides
        person.x += person.toX < this.width / 2 ? -this.width * 0.3 : this.width * 0.3;
        person.alpha = 0;
        person.wait = 0.3 + Math.abs(person.toX / this.width - 0.5) + (person.phase % 0.5);
      }
    }
    this.options.onLabels?.(labels);
    this.wake();
  }

  private land(person: Person) {
    person.x = person.toX;
    person.y = person.toY;
    person.size = person.toSize;
    person.colour = person.toColour;
    person.alpha = person.toAlpha;
    person.wait = person.hop = 0;
  }

  /** Rows of people, small at the back and larger at the front, like a photograph of a crowd. */
  private stand(people: Person[], area: Area) {
    if (!people.length) return;
    const front = Math.min(Math.sqrt((area.width * area.height) / (people.length * WIDE)) * 1.65, 72, area.height * 0.5);
    const back = front * 0.46;
    const size = (row: number, rows: number) => back + (front - back) * (rows > 1 ? row / (rows - 1) : 1);
    const seats = (row: number, rows: number) => Math.max(1, Math.floor(area.width / (size(row, rows) * WIDE * 1.02)));
    let rows = 1;
    const capacity = () => Array.from({ length: rows }, (_, row) => seats(row, rows)).reduce((a, b) => a + b, 0);
    while (capacity() < people.length && rows < 120) rows++;
    const share = people.length / capacity();
    // Seat people by a scattered order, so that suppliers and answers mix as they did in life.
    const mixed = people.map((person, index) => ({ person, order: (index * 0.61803) % 1 })).sort((a, b) => a.order - b.order);
    let next = 0;
    for (let row = 0; row < rows; row++) {
      const tall = size(row, rows);
      const here = row === rows - 1 ? people.length - next : Math.round(seats(row, rows) * share);
      const step = area.width / here;
      for (let seat = 0; seat < here && next < people.length; seat++, next++) {
        const { person } = mixed[next];
        person.toSize = tall * (0.93 + ((person.phase * 10) % 1) * 0.14);
        person.toX = area.x + (seat + 0.5 + (row % 2 ? 0.22 : -0.22)) * step + Math.sin(person.phase * 9) * step * 0.12;
        person.toY = area.y + front * 0.6 + (area.height - front * 0.6) * ((row + 1) / rows) ** 1.15;
      }
    }
  }

  /** Even rows. Returns the height they take. */
  private rank(people: Person[], area: Area, cell?: number): number {
    if (!people.length) return 0;
    const tall = cell ?? Math.sqrt((area.width * area.height) / (people.length * WIDE)) * 0.97;
    const across = Math.max(1, Math.floor(area.width / (tall * WIDE)));
    people.forEach((person, index) => {
      person.toSize = tall * 0.86;
      person.toX = area.x + ((index % across) + 0.5) * (area.width / across);
      person.toY = area.y + (Math.floor(index / across) + 1) * tall;
    });
    return Math.ceil(people.length / across) * tall;
  }

  private wake() {
    if (!this.frame && this.seen && this.width) {
      this.last = performance.now();
      this.frame = requestAnimationFrame((now) => this.tick(now));
    }
  }

  private tick(now: number) {
    this.frame = 0;
    const seconds = Math.min((now - this.last) / 1000, 0.05);
    this.last = now;
    const ease = 1 - Math.exp(-seconds * 5.5);
    let moving = false;
    for (const person of this.people) {
      if (person.wait > 0) {
        person.wait -= seconds;
        moving = true;
        continue;
      }
      if (person.hop > 0) {
        person.hop = Math.max(0, person.hop - seconds * 1.9);
        moving = true;
      }
      const [dx, dy] = [person.toX - person.x, person.toY - person.y];
      if (Math.abs(dx) + Math.abs(dy) > 0.2 || Math.abs(person.toColour - person.colour) + Math.abs(person.toAlpha - person.alpha) > 0.01) moving = true;
      person.x += dx * ease;
      person.y += dy * ease;
      person.size += (person.toSize - person.size) * ease;
      person.colour += (person.toColour - person.colour) * ease;
      person.alpha += (person.toAlpha - person.alpha) * ease;
    }
    const lens = this.scene === "crowd" && this.options.onLens;
    if (lens) this.moveLens(now, seconds);
    this.draw(now, !!lens);
    if (this.seen && !still.matches && (moving || lens)) this.frame = requestAnimationFrame((next) => this.tick(next));
    else if (this.seen && moving) this.wake();
  }

  private moveLens(now: number, seconds: number) {
    const area = this.options.area(this.width, this.height, this.scene);
    const radius = Math.min(Math.max(this.width * 0.105, 74), 150);
    const inside = this.pointer && this.pointer.y > area.y - radius * 0.6;
    const turn = now / 1000;
    const to = inside
      ? { ...this.pointer! }
      : { x: this.width * (0.5 + 0.34 * Math.sin(turn * 0.31)), y: area.y + area.height * (0.52 + 0.2 * Math.sin(turn * 0.47)) };
    const ease = !this.lens.radius || still.matches ? 1 : 1 - Math.exp(-seconds * (inside ? 14 : 2.2));
    to.x = Math.min(Math.max(to.x, 90), this.width - 90); // keeps the count beside it readable
    to.y = Math.min(to.y, this.height - radius - 90); // and the lens above the caption
    this.lens.x += (to.x - this.lens.x) * ease;
    this.lens.y += (to.y - this.lens.y) * ease;
    this.lens.radius = radius;
  }

  private put(person: Person, x: number, y: number, size: number, colour: number, alpha: number) {
    const wide = Math.ceil(TALL * WIDE);
    const hue = 1 + (Math.floor((person.x / this.width) * HUES + (person.phase % 1) * 4) + HUES) % HUES;
    const draw = (row: number, opacity: number) => {
      if (opacity < 0.02) return;
      this.context.globalAlpha = opacity;
      this.context.drawImage(sheet!, person.shape * (wide + GAP), row * (TALL + GAP), wide, TALL, x - (size * WIDE) / 2, y - size, size * WIDE, size);
    };
    if (colour < 0.98) draw(0, alpha);
    draw(hue, alpha * colour);
  }

  private draw(now: number, lens: boolean) {
    const { context } = this;
    context.clearRect(0, 0, this.width, this.height);
    const ordered = this.people.toSorted((a, b) => a.y - b.y);
    const lift = (person: Person) =>
      Math.sin(Math.PI * person.hop) * person.size * 0.7 + (this.scene === "crowd" && !still.matches ? Math.sin(now / 700 + person.phase) * person.size * 0.018 : 0);
    for (const person of ordered) this.put(person, person.x, person.y - lift(person), person.size, person.colour, person.alpha);

    if (lens) {
      const { x: cx, y: cy, radius } = this.lens;
      let harmed = 0;
      context.save();
      context.globalAlpha = 1;
      context.beginPath();
      context.arc(cx, cy, radius, 0, 7);
      context.clip();
      context.fillStyle = PAPER;
      context.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);
      for (const person of ordered) {
        const [dx, dy] = [person.x - cx, person.y - person.size / 2 - cy];
        const far = Math.hypot(dx, dy) / radius;
        if (far > 1.1) continue;
        const swell = 1 + 0.75 * Math.max(0, 1 - far * far);
        const wrong = person.code === "H";
        if (wrong && far < 0.95) harmed++;
        const size = person.size * swell * 1.12;
        this.put(person, cx + dx * swell, cy + dy * swell + size / 2, size, wrong ? 1 : 0, wrong ? 1 : 0.5);
      }
      context.restore();
      this.options.onLens!(cx, cy, radius, harmed);
    }
    context.globalAlpha = 1;
  }
}
