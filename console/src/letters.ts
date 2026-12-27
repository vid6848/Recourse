import {
  ACESFilmicToneMapping, AmbientLight, CanvasTexture, Color, DirectionalLight, Fog, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, PCFShadowMap,
  PerspectiveCamera, PlaneGeometry, RepeatWrapping, Scene, SpotLight, SRGBColorSpace, WebGLRenderer,
} from "three";

/**
 * Decision letters on a moving line. Each passes under a gold line, where it is checked again. A letter refused by
 * mistake lifts, turns over and comes down recalled. Where a letter is decides how it lies, so nothing has to be remembered.
 */

const KINDS = ["Loan application", "Benefit claim", "Job application", "Care assessment", "Exam result", "Credit limit"];
const INK = "#2b2633";
const STAMPS = { Approved: "#5b3a91", Refused: "#b3261a", Recalled: "#b07a16" };
type Stamp = keyof typeof STAMPS;

const [COLUMNS, ROWS, ACROSS, DOWN] = [13, 7, 2.75, 3.65]; // letters are 2.1 by 2.97, like A4
const LENGTH = COLUMNS * ACROSS;
const SPEED = 0.5; // units a second
const LINE = 0.9; // where the check happens
const TURN = 2.3; // how far a letter travels while it turns over

const random = (seed: number) => {
  const value = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
  return value - Math.floor(value);
};
const smooth = (value: number) => {
  const at = Math.min(Math.max(value, 0), 1);
  return at * at * (3 - 2 * at);
};

function canvas(width: number, height: number) {
  const element = document.createElement("canvas");
  [element.width, element.height] = [width, height];
  return [element, element.getContext("2d")!] as const;
}

/** Fine speckle, for paper fibres and the grain of the desk. */
function speckle(context: CanvasRenderingContext2D, width: number, height: number, strength: number) {
  const image = context.getImageData(0, 0, width, height);
  for (let at = 0; at < image.data.length; at += 4) {
    const change = (Math.random() - 0.5) * strength;
    for (let channel = 0; channel < 3; channel++) image.data[at + channel] += change;
  }
  context.putImageData(image, 0, 0);
}

/** The page is seen at a slant, which makes lettering look wide, so it is drawn narrow. */
function write(context: CanvasRenderingContext2D, text: string, x: number, y: number) {
  context.save();
  context.translate(x, y);
  context.scale(0.8, 1.12);
  context.fillText(text, 0, 0);
  context.restore();
}

function letter(kind: string, stamp: Stamp, seed: number) {
  const [width, height] = [724, 1024];
  const [element, context] = canvas(width, height);
  context.fillStyle = "#f3f0e8";
  context.fillRect(0, 0, width, height);
  for (const [fold, dark] of [[342, 0.07], [683, 0.06]]) { // folded in three to fit an envelope
    const shade = context.createLinearGradient(0, fold - 26, 0, fold + 26);
    shade.addColorStop(0, "rgba(0,0,0,0)");
    shade.addColorStop(0.49, `rgba(0,0,0,${dark})`);
    shade.addColorStop(0.51, "rgba(255,255,255,0.5)");
    shade.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = shade;
    context.fillRect(0, fold - 26, width, 52);
  }
  const font = '"Special Gothic Variable", sans-serif';
  context.fillStyle = INK;
  context.fillRect(70, 74, 46, 46);
  context.font = `600 25px ${font}`;
  write(context, "Decision letter", 134, 107);
  context.font = `700 68px ${font}`;
  write(context, kind, 70, 232);
  context.globalAlpha = 0.42;
  for (let line = 0; line < 13; line++) {
    if (line === 4 || line === 9) continue;
    const wide = line === 3 || line === 8 || line === 12 ? 0.3 + random(seed + line) * 0.35 : 0.9 + random(seed + line) * 0.1;
    context.fillRect(70, 300 + line * 32, (width - 140) * wide, 9);
  }
  context.globalAlpha = 1;

  // The stamp, pressed a little unevenly.
  context.save();
  context.translate(width / 2 + 40, 850);
  context.rotate(-0.1 + (random(seed + 50) - 0.5) * 0.1);
  context.font = `800 104px ${font}`;
  const wide = context.measureText(stamp).width * 0.8 + 70;
  context.strokeStyle = context.fillStyle = STAMPS[stamp];
  context.globalAlpha = 0.9;
  context.lineWidth = 11;
  context.beginPath();
  context.roundRect(-wide / 2, -78, wide, 144, 16);
  context.stroke();
  context.textAlign = "center";
  write(context, stamp, 0, 32);
  context.restore();
  speckle(context, width, height, 13);
  return element;
}

function desk() {
  const [element, context] = canvas(512, 512);
  context.fillStyle = "#2c1a4a";
  context.fillRect(0, 0, 512, 512);
  speckle(context, 512, 512, 22);
  return element;
}

function glow() {
  const [element, context] = canvas(256, 4);
  const across = context.createLinearGradient(0, 0, 256, 0);
  for (const [at, strength] of [[0, 0], [0.36, 0.1], [0.485, 0.5], [0.5, 1], [0.515, 0.5], [0.64, 0.1], [1, 0]]) across.addColorStop(at, `rgba(255,205,115,${strength})`);
  context.fillStyle = across;
  context.fillRect(0, 0, 256, 4);
  return element;
}

