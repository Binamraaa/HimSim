// HimSim 3D glacier: a friendly "diorama" of the glacier, drawn with three.js from the model's numbers.
//
// The server (or Pyodide) sends viz.glacier_scene(): the mountain's heights, the ice thickness in each saved year, the
// ice volume and the snowline. Everything you see comes from those numbers; only the look is stylised (soft colours,
// a floating block of mountain, glossy ice) so it reads at a glance for students. Between saved years the ice is
// blended smoothly, so Play shows a gentle melt rather than jumps.
//
// window.HimSim3D.mount(element, scene) draws it and returns { destroy() }. The element fires "himsim3d:frame" while
// playing (detail: { index, year }), which the guide's "watch the history" mission listens for.

import * as THREE from "./vendor/three.min.js";

const VE = 1.6; // vertical exaggeration: mountains read better a little taller
const WORLD = 10; // the block is about this many world units across
const SEG_MS = 700; // time between two saved years while playing
const COLOURS = {
  snow: "#f8fbff",
  iceThin: "#eaf7ff",
  iceThick: "#3d9ad8",
  outline: "#ff7a59",
  sideTop: "#a2825f",
  sideBottom: "#6a5340",
};

const css = `
.g3d{position:relative;width:100%;height:100%;min-height:inherit;border-radius:14px;overflow:hidden;
  background:linear-gradient(180deg,#9fd2fb 0%,#cfeaff 45%,#eef7ff 100%);font-family:inherit;color:#1e2a38;
  touch-action:pan-y;user-select:none;-webkit-user-select:none}
.g3d canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;outline:none;cursor:grab}
.g3d canvas:active{cursor:grabbing}
.g3d-chip{background:rgba(255,255,255,.86);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);
  border-radius:12px;box-shadow:0 2px 10px rgba(30,42,56,.12)}
.g3d-year{position:absolute;left:12px;top:12px;padding:8px 14px 10px;min-width:150px;pointer-events:none}
.g3d-yr{display:block;font-size:30px;font-weight:800;line-height:1.05;letter-spacing:-.5px;color:#1f5fa8;
  font-variant-numeric:tabular-nums}
.g3d-sub{display:block;font-size:13px;color:#4a5868;margin-top:2px;font-variant-numeric:tabular-nums}
.g3d-meter{height:7px;border-radius:7px;background:#dbe7f3;margin-top:7px;overflow:hidden}
.g3d-fill{height:100%;border-radius:7px;background:linear-gradient(90deg,#7cc4f2,#2f86cc);width:100%;
  transition:width .12s linear}
.g3d-cams{position:absolute;right:12px;top:12px;display:flex;gap:4px;padding:4px;align-items:center}
.g3d-cams button{border:0;background:transparent;font:600 13px/1 inherit;font-family:inherit;color:#1e2a38;
  padding:8px 10px;border-radius:9px;cursor:pointer}
.g3d-cams button[aria-pressed=true]{background:#1f5fa8;color:#fff}
.g3d-compass{width:30px;height:30px;border-radius:50%;background:#fff;display:grid;place-items:center;margin-left:2px;
  box-shadow:inset 0 0 0 1.5px #dbe4ee}
.g3d-compass span{display:block;font:800 11px/1 inherit;font-family:inherit;color:#e05a3a;transform-origin:50% 50%}
.g3d-legend{position:absolute;right:12px;bottom:70px;padding:8px 12px;font-size:12px;display:grid;gap:4px;
  pointer-events:none}
.g3d-legend i{display:inline-block;width:12px;height:12px;border-radius:4px;margin-right:7px;vertical-align:-2px}
.g3d-bar{position:absolute;left:12px;right:12px;bottom:12px;display:flex;align-items:center;gap:10px;padding:8px 14px 8px 8px}
.g3d-play{flex:none;width:42px;height:42px;border-radius:50%;border:0;background:#1f5fa8;color:#fff;cursor:pointer;
  display:grid;place-items:center;box-shadow:0 3px 10px rgba(31,95,168,.35)}
.g3d-play svg{width:16px;height:16px;fill:currentColor}
.g3d-play:focus-visible,.g3d-cams button:focus-visible,.g3d-range:focus-visible{outline:3px solid #e07a3f;outline-offset:2px}
.g3d-track{flex:1;display:grid;gap:2px}
.g3d-range{width:100%;accent-color:#1f5fa8;margin:0;height:22px;cursor:pointer}
.g3d-ends{display:flex;justify-content:space-between;font-size:11px;color:#4a5868;font-variant-numeric:tabular-nums}
.g3d-tip{position:absolute;padding:7px 11px;font-size:13px;line-height:1.35;pointer-events:none;white-space:nowrap;
  transform:translate(-50%,calc(-100% - 14px))}
.g3d-tip b{color:#1f5fa8}
.g3d-hint{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);padding:8px 14px;font-size:13px;
  pointer-events:none;transition:opacity .6s}
.g3d-credit{position:absolute;left:14px;bottom:72px;font-size:10px;color:rgba(30,42,56,.7);pointer-events:none}
.g3d-fallback{padding:40px 20px;text-align:center;color:#4a5868}
@media (max-width:640px){
  .g3d-yr{font-size:24px}.g3d-year{min-width:120px;padding:6px 11px 8px}
  .g3d-cams{top:auto;bottom:70px;left:12px;right:auto}.g3d-cams button{padding:7px 8px;font-size:12px}
  .g3d-legend{display:none}.g3d-credit{left:auto;right:14px}
}`;

