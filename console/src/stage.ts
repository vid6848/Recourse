/** Draws a crowd on a canvas and walks it from one arrangement to the next. */

export type Scene =
  | "answered" // standing together, showing the answers the AI gave
  | "sorted" // the four groups of a recall
  | "repaired" // only the wrongly denied, each turning from harmed to repaired
  | "record"; // everyone in rank and file

export type Area = { x: number; y: number; width: number; height: number };
export type Label = { group: "same" | "lucky" | "unclear" | "harmed"; count: number; x: number; y: number };
export type Options = {
  area: (width: number, height: number, scene: Scene) => Area;
  onLabels?: (labels: Label[]) => void;
};

type Person = {
  code: string;
  phase: number;
  x: number; y: number; size: number; colour: number; alpha: number;
  toX: number; toY: number; toSize: number; toColour: number; toAlpha: number;
  wait: number;
};

const TALL = 96; // pixels in one drawing of a person, before the screen's own scale
const GAP = 4; // empty pixels between drawings, so that neighbours do not bleed in
const WIDE = 0.62; // width of a person, as a share of their height
// One row each in the sheet of drawings: refused, harmed, then three purples for approved so that a crowd is not flat.
const LIGHT = [["oklch(0.74 0.008 300)", "oklch(0.81 0.008 300)"], ["oklch(0.57 0.165 30)", "oklch(0.68 0.13 32)"], ["oklch(0.45 0.119 300)", "oklch(0.58 0.119 300)"], ["oklch(0.51 0.128 297)", "oklch(0.64 0.119 297)"], ["oklch(0.4 0.102 304)", "oklch(0.53 0.111 304)"]];
const DARK = [["oklch(0.42 0.012 300)", "oklch(0.5 0.012 300)"], ["oklch(0.64 0.165 32)", "oklch(0.74 0.13 34)"], ["oklch(0.62 0.145 298)", "oklch(0.74 0.128 298)"], ["oklch(0.68 0.145 295)", "oklch(0.79 0.119 295)"], ["oklch(0.56 0.136 302)", "oklch(0.69 0.128 302)"]];
const [REFUSED, HARMED, APPROVED] = [0, 1, 2];

const still = matchMedia("(prefers-reduced-motion: reduce)");
const approved = (code: string) => code === "T" || code === "U" || code === "C";

function drawPerson(context: CanvasRenderingContext2D, body: string, head: string) {
  const [w, h] = [TALL * WIDE, TALL];
  context.fillStyle = body;
  context.beginPath();
  context.roundRect(w * 0.1, h * 0.42, w * 0.8, h * 0.7, [w * 0.38, w * 0.38, 0, 0]);
  context.fill();
  context.fillStyle = head;
  context.beginPath();
  context.arc(w / 2, h * 0.24, w * 0.21, 0, 7);
  context.fill();
}

/** Each colour of person, drawn once on one sheet. */
function drawSheet(colours: string[][]): HTMLCanvasElement {
  const sheet = document.createElement("canvas");
  sheet.width = Math.ceil(TALL * WIDE);
  sheet.height = (TALL + GAP) * colours.length;
  const context = sheet.getContext("2d")!;
  colours.forEach(([body, head], row) => {
    context.save();
    context.translate(0, row * (TALL + GAP));
    context.beginPath();
    context.rect(0, 0, TALL * WIDE, TALL);
    context.clip();
    drawPerson(context, body, head);
    context.restore();
  });
  return sheet;
}

let sheets: { light: HTMLCanvasElement; dark: HTMLCanvasElement } | null = null;

export class Stage {
  private people: Person[];
  private scene: Scene;
  private width = 0;
  private height = 0;
  private frame = 0;
  private last = 0;
  private seen = true;
  private repaired = Infinity; // how many of the wrongly denied are repaired
  private context: CanvasRenderingContext2D;
  private watchers: (() => void)[] = [];

  constructor(private canvas: HTMLCanvasElement, codes: string, scene: Scene, private options: Options) {
    sheets ??= { light: drawSheet(LIGHT), dark: drawSheet(DARK) };
    this.context = canvas.getContext("2d")!;
    this.scene = scene;
    this.people = Array.from(codes, (code, index) => ({
      code,
      phase: (index * 2.399) % 6.283,
      x: 0, y: 0, size: 0, colour: 0, alpha: 1, toX: 0, toY: 0, toSize: 0, toColour: 0, toAlpha: 1, wait: 0,
    }));

    const resize = new ResizeObserver(() => this.measure());
    resize.observe(canvas);
    const view = new IntersectionObserver(([entry]) => {
      this.seen = entry.isIntersecting;
      this.wake();
    });
    view.observe(canvas);
    const theme = new MutationObserver(() => this.wake());
    theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    this.watchers = [
      () => theme.disconnect(),
      () => resize.disconnect(),
      () => view.disconnect(),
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

    if (this.scene === "answered") this.stand(this.people, area);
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
          break;
        case "record":
          person.toColour = answer || code === "H" ? 1 : 0;
          break;
        default:
          person.toColour = answer;
      }
      if (jump || still.matches) this.land(person);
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
    person.wait = 0;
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
      const [dx, dy] = [person.toX - person.x, person.toY - person.y];
      if (Math.abs(dx) + Math.abs(dy) > 0.2 || Math.abs(person.toColour - person.colour) + Math.abs(person.toAlpha - person.alpha) > 0.01) moving = true;
      person.x += dx * ease;
      person.y += dy * ease;
      person.size += (person.toSize - person.size) * ease;
      person.colour += (person.toColour - person.colour) * ease;
      person.alpha += (person.toAlpha - person.alpha) * ease;
    }
    this.draw();
    if (moving) this.wake();
  }

  private draw() {
    const { context } = this;
    const wide = Math.ceil(TALL * WIDE);
    const recalled = this.scene === "sorted" || this.scene === "repaired";
    const sheet = sheets![document.documentElement.dataset.theme === "dark" ? "dark" : "light"];
    context.clearRect(0, 0, this.width, this.height);
    for (const { code, phase, x, y, size, colour, alpha } of this.people.toSorted((a, b) => a.y - b.y)) {
      const put = (row: number, opacity: number) => {
        if (opacity < 0.02) return;
        context.globalAlpha = opacity;
        context.drawImage(sheet, 0, row * (TALL + GAP), wide, TALL, x - (size * WIDE) / 2, y - size, size * WIDE, size);
      };
      if (colour < 0.98) put(recalled && code === "H" ? HARMED : REFUSED, alpha);
      put(APPROVED + (Math.floor(phase * 10) % 3), alpha * colour);
    }
    context.globalAlpha = 1;
  }
}