/** Runs until the returned function is called. Throws if the browser has no WebGL. */
export function moveLetters(target: HTMLCanvasElement, ready: () => void): () => void {
  const renderer = new WebGLRenderer({ canvas: target, antialias: true });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  const scene = new Scene();
  const dark = new Color("#170d2b");
  scene.background = dark;
  scene.fog = new Fog(dark, 13, 27);
  const camera = new PerspectiveCamera(34, 1, 0.1, 60);

  const picture = (element: HTMLCanvasElement) => {
    const texture = new CanvasTexture(element);
    texture.colorSpace = SRGBColorSpace;
    texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
    return texture;
  };

  const wood = picture(desk());
  wood.wrapS = wood.wrapT = RepeatWrapping;
  wood.repeat.set(14, 10);
  const floor = new Mesh(new PlaneGeometry(80, 60), new MeshStandardMaterial({ map: wood, roughness: 0.78 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  // Paper is never flat: the two folds and the corners rise a little.
  const sheet = new PlaneGeometry(2.1, 2.97, 10, 18);
  const points = sheet.attributes.position;
  for (let at = 0; at < points.count; at++) {
    const [x, y] = [points.getX(at) / 1.05, points.getY(at) / 1.485];
    points.setZ(at, 0.035 * Math.abs(Math.sin(y * 1.5 * Math.PI)) * Math.abs(y) + 0.035 * x * x * y * y);
  }
  sheet.computeVertexNormals();
  const back = sheet.clone().rotateY(Math.PI);
  const paper = (kind: string, stamp: Stamp, seed: number) => new MeshStandardMaterial({ map: picture(letter(kind, stamp, seed)), roughness: 0.86 });
  const papers = KINDS.map((kind, at) => ({
    Approved: paper(kind, "Approved", at * 10), Refused: paper(kind, "Refused", at * 10 + 3), Recalled: paper(kind, "Recalled", at * 10 + 6),
  }));

  const letters = Array.from({ length: COLUMNS * ROWS }, (_, at) => {
    const [column, row] = [at % COLUMNS, Math.floor(at / COLUMNS)];
    const turn = (column + row * 2) % 5; // two in five, close to the demo's 409 of 1,053
    const wrong = turn === 0 || turn === 2;
    const kind = papers[Math.floor(random(at + 200) * KINDS.length)];
    const group = new Group();
    const front = new Mesh(sheet, wrong || (turn === 3 && random(at + 1) < 0.4) ? kind.Refused : kind.Approved);
    front.castShadow = front.receiveShadow = true;
    group.add(front);
    if (wrong) {
      const other = new Mesh(back, kind.Recalled);
      other.position.z = -0.004;
      other.castShadow = other.receiveShadow = true;
      group.add(other);
    }
    scene.add(group);
    return {
      group, wrong,
      start: column * ACROSS + (row % 2) * ACROSS * 0.45 + (random(at + 400) - 0.5) * 0.35,
      z: (row - ROWS + 2.1) * DOWN + (random(at + 600) - 0.5) * 0.3,
      tilt: (random(at + 800) - 0.5) * 0.16,
      height: 0.02 + random(at + 900) * 0.012,
    };
  });

  const line = new Mesh(new PlaneGeometry(3.6, 46), new MeshBasicMaterial({ map: picture(glow()), transparent: true, depthWrite: false, fog: false }));
  line.rotation.x = -Math.PI / 2;
  line.position.set(LINE, 0.13, -8);
  scene.add(line);

  scene.add(new AmbientLight("#ddd3ee", 0.75));
  const lamp = new DirectionalLight("#fff0d6", 2.5);
  lamp.position.set(-7, 11, -5);
  lamp.castShadow = true;
  lamp.shadow.mapSize.set(2048, 2048);
  Object.assign(lamp.shadow.camera, { left: -14, right: 14, top: 14, bottom: -14, near: 1, far: 34 });
  lamp.shadow.radius = 5;
  lamp.shadow.bias = -0.0006;
  lamp.shadow.normalBias = 0.02;
  scene.add(lamp);
  const beam = new SpotLight("#ffc766", 160, 0, 0.42, 0.9, 1.6);
  beam.position.set(LINE + 0.6, 9, 3);
  beam.target.position.set(LINE + 1.4, 0, -1.5);
  scene.add(beam, beam.target);

  let [frame, last, seen, first] = [0, 0, true, true];
  const measure = () => {
    const [width, height] = [target.clientWidth, target.clientHeight];
    if (!width || !height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    renderer.setSize(width, height, false);
    const tall = width < height;
    camera.aspect = width / height;
    camera.position.set(tall ? 2.2 : 0.2, tall ? 12.5 : 7.6, tall ? 9.5 : 8.4);
    camera.lookAt(tall ? 2.2 : -0.1, 0, tall ? 2.4 : -1.7);
    camera.updateProjectionMatrix();
  };
  const place = (seconds: number) => {
    for (const { group, wrong, start, z, tilt, height } of letters) {
      const x = ((start + seconds * SPEED) % LENGTH) - LENGTH / 2;
      const turned = wrong ? smooth((x - LINE) / TURN) : 0;
      const up = Math.sin(Math.PI * turned);
      group.position.set(x, height + up * 1.75, z + up * 0.25);
      group.rotation.set(-Math.PI / 2 + up * 0.35, turned * Math.PI, tilt * (1 - up), "XYZ");
    }
  };
  const draw = (now: number) => {
    frame = requestAnimationFrame(draw);
    if (now - last < 15) return;
    last = now;
    place(now / 1000 + 9);
    renderer.render(scene, camera);
    if (first) ready();
    first = false;
  };
  const wake = () => {
    cancelAnimationFrame(frame);
    if (seen) frame = requestAnimationFrame(draw);
  };
  const size = new ResizeObserver(measure);
  size.observe(target);
  const view = new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; wake(); });
  view.observe(target);
  measure();

  return () => {
    seen = false;
    cancelAnimationFrame(frame);
    size.disconnect();
    view.disconnect();
    renderer.dispose();
    renderer.forceContextLoss();
  };
}