function addStyles() {
  if (document.getElementById("g3d-styles")) return;
  const s = document.createElement("style");
  s.id = "g3d-styles";
  s.textContent = css;
  document.head.appendChild(s);
}

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const fmt = (n) => Math.round(n).toLocaleString("en");

function ramp(stops) {
  const cs = stops.map(([p, c]) => [p, new THREE.Color(c)]);
  return (t, out) => {
    t = clamp(t, 0, 1);
    for (let i = 1; i < cs.length; i++) {
      if (t <= cs[i][0]) {
        const [p0, c0] = cs[i - 1], [p1, c1] = cs[i];
        return out.copy(c0).lerp(c1, (t - p0) / (p1 - p0 || 1));
      }
    }
    return out.copy(cs[cs.length - 1][1]);
  };
}

// Catmull-Rom sample of a coarse grid at fractional (x, y): smooth hills instead of square blocks
function cubic(p0, p1, p2, p3, t) {
  return p1 + 0.5 * t * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0)));
}
function sampler(nx, ny) {
  return (src, x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), tx = x - xi, ty = y - yi;
    const at = (i, j) => src[clamp(j, 0, ny - 1) * nx + clamp(i, 0, nx - 1)];
    const row = (j) => cubic(at(xi - 1, j), at(xi, j), at(xi + 1, j), at(xi + 2, j), tx);
    return cubic(row(yi - 1), row(yi), row(yi + 1), row(yi + 2), ty);
  };
}

function mount(el, scene) {
  addStyles();
  el.querySelector(".skeleton")?.remove();
  el.innerHTML = "";
  const root = document.createElement("div");
  root.className = "g3d";
  el.appendChild(root);

  const probe = document.createElement("canvas");
  if (!(probe.getContext("webgl2") || probe.getContext("webgl"))) {
    root.innerHTML = `<p class="g3d-fallback">This browser can't show the 3D view. The other charts still work.</p>`;
    return { destroy() { el.innerHTML = ""; } };
  }

  // ---------------------------------------------------------------- data, upsampled for smooth shapes
  const { nx, ny, dx, z0 } = scene;
  const years = scene.labels.map(Number);
  const nF = years.length;
  const minIce = scene.min_ice || 1;
  const f = clamp(Math.round(150 / Math.max(nx - 1, ny - 1, 1)), 1, 4);
  const NX = (nx - 1) * f + 1, NY = (ny - 1) * f + 1, N = NX * NY;
  const sample = sampler(nx, ny);
  const bedC = Float32Array.from(scene.bed);
  const iceC = scene.ice.map((vals) => { const a = new Float32Array(nx * ny); scene.cells.forEach((c, k) => { a[c] = vals[k]; }); return a; });
  const everC = new Float32Array(nx * ny); scene.cells.forEach((c) => { everC[c] = 1; });

  const span = Math.max(nx - 1, ny - 1) * dx;
  const k = WORLD / span; // world units per metre
  const elev = new Float32Array(N); // m above z0, fine grid
  const px = new Float32Array(N), pz = new Float32Array(N);
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) {
    const n = j * NX + i;
    elev[n] = sample(bedC, i / f, j / f);
    px[n] = (i / f * dx - (nx - 1) * dx / 2) * k;
    pz[n] = (j / f * dx - (ny - 1) * dx / 2) * k; // +z = south (row 0 is the northern edge)
  }
  let eMin = Infinity, eMax = -Infinity;
  for (const e of elev) { eMin = Math.min(eMin, e); eMax = Math.max(eMax, e); }
  const yOf = (e) => (e - eMin) * k * VE;
  const slope = new Float32Array(N); // degrees
  const fdx = dx / f;
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) {
    const n = j * NX + i;
    const gx = (elev[j * NX + Math.min(i + 1, NX - 1)] - elev[j * NX + Math.max(i - 1, 0)]) / (fdx * (Math.min(i + 1, NX - 1) - Math.max(i - 1, 0)));
    const gy = (elev[Math.min(j + 1, NY - 1) * NX + i] - elev[Math.max(j - 1, 0) * NX + i]) / (fdx * (Math.min(j + 1, NY - 1) - Math.max(j - 1, 0)));
    slope[n] = Math.atan(Math.hypot(gx, gy)) * 180 / Math.PI;
  }
  const jitter = new Float32Array(N).map((_, n) => {
    const s = Math.sin((n % NX) * 12.9898 + Math.floor(n / NX) * 78.233) * 43758.5453;
    return (s - Math.floor(s) - 0.5) * 60; // +-30 m: an uneven, natural snow edge
  });
  const ever = new Uint8Array(N);
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) if (sample(everC, i / f, j / f) > 0.02) ever[j * NX + i] = 1;
  const fine = (src, out) => { for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) out[j * NX + i] = Math.max(0, sample(src, i / f, j / f)); return out; };
  const ice0 = fine(iceC[0], new Float32Array(N));

  // ---------------------------------------------------------------- three.js scene
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  root.appendChild(renderer.domElement);
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", `3D view of ${scene.name || "the glacier"} from ${years[0]} to ${years[nF - 1]}. `
    + `Ice volume falls from ${fmt(scene.volume_million_m3[0])} to ${fmt(scene.volume_million_m3[nF - 1])} million cubic metres.`);

  const world = new THREE.Scene();
  world.fog = new THREE.Fog(0xe6f3ff, 22, 48);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 200);
  world.add(new THREE.HemisphereLight(0xe3f2ff, 0xb39a7c, 1.25));
  const sun = new THREE.DirectionalLight(0xfff3df, 2.3);
  sun.position.set(7, 9, 6); // from the south-east, like a Himalayan morning
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8, near: 1, far: 40 });
  sun.shadow.bias = -0.0008;
  sun.shadow.normalBias = 0.02;
  world.add(sun);

  const grid = () => {
    const idx = [];
    for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
      const a = j * NX + i, b = a + 1, c = a + NX, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
    return idx;
  };

  // Mountain: the ground is a picture laid over the 3D shape. Where a satellite picture of the place is saved
  // (web/static/ground/, made by scripts/fetch_ground_colours.py) its true colours are used; otherwise natural colours
  // for the region by height and slope (core.GLACIERS ground). Snow is added above the model's snowline either way,
  // so it climbs the mountain as the climate warms.
  const snowCol = new THREE.Color(COLOURS.snow), tmp = new THREE.Color();
  const terrainPos = new Float32Array(N * 3), terrainUV = new Float32Array(N * 2);
  for (let n = 0; n < N; n++) {
    terrainPos[3 * n] = px[n]; terrainPos[3 * n + 1] = yOf(elev[n]); terrainPos[3 * n + 2] = pz[n];
    terrainUV[2 * n] = (n % NX) / (NX - 1); terrainUV[2 * n + 1] = 1 - Math.floor(n / NX) / (NY - 1);
  }
  const terrainGeo = new THREE.BufferGeometry();
  terrainGeo.setAttribute("position", new THREE.BufferAttribute(terrainPos, 3));
  terrainGeo.setAttribute("uv", new THREE.BufferAttribute(terrainUV, 2));
  terrainGeo.setIndex(grid());
  terrainGeo.computeVertexNormals();

  const TW = clamp((NX - 1) * 4 + 1, 256, 1024), TH = Math.max(2, Math.round(TW * (NY - 1) / (NX - 1)));
  const groundCanvas = document.createElement("canvas");
  groundCanvas.width = TW; groundCanvas.height = TH;
  const gctx = groundCanvas.getContext("2d", { willReadFrequently: true });
  const out = gctx.createImageData(TW, TH);
  const groundTex = new THREE.CanvasTexture(groundCanvas);
  groundTex.colorSpace = THREE.SRGBColorSpace;
  groundTex.anisotropy = 4;
  const terrain = new THREE.Mesh(terrainGeo, new THREE.MeshStandardMaterial({ map: groundTex, roughness: 0.97 }));
  terrain.castShadow = terrain.receiveShadow = true;
  world.add(terrain);

  // height (m above z0), slope and a little noise for every pixel of the ground picture
  const pxElev = new Float32Array(TW * TH), pxSlope = new Float32Array(TW * TH), pxNoise = new Float32Array(TW * TH);
  {
    const sx = (nx - 1) / (TW - 1), sy = (ny - 1) / (TH - 1), mpp = sx * dx; // metres per pixel
    for (let y = 0; y < TH; y++) for (let x = 0; x < TW; x++) pxElev[y * TW + x] = sample(bedC, x * sx, y * sy);
    for (let y = 0; y < TH; y++) for (let x = 0; x < TW; x++) {
      const p = y * TW + x;
      const gx = (pxElev[y * TW + Math.min(x + 1, TW - 1)] - pxElev[y * TW + Math.max(x - 1, 0)]) / (2 * mpp);
      const gy = (pxElev[Math.min(y + 1, TH - 1) * TW + x] - pxElev[Math.max(y - 1, 0) * TW + x]) / (2 * mpp);
      pxSlope[p] = Math.atan(Math.hypot(gx, gy)) * 180 / Math.PI;
      const h = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453;
      pxNoise[p] = (h - Math.floor(h) - 0.5) * 60; // +-30 m: an uneven, natural snow edge
    }
  }
  const ground = new Uint8ClampedArray(TW * TH * 3); // snow-free ground colours
  function naturalGround() {
    const g = scene.ground || {};
    const rock = ramp(g.rock || [[0, "#9a9083"], [1, "#77716b"]]), meadow = g.meadow ? new THREE.Color(g.meadow) : null;
    const meadowTop = g.meadow_below_m != null ? g.meadow_below_m - z0 : -Infinity;
    for (let p = 0; p < TW * TH; p++) {
      rock((pxElev[p] - eMin) / (eMax - eMin || 1), tmp);
      if (meadow) tmp.lerp(meadow, (1 - smooth(meadowTop - 150, meadowTop + 150, pxElev[p] + pxNoise[p] * 2)) * (1 - smooth(25, 40, pxSlope[p])));
      tmp.multiplyScalar(1 - 0.18 * smooth(30, 55, pxSlope[p]) + pxNoise[p] / 1500); // darker cliffs, a little grain
      tmp.convertLinearToSRGB();
      ground[3 * p] = tmp.r * 255; ground[3 * p + 1] = tmp.g * 255; ground[3 * p + 2] = tmp.b * 255;
    }
  }
  naturalGround();
  let credit = "";
  const snowRGB = snowCol.clone().convertLinearToSRGB();
  let lastSnow = null;
  function paintTerrain(snowline, force) {
    if (!force && lastSnow !== null && Math.abs(snowline - lastSnow) < 3) return;
    lastSnow = snowline;
    const sl = snowline - z0, d = out.data;
    for (let p = 0; p < TW * TH; p++) {
      const a = smooth(sl - 40, sl + 40, pxElev[p] + pxNoise[p]) * (1 - smooth(36, 48, pxSlope[p]));
      d[4 * p] = ground[3 * p] + (snowRGB.r * 255 - ground[3 * p]) * a;
      d[4 * p + 1] = ground[3 * p + 1] + (snowRGB.g * 255 - ground[3 * p + 1]) * a;
      d[4 * p + 2] = ground[3 * p + 2] + (snowRGB.b * 255 - ground[3 * p + 2]) * a;
      d[4 * p + 3] = 255;
    }
    gctx.putImageData(out, 0, 0);
    groundTex.needsUpdate = true;
  }

  // a saved satellite picture of the whole model grid, if there is one for this glacier
  async function satelliteGround() {
    if (!scene.slug || !scene.crop) return;
    const base = new URL("ground/", import.meta.url);
    const list = await fetch(new URL("index.json", base)).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
    const entry = list[scene.slug];
    if (!entry || !alive) return;
    const img = new Image();
    img.src = new URL(entry.image, base).href;
    await img.decode();
    if (!alive) return;
    const { row0, col0, step, grid_nx: gnx, grid_ny: gny } = scene.crop;
    const kx = img.naturalWidth / gnx, ky = img.naturalHeight / gny; // picture pixels per model cell
    const c = document.createElement("canvas"); c.width = TW; c.height = TH;
    const x = c.getContext("2d", { willReadFrequently: true });
    x.drawImage(img, (col0 + 0.5) * kx, (row0 + 0.5) * ky, (nx - 1) * step * kx, (ny - 1) * step * ky, 0, 0, TW, TH);
    const px4 = x.getImageData(0, 0, TW, TH).data;
    for (let p = 0; p < TW * TH; p++) { ground[3 * p] = px4[4 * p]; ground[3 * p + 1] = px4[4 * p + 1]; ground[3 * p + 2] = px4[4 * p + 2]; }
    credit = entry.credit || "";
    if (credit) creditEl.textContent = credit, creditEl.hidden = false;
    paintTerrain(lastSnow ?? scene.snowline_m[0], true);
    dirty = true;
  }

  // The block's sides: earthy layers, so the mountain floats like a model on a table
  const base = -0.7;
  {
    const ring = [];
    for (let i = 0; i < NX; i++) ring.push(i);
    for (let j = 1; j < NY; j++) ring.push(j * NX + NX - 1);
    for (let i = NX - 2; i >= 0; i--) ring.push((NY - 1) * NX + i);
    for (let j = NY - 2; j >= 0; j--) ring.push(j * NX);
    const pos = [], col = [], idx = [];
    const top = new THREE.Color(COLOURS.sideTop), bot = new THREE.Color(COLOURS.sideBottom);
    ring.forEach((n, r) => {
      pos.push(px[n], yOf(elev[n]), pz[n], px[n], base, pz[n]);
      col.push(top.r, top.g, top.b, bot.r, bot.g, bot.b);
      if (r) { const a = 2 * (r - 1), b = a + 1, c = a + 2, d = a + 3; idx.push(a, b, c, c, b, d); }
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    g.setIndex(idx);
    g.computeVertexNormals();
    const sides = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide }));
    world.add(sides);
    // a soft shadow under the block
    const c = document.createElement("canvas"); c.width = c.height = 128;
    const x = c.getContext("2d"), gr = x.createRadialGradient(64, 64, 8, 64, 64, 64);
    gr.addColorStop(0, "rgba(30,42,56,.28)"); gr.addColorStop(1, "rgba(30,42,56,0)");
    x.fillStyle = gr; x.fillRect(0, 0, 128, 128);
    const w = (NX - 1) / f * dx * k, h = (NY - 1) / f * dx * k;
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(w * 1.5, h * 1.5),
      new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = base - 0.35;
    world.add(shadow);
  }

  // Ice: glossy, white where thin or snow-covered, deeper blue where thick. Cells without ice sink just under the
  // ground, so the edges taper smoothly into the rock.
  const iceIdx = [];
  for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
    const a = j * NX + i, b = a + 1, c = a + NX, d = c + 1;
    if (ever[a] || ever[b] || ever[c] || ever[d]) iceIdx.push(a, c, b, b, c, d);
  }
  const icePos = new Float32Array(N * 3), iceCol = new Float32Array(N * 3);
  const iceGeo = new THREE.BufferGeometry();
  iceGeo.setAttribute("position", new THREE.BufferAttribute(icePos, 3));
  iceGeo.setAttribute("color", new THREE.BufferAttribute(iceCol, 3));
  iceGeo.setIndex(iceIdx);
  const ice = new THREE.Mesh(iceGeo, new THREE.MeshPhysicalMaterial({
    vertexColors: true, roughness: 0.3, metalness: 0, clearcoat: 0.6, clearcoatRoughness: 0.25,
    emissive: new THREE.Color(0x0b3a5c), emissiveIntensity: 0.08,
  }));
  ice.castShadow = ice.receiveShadow = true;
  world.add(ice);
  const thin = new THREE.Color(COLOURS.iceThin), thick = new THREE.Color(COLOURS.iceThick);
  const hNow = new Float32Array(N), blendC = new Float32Array(nx * ny);

  function paintIce(snowline) {
    const sl = snowline - z0, hMax = Math.max(scene.h_max, 1);
    for (let n = 0; n < N; n++) {
      const h = hNow[n], on = h >= minIce * 0.5;
      icePos[3 * n] = px[n]; icePos[3 * n + 2] = pz[n];
      icePos[3 * n + 1] = on ? yOf(elev[n]) + h * k * VE + 0.012 : yOf(elev[n]) - 0.03;
      tmp.copy(thin).lerp(thick, Math.pow(clamp(h / hMax, 0, 1), 0.7));
      tmp.lerp(snowCol, 0.75 * smooth(sl - 30, sl + 30, elev[n] + h + jitter[n] * 0.5)); // fresh snow up high
      iceCol[3 * n] = tmp.r; iceCol[3 * n + 1] = tmp.g; iceCol[3 * n + 2] = tmp.b;
    }
    iceGeo.attributes.position.needsUpdate = true;
    iceGeo.attributes.color.needsUpdate = true;
    iceGeo.computeVertexNormals();
    iceGeo.computeBoundingSphere();
  }

  // Where the ice reached in the first year: a coral ribbon on the ground (marching squares on the first frame)
  {
    const pos = [], w = 0.045, lift = 0.03;
    const val = (n) => ice0[n] - minIce;
    const pt = (a, b) => { // point on the edge a-b where the ice crosses the threshold
      const t = clamp(val(a) / (val(a) - val(b)), 0, 1);
      const x = px[a] + (px[b] - px[a]) * t, z = pz[a] + (pz[b] - pz[a]) * t;
      const y = yOf(elev[a] + (elev[b] - elev[a]) * t) + lift;
      return [x, y, z];
    };
    const ribbon = (p, q) => {
      const ddx = q[0] - p[0], ddz = q[2] - p[2], len = Math.hypot(ddx, ddz) || 1;
      const ox = -ddz / len * w / 2, oz = ddx / len * w / 2;
      pos.push(p[0] + ox, p[1], p[2] + oz, p[0] - ox, p[1], p[2] - oz, q[0] + ox, q[1], q[2] + oz,
        q[0] + ox, q[1], q[2] + oz, p[0] - ox, p[1], p[2] - oz, q[0] - ox, q[1], q[2] - oz);
    };
    for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
      const a = j * NX + i, b = a + 1, c = a + NX + 1, d = a + NX; // clockwise square
      const sq = [a, b, c, d];
      const inside = sq.map((n) => val(n) > 0);
      const edges = [];
      for (let e = 0; e < 4; e++) { const p = sq[e], q = sq[(e + 1) % 4]; if (inside[e] !== inside[(e + 1) % 4]) edges.push(pt(p, q)); }
      if (edges.length === 2) ribbon(edges[0], edges[1]);
      else if (edges.length === 4) { ribbon(edges[0], edges[1]); ribbon(edges[2], edges[3]); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    const line = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: COLOURS.outline, side: THREE.DoubleSide,
      polygonOffset: true, polygonOffsetFactor: -4 }));
    line.renderOrder = 2;
    world.add(line);
  }

  // ---------------------------------------------------------------- camera
  let cx = 0, cz = 0, cy = 0, cnt = 0, lo = null, hi = null;
  for (let n = 0; n < N; n++) if (ice0[n] >= minIce) {
    cx += px[n]; cz += pz[n]; cy += yOf(elev[n] + ice0[n]); cnt++;
    if (!lo || elev[n] < lo.e) lo = { e: elev[n], x: px[n], z: pz[n] };
    if (!hi || elev[n] > hi.e) hi = { e: elev[n], x: px[n], z: pz[n] };
  }
  const target = cnt ? new THREE.Vector3(cx / cnt, cy / cnt, cz / cnt) : new THREE.Vector3(0, yOf((eMin + eMax) / 2), 0);
  let down = lo && hi ? new THREE.Vector2(lo.x - hi.x, lo.z - hi.z) : new THREE.Vector2(0, 1); // head -> tongue
  if (down.length() < 1e-6) down.set(0, 1);
  down.normalize();
  const R = 11.5;
  const VIEWS = {
    Valley: () => new THREE.Vector3(target.x + down.x * R * 0.78, target.y + R * 0.55, target.z + down.y * R * 0.78),
    Above: () => new THREE.Vector3(target.x, target.y + R * 1.15, target.z + 0.01),
    Side: () => new THREE.Vector3(target.x - down.y * R * 0.85, target.y + R * 0.32, target.z + down.x * R * 0.85),
  };
  camera.position.copy(VIEWS.Valley());
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.minDistance = 4;
  controls.maxDistance = 26;
  controls.maxPolarAngle = 1.42;
  controls.enablePan = false;
  controls.autoRotate = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  controls.autoRotateSpeed = 0.5;
  controls.update();
  let fly = null;
  controls.addEventListener("start", () => { controls.autoRotate = false; fly = null; hint.style.opacity = 0; });

  // ---------------------------------------------------------------- overlay
  root.insertAdjacentHTML("beforeend", `
    <div class="g3d-year g3d-chip" aria-live="polite"><span class="g3d-yr"></span><span class="g3d-sub"></span>
      <div class="g3d-meter" aria-hidden="true"><div class="g3d-fill"></div></div></div>
    <div class="g3d-cams g3d-chip" role="group" aria-label="Camera">
      ${Object.keys(VIEWS).map((v, i) => `<button type="button" data-view="${v}" aria-pressed="${i === 0}">${v}</button>`).join("")}
      <div class="g3d-compass" title="North" aria-hidden="true"><span>▲<br>N</span></div></div>
    <div class="g3d-legend g3d-chip" aria-hidden="true">
      <span><i style="background:linear-gradient(90deg,${COLOURS.iceThin},${COLOURS.iceThick})"></i>Ice: thin to thick</span>
      <span><i style="background:${COLOURS.snow};box-shadow:inset 0 0 0 1px #cfd8e3"></i>Snow</span>
      <span><i style="background:${COLOURS.outline}"></i>Ice edge in ${years[0]}</span></div>
    <div class="g3d-bar g3d-chip">
      <button type="button" class="g3d-play" aria-label="Play"></button>
      <div class="g3d-track"><input class="g3d-range" type="range" min="0" max="${nF - 1}" step="0.01" value="0"
        aria-label="Year"><div class="g3d-ends"><span>${years[0]}</span><span>${years[nF - 1]}</span></div></div></div>
    <div class="g3d-tip g3d-chip" hidden></div>
    <div class="g3d-credit" hidden></div>
    <div class="g3d-hint g3d-chip">Drag to turn · press ▶ to play</div>`);
  const $ = (s) => root.querySelector(s);
  const yrEl = $(".g3d-yr"), subEl = $(".g3d-sub"), fill = $(".g3d-fill"), range = $(".g3d-range"), playBtn = $(".g3d-play");
  const tip = $(".g3d-tip"), hint = $(".g3d-hint"), needle = $(".g3d-compass span"), creditEl = $(".g3d-credit");
  const PLAY = `<svg viewBox="0 0 16 16"><path d="M4 2.5v11l9.5-5.5z"/></svg>`;
  const PAUSE = `<svg viewBox="0 0 16 16"><path d="M3.5 2.5h3.2v11H3.5zM9.3 2.5h3.2v11H9.3z"/></svg>`;
  playBtn.innerHTML = PLAY;
  setTimeout(() => { hint.style.opacity = 0; }, 4000);

  root.querySelectorAll(".g3d-cams button").forEach((b) => b.addEventListener("click", () => {
    root.querySelectorAll(".g3d-cams button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
    controls.autoRotate = false;
    fly = { from: camera.position.clone(), to: VIEWS[b.dataset.view](), t: 0 };
    hint.style.opacity = 0;
  }));

  // ---------------------------------------------------------------- time
  let t = 0, playing = false, lastIdx = 0, lastTs = 0;
  const lerp = (arr, tt) => { const i = Math.min(Math.floor(tt), nF - 2), u = tt - i; return nF < 2 ? arr[0] : arr[i] + (arr[i + 1] - arr[i]) * u; };

  function setTime(tt) {
    t = clamp(tt, 0, nF - 1);
    const i = Math.min(Math.floor(t), Math.max(nF - 2, 0)), u = nF < 2 ? 0 : t - i;
    const A = iceC[i], B = iceC[Math.min(i + 1, nF - 1)];
    for (let n = 0; n < nx * ny; n++) blendC[n] = A[n] + (B[n] - A[n]) * u;
    fine(blendC, hNow);
    const snowline = nF < 2 ? scene.snowline_m[0] : lerp(scene.snowline_m, t);
    paintIce(snowline);
    paintTerrain(snowline);
    const year = Math.round(nF < 2 ? years[0] : lerp(years, t));
    const vol = nF < 2 ? scene.volume_million_m3[0] : lerp(scene.volume_million_m3, t);
    const pct = 100 * vol / (scene.volume_million_m3[0] || 1);
    yrEl.textContent = String(year);
    subEl.textContent = `${fmt(vol)} million m³ of ice · ${Math.round(pct)}% of ${years[0]}`;
    fill.style.width = `${clamp(pct, 0, 100)}%`;
    range.value = String(t);
    const idx = Math.round(t);
    if (idx !== lastIdx) { lastIdx = idx; if (playing) el.dispatchEvent(new CustomEvent("himsim3d:frame", { detail: { index: idx, year } })); }
    dirty = true;
  }
  function setPlaying(on) {
    playing = on;
    playBtn.innerHTML = on ? PAUSE : PLAY;
    playBtn.setAttribute("aria-label", on ? "Pause" : "Play");
    if (on) { controls.autoRotate = false; hint.style.opacity = 0; if (t >= nF - 1) setTime(0); lastTs = 0; }
  }
  playBtn.addEventListener("click", () => setPlaying(!playing));
  range.addEventListener("input", () => { setPlaying(false); setTime(Number(range.value)); });

  // ---------------------------------------------------------------- hover / tap readout
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();
  let downAt = null;
  function readout(ev) {
    const r = renderer.domElement.getBoundingClientRect();
    ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    const hit = ray.intersectObjects([ice, terrain], false)[0];
    if (!hit) { tip.hidden = true; return; }
    const fc = hit.face, vs = [fc.a, fc.b, fc.c];
    const d2 = (v) => (px[v] - hit.point.x) ** 2 + (pz[v] - hit.point.z) ** 2;
    const n = vs.reduce((best, v) => (d2(v) < d2(best) ? v : best), vs[0]); // nearest grid point
    const h = hNow[n];
    let html;
    if (hit.object === ice && h >= minIce) {
      const d = h - ice0[n];
      const change = ice0[n] < minIce ? `new ice since ${years[0]}`
        : Math.abs(d) < 1 ? `about the same as in ${years[0]}` : `${fmt(Math.abs(d))} m ${d < 0 ? "thinner" : "thicker"} than in ${years[0]}`;
      html = `<b>Ice ${fmt(h)} m thick</b><br>${change}`;
    } else {
      const lost = ice0[n] >= minIce ? `<br>Ice ${fmt(ice0[n])} m thick here in ${years[0]}, now gone` : "";
      html = `<b>${fmt(elev[n] + z0)} m</b> above sea level${lost}`;
    }
    tip.innerHTML = html;
    tip.style.left = `${clamp(ev.clientX - r.left, 90, r.width - 90)}px`;
    tip.style.top = `${ev.clientY - r.top}px`;
    tip.hidden = false;
  }
  const cv = renderer.domElement;
  cv.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; tip.hidden = true; });
  cv.addEventListener("pointerup", (ev) => {
    if (downAt && Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) < 6) readout(ev); // a tap, not a drag
    downAt = null;
  });
  cv.addEventListener("pointermove", (ev) => { if (ev.pointerType === "mouse" && !ev.buttons) readout(ev); });
  cv.addEventListener("pointerleave", () => { tip.hidden = true; });

  // ---------------------------------------------------------------- loop
  let dirty = true, visible = true, raf = 0, alive = true;
  function resize() {
    const w = root.clientWidth || 600, h = root.clientHeight || 480;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w < 520 ? 48 : 38; // phones: see the whole block
    camera.updateProjectionMatrix();
    dirty = true;
  }
  const ro = new ResizeObserver(resize);
  ro.observe(root);
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) loop(); }, { threshold: 0.01 });
  io.observe(root);

  function loop(ts) {
    cancelAnimationFrame(raf);
    if (!alive || !visible || document.hidden) return;
    raf = requestAnimationFrame(loop);
    if (playing && ts) {
      if (lastTs) setTime(t + (ts - lastTs) / SEG_MS);
      lastTs = ts;
      if (t >= nF - 1) setPlaying(false);
    }
    if (fly) {
      fly.t = Math.min(1, fly.t + 0.035);
      const e = smooth(0, 1, fly.t);
      camera.position.lerpVectors(fly.from, fly.to, e);
      if (fly.t >= 1) fly = null;
      dirty = true;
    }
    if (controls.update() || controls.autoRotate) dirty = true;
    needle.style.transform = `rotate(${controls.getAzimuthalAngle() * 180 / Math.PI}deg)`;
    if (dirty) { renderer.render(world, camera); dirty = false; }
  }
  const onVis = () => loop();
  document.addEventListener("visibilitychange", onVis);
  controls.addEventListener("change", () => { dirty = true; });

  resize();
  setTime(0);
  loop();
  satelliteGround().catch((err) => console.warn("No satellite ground picture", err));

  return {
    play: () => setPlaying(true),
    destroy() {
      alive = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      controls.dispose();
      world.traverse((o) => { o.geometry?.dispose(); o.material?.map?.dispose(); o.material?.dispose(); });
      renderer.dispose();
      renderer.forceContextLoss();
      el.innerHTML = "";
    },
  };
}

window.HimSim3D = { mount };
window.dispatchEvent(new Event("himsim3d-ready"));
