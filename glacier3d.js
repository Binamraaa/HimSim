// HimSim 3D glacier: the glacier as a block of real landscape, drawn with three.js from the model's numbers.
//
// The server (or Pyodide) sends viz.glacier_scene(): the mountain's heights, the ice thickness in each saved year, the
// ice volume and the snowline, plus (web/core.py) the finer detail of the Copernicus GLO-30 terrain map for the ground
// around the ice. What comes from data: the heights (true scale, no vertical stretch), the ice and its thickness in
// every saved year, the coral line of the first year's ice edge, the snowline height, and the satellite picture of
// the ground. What is only drawn for looks: the light and shadows, the textures, and where exactly the snow lies
// around the snowline (patches, bare steep rock, more snow on shaded north slopes). The snow's *height* is always the
// model's snowline; the patches never change a number. Between saved years the ice is blended smoothly.
//
// window.HimSim3D.mount(element, scene) draws it and returns { play(), destroy() }. The element fires
// "himsim3d:frame" while playing (detail: { index, year }), which the guide's "watch the history" mission listens for.

import * as THREE from "./vendor/three.min.js";

const WORLD = 10; // the block is about this many world units across
const SEG_MS = 700; // time between two saved years while playing
const SINK_M = 12; // ice-free points of the ice sheet sit this far under the ground, so ice edges taper into it
const LIFT_M = 0.5; // ice points sit at least this far above the ground (no flicker where the ice is thin)
const COLOURS = {
  snow: "#f4f7fb",
  iceThin: "#b3c1cb", // bare ice: cool grey where thin (dust and old snow)...
  iceThick: "#6390b4", // ...a little blue only where it is thick
  outline: "#ff7a59",
  sideTop: "#8c7660",
  sideBottom: "#5b4a3b",
};

const css = `
.g3d{position:relative;width:100%;height:100%;min-height:inherit;border-radius:14px;overflow:hidden;
  background:linear-gradient(180deg,#8ec3ee 0%,#c4e0f6 48%,#e9f2f9 100%);font-family:inherit;color:#1e2a38;
  touch-action:pan-y;user-select:none;-webkit-user-select:none}
.g3d canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;outline:none;cursor:grab}
.g3d canvas:active{cursor:grabbing}
.g3d-chip{background:rgba(255,255,255,.88);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);
  border-radius:12px;box-shadow:0 2px 10px rgba(30,42,56,.12)}
/* All overlays sit in two flex rows (top and bottom), so they wrap instead of overlapping at any width. */
.g3d-ui{position:absolute;inset:12px;display:flex;flex-direction:column;justify-content:space-between;gap:8px;
  pointer-events:none}
.g3d-top,.g3d-meta{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}
.g3d-top{align-items:flex-start}.g3d-meta{align-items:flex-end}
.g3d-bottom{display:flex;flex-direction:column;gap:6px}
.g3d-year{padding:8px 14px 10px;min-width:150px}
.g3d-yr{display:block;font-size:30px;font-weight:800;line-height:1.05;letter-spacing:-.5px;color:#1f5fa8;
  font-variant-numeric:tabular-nums}
.g3d-sub,.g3d-snow{display:block;font-size:13px;color:#4a5868;margin-top:2px;font-variant-numeric:tabular-nums}
.g3d-snow{font-size:12px}
.g3d-meter{height:7px;border-radius:7px;background:#dbe7f3;margin-top:7px;overflow:hidden}
.g3d-fill{height:100%;border-radius:7px;background:linear-gradient(90deg,#7cc4f2,#2f86cc);width:100%;
  transition:width .12s linear}
.g3d-cams{display:flex;gap:4px;padding:4px;align-items:center;pointer-events:auto;margin-left:auto}
.g3d-cams button{border:0;background:transparent;font:600 13px/1 inherit;font-family:inherit;color:#1e2a38;
  padding:8px 10px;border-radius:9px;cursor:pointer}
.g3d-cams button[aria-pressed=true]{background:#1f5fa8;color:#fff}
.g3d-compass{flex:none;width:30px;height:30px;border-radius:50%;background:#fff;display:grid;place-items:center;
  margin-left:2px;box-shadow:inset 0 0 0 1.5px #dbe4ee;overflow:hidden}
.g3d-compass svg{display:block;width:100%;height:100%;transform-origin:50% 50%}
.g3d-legend{padding:8px 12px;font-size:12px;display:grid;gap:4px;margin-left:auto}
.g3d-legend i{display:inline-block;width:12px;height:12px;border-radius:4px;margin-right:7px;vertical-align:-2px}
.g3d-credit{font-size:10px;line-height:1.3;color:rgba(30,42,56,.78);background:rgba(255,255,255,.62);
  padding:2px 6px;border-radius:6px;max-width:60%}
.g3d-bar{display:flex;align-items:center;gap:10px;padding:8px 14px 8px 8px;pointer-events:auto}
.g3d-play{flex:none;width:42px;height:42px;border-radius:50%;border:0;background:#1f5fa8;color:#fff;cursor:pointer;
  display:grid;place-items:center;box-shadow:0 3px 10px rgba(31,95,168,.35)}
.g3d-play svg{width:16px;height:16px;fill:currentColor}
.g3d-play:focus-visible,.g3d-cams button:focus-visible,.g3d-range:focus-visible{outline:3px solid #e07a3f;outline-offset:2px}
.g3d-track{flex:1;display:grid;gap:2px;min-width:0}
.g3d-range{width:100%;accent-color:#1f5fa8;margin:0;height:22px;cursor:pointer}
.g3d-ends{display:flex;justify-content:space-between;font-size:11px;color:#4a5868;font-variant-numeric:tabular-nums}
.g3d-tip{position:absolute;padding:7px 11px;font-size:13px;line-height:1.35;pointer-events:none;white-space:nowrap;
  transform:translate(-50%,calc(-100% - 14px))}
.g3d-tip b{color:#1f5fa8}
.g3d-hint{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);padding:8px 14px;font-size:13px;
  pointer-events:none;transition:opacity .6s;white-space:nowrap}
.g3d-fallback{padding:40px 20px;text-align:center;color:#4a5868}
/* narrow views (phones, or a narrow column): smaller chips, a one-line legend, and the legend, credit and Play bar
   under the picture instead of on it, so they never cover the glacier (--g3d-view: picture height, set in resize) */
.g3d-narrow{background:#eef4fa}
.g3d-narrow canvas{height:var(--g3d-view,100%)!important;
  background:linear-gradient(180deg,#8ec3ee 0%,#c4e0f6 48%,#e9f2f9 100%)}
.g3d-narrow .g3d-hint{top:calc(var(--g3d-view,100%) / 2)}
.g3d-narrow .g3d-ui{inset:8px}
.g3d-narrow .g3d-year{min-width:0;padding:6px 10px 8px}
.g3d-narrow .g3d-yr{font-size:22px}
.g3d-narrow .g3d-sub{font-size:12px}.g3d-narrow .g3d-snow{font-size:11px}
.g3d-narrow .g3d-cams button{padding:7px 8px;font-size:12px}
.g3d-narrow .g3d-compass{width:26px;height:26px}
.g3d-narrow .g3d-legend{display:flex;flex-wrap:wrap;gap:2px 10px;padding:5px 9px;font-size:11px}
.g3d-narrow .g3d-legend i{width:10px;height:10px;margin-right:4px}
.g3d-narrow .g3d-credit{max-width:none;font-size:9px}
.g3d-narrow .g3d-meta{flex-direction:column-reverse;align-items:stretch}
.g3d-narrow .g3d-meta>*{margin-left:0;align-self:flex-start}
.g3d-narrow .g3d-bar{padding:6px 10px 6px 6px}
.g3d-narrow .g3d-play{width:38px;height:38px}
.g3d-narrow .g3d-top{flex-wrap:nowrap}
.g3d-narrow .g3d-year{flex:1 1 auto;min-width:0}
.g3d-narrow .g3d-cams{flex:none}
.g3d-tiny .g3d-cams button{padding:6px 6px}`;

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

// Catmull-Rom sample of a coarse grid at fractional (x, y): smooth hills instead of square blocks. web/core.py
// (_catmull_rom_up) uses the same spline, so the terrain detail it sends is zero exactly at the model's grid points.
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
function bilinear(src, nx, ny, x, y) {
  x = clamp(x, 0, nx - 1); y = clamp(y, 0, ny - 1);
  const i = Math.min(Math.floor(x), nx - 2), j = Math.min(Math.floor(y), ny - 2), u = x - i, v = y - j;
  if (nx < 2 || ny < 2) return src[0];
  const a = src[j * nx + i], b = src[j * nx + i + 1], c = src[(j + 1) * nx + i], d = src[(j + 1) * nx + i + 1];
  return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v;
}

// ---------------------------------------------------------------- snow and ice look (GPU), for looks only
// Value noise in metres on the ground, so patches keep their size whatever the zoom. Nothing here changes a number:
// the snow's height is the model's snowline (uSnowline); this only decides how ragged it looks around that height.
const NOISE_GLSL = `
uniform float uSnowline; uniform float uInvK; uniform float uE0;
varying vec3 vP; varying vec3 vWN; varying float vCurv;
float h21(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float vnoise(vec2 p) {
  vec2 i = floor(p), f = fract(p), u = f * f * (3.0 - 2.0 * f);
  return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), u.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p) {
  float s = 0.0, a = 0.5;
  for (int o = 0; o < 4; o++) { s += a * vnoise(p); p = p * 2.07 + vec2(19.1, 7.3); a *= 0.5; }
  return s / 0.9375;
}
// 0..1 snow cover at a point: by height around the snowline, more on shaded north slopes and in hollows, none on
// steep faces, and a ragged, patchy edge. Mean-free offsets, so on average the edge sits at the model's snowline.
float snowCover(vec3 P, vec3 N, float curv, float maxCover) {
  vec2 m = P.xz * uInvK;
  float elev = P.y * uInvK + uE0;
  vec3 n = normalize(N);
  float horiz = length(n.xz);
  float slope = degrees(atan(horiz, max(n.y, 1e-4)));
  float north = horiz > 1e-4 ? -n.z / horiz : 0.0; // +1 facing north (+z points south)
  float big = fbm(m / 320.0) - 0.5, mid = fbm(m / 75.0 + 31.7) - 0.5;
  float eff = elev + 130.0 * north * smoothstep(4.0, 22.0, slope) + 45.0 * curv + 260.0 * big;
  float c = smoothstep(uSnowline - 160.0, uSnowline + 160.0, eff);
  c = smoothstep(0.2, 0.8, c + 0.6 * mid);
  c *= 1.0 - smoothstep(33.0, 50.0, slope + 18.0 * mid);
  return clamp(c, 0.0, maxCover);
}
// fine grain: a few octaves at a few metres, faded out where a pixel covers more ground than the grain
vec3 snowAlbedo(vec3 P) {
  vec2 m = P.xz * uInvK;
  float pf = length(fwidth(m));
  float g = 0.55 * (vnoise(m / 14.0) - 0.5) + 0.3 * (vnoise(m / 4.0) - 0.5) * (1.0 - smoothstep(2.0, 6.0, pf))
          + 0.25 * (vnoise(m / 1.3) - 0.5) * (1.0 - smoothstep(0.6, 2.0, pf));
  return vec3(0.80, 0.83, 0.88) * (0.95 + 0.16 * g);
}`;

function lookShader(kind, uniforms) {
  const ice = kind === "ice";
  return (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>\nvarying vec3 vP; varying vec3 vWN; varying float vCurv;${ice ? "" : "\nattribute float aCurv;"}`)
      .replace("#include <beginnormal_vertex>", "#include <beginnormal_vertex>\nvWN = objectNormal;")
      .replace("#include <begin_vertex>", `#include <begin_vertex>\nvP = transformed; vCurv = ${ice ? "0.0" : "aCurv"};`);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${NOISE_GLSL}`)
      .replace(ice ? "#include <color_fragment>" : "#include <map_fragment>", `${ice ? "#include <color_fragment>" : "#include <map_fragment>"}
  ${ice ? `diffuseColor.rgb *= 0.86 + 0.22 * fbm(vP.xz * uInvK / 16.0); // rough, uneven bare ice` : ""}
  float snowCov = snowCover(vP, vWN, vCurv, ${ice ? "0.92" : "1.0"});
  diffuseColor.rgb = mix(diffuseColor.rgb, snowAlbedo(vP), snowCov);`)
      .replace("#include <roughnessmap_fragment>", `#include <roughnessmap_fragment>
  ${ice ? "roughnessFactor = clamp(roughnessFactor + 0.22 * (vnoise(vP.xz * uInvK / 6.0) - 0.5), 0.55, 1.0);" : ""}
  roughnessFactor = mix(roughnessFactor, 1.0, snowCov); // snow is fully matte`)
      .replace("#include <lights_physical_fragment>", `#include <lights_physical_fragment>
  material.specularColor *= 1.0 - snowCov; material.specularColorBlended *= 1.0 - snowCov;
  material.specularF90 *= 1.0 - snowCov; // no highlights on snow`);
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
  if (!probe.getContext("webgl2")) {
    root.innerHTML = `<p class="g3d-fallback">This browser can't show the 3D view. The other charts still work.</p>`;
    return { play() {}, destroy() { el.innerHTML = ""; } };
  }
  const small = matchMedia("(pointer: coarse)").matches || Math.min(window.innerWidth, screen.width || 1e9) < 640;

  // ---------------------------------------------------------------- data, on a finer grid for the view
  const { nx, ny, dx, z0 } = scene;
  const years = scene.labels.map(Number);
  const nF = years.length;
  const minIce = scene.min_ice || 1;
  const relief = scene.relief || null; // finer terrain detail (metres), relief.per samples per scene cell
  const f = clamp(Math.round((small ? 170 : 290) / Math.max(nx - 1, ny - 1, 1)), 1, 5); // view points per cell
  const NX = (nx - 1) * f + 1, NY = (ny - 1) * f + 1, N = NX * NY;
  const sample = sampler(nx, ny);
  const bedC = Float32Array.from(scene.bed);
  const iceC = scene.ice.map((vals) => { const a = new Float32Array(nx * ny); scene.cells.forEach((c, k) => { a[c] = vals[k]; }); return a; });
  const everC = new Float32Array(nx * ny); scene.cells.forEach((c) => { everC[c] = 1; });
  // where the finer detail may be added: not on or next to any ice the scene ever shows (there the model's own bed
  // and ice heights are kept exactly)
  const openC = new Float32Array(nx * ny);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    let near = 0;
    for (let b = -1; b <= 1; b++) for (let a = -1; a <= 1; a++) near = Math.max(near, everC[clamp(j + b, 0, ny - 1) * nx + clamp(i + a, 0, nx - 1)]);
    openC[j * nx + i] = 1 - near;
  }
  const detail = relief ? Float32Array.from(relief.detail) : null;

  const span = Math.max(nx - 1, ny - 1) * dx;
  const k = WORLD / span; // world units per metre; heights use the same scale (no vertical exaggeration)
  const elev = new Float32Array(N); // m above z0, view grid
  const px = new Float32Array(N), pz = new Float32Array(N);
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) {
    const n = j * NX + i, x = i / f, y = j / f;
    let e = sample(bedC, x, y);
    if (detail) e += clamp(bilinear(openC, nx, ny, x, y), 0, 1) * bilinear(detail, relief.nx, relief.ny, x * relief.per, y * relief.per);
    elev[n] = e;
    px[n] = (x * dx - (nx - 1) * dx / 2) * k;
    pz[n] = (y * dx - (ny - 1) * dx / 2) * k; // +z = south (row 0 is the northern edge)
  }
  let eMin = Infinity, eMax = -Infinity;
  for (const e of elev) { eMin = Math.min(eMin, e); eMax = Math.max(eMax, e); }
  const yOf = (e) => (e - eMin) * k;
  // hollow (+) or ridge (-) over about 60 m around each point: snow collects in hollows and blows off ridges
  const curv = new Float32Array(N);
  {
    const rr = Math.max(1, Math.round(60 / (dx / f)));
    for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) {
      let s = 0, c = 0;
      for (let b = -rr; b <= rr; b += rr) for (let a = -rr; a <= rr; a += rr) {
        if (!a && !b) continue;
        s += elev[clamp(j + b, 0, NY - 1) * NX + clamp(i + a, 0, NX - 1)]; c++;
      }
      curv[j * NX + i] = clamp((s / c - elev[j * NX + i]) / 20, -1, 1);
    }
  }
  const ever = new Uint8Array(N);
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) if (sample(everC, i / f, j / f) > 0.02) ever[j * NX + i] = 1;

  // ---------------------------------------------------------------- three.js scene
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: small ? "low-power" : "default" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.5 : 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = 1; // THREE.PCFShadowMap (the vendored build exports only the name of the soft variant)
  root.appendChild(renderer.domElement);
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", `3D view of ${scene.name || "the glacier"} from ${years[0]} to ${years[nF - 1]}. `
    + `Ice volume falls from ${fmt(scene.volume_million_m3[0])} to ${fmt(scene.volume_million_m3[nF - 1])} million cubic metres.`);

  const world = new THREE.Scene();
  world.fog = new THREE.Fog(0xd6e6f4, 24, 60);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.05, 200);
  // Daylight: a warm morning sun from the south-east, low enough (34°) for ridges to throw long shadows, and a blue sky
  // that lights the shadows, so shaded snow turns blue-grey as it does outdoors.
  world.add(new THREE.HemisphereLight(0xb4d2f2, 0x5d4e40, 0.9));
  const sun = new THREE.DirectionalLight(0xfff0dc, 3.1);
  const az = 135 * Math.PI / 180, alt = 34 * Math.PI / 180; // azimuth from north, clockwise
  sun.position.set(Math.sin(az) * Math.cos(alt), Math.sin(alt), -Math.cos(az) * Math.cos(alt)).multiplyScalar(20);
  sun.castShadow = true;
  sun.shadow.mapSize.set(small ? 1024 : 2048, small ? 1024 : 2048);
  Object.assign(sun.shadow.camera, { left: -8.5, right: 8.5, top: 8.5, bottom: -8.5, near: 1, far: 45 });
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.015;
  sun.shadow.radius = 2.5;
  world.add(sun);

  const grid = () => {
    const idx = [];
    for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
      const a = j * NX + i, b = a + 1, c = a + NX, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
    return idx;
  };
  const look = { uSnowline: { value: scene.snowline_m[0] }, uInvK: { value: 1 / k }, uE0: { value: eMin + z0 } };

  // Mountain: the ground is a picture laid over the 3D shape. Where a satellite picture of the place is saved
  // (web/static/ground/, made by scripts/fetch_ground_colours.py) its true colours are used; otherwise natural colours
  // for the region by height and slope (core.GLACIERS ground). Snow is added on the GPU around the model's snowline.
  const tmp = new THREE.Color();
  const terrainPos = new Float32Array(N * 3), terrainUV = new Float32Array(N * 2);
  for (let n = 0; n < N; n++) {
    terrainPos[3 * n] = px[n]; terrainPos[3 * n + 1] = yOf(elev[n]); terrainPos[3 * n + 2] = pz[n];
    terrainUV[2 * n] = (n % NX) / (NX - 1); terrainUV[2 * n + 1] = 1 - Math.floor(n / NX) / (NY - 1);
  }
  const terrainGeo = new THREE.BufferGeometry();
  terrainGeo.setAttribute("position", new THREE.BufferAttribute(terrainPos, 3));
  terrainGeo.setAttribute("uv", new THREE.BufferAttribute(terrainUV, 2));
  terrainGeo.setAttribute("aCurv", new THREE.BufferAttribute(curv, 1));
  terrainGeo.setIndex(grid());
  terrainGeo.computeVertexNormals();

  const TW = clamp((nx - 1) * 16 + 1, 256, small ? 1024 : 2048), TH = Math.max(2, Math.round(TW * (ny - 1) / (nx - 1)));
  const groundCanvas = document.createElement("canvas");
  groundCanvas.width = TW; groundCanvas.height = TH;
  const gctx = groundCanvas.getContext("2d", { willReadFrequently: true });
  gctx.fillStyle = "#8a8077"; gctx.fillRect(0, 0, TW, TH);
  const groundTex = new THREE.CanvasTexture(groundCanvas);
  groundTex.colorSpace = THREE.SRGBColorSpace;
  groundTex.anisotropy = 8;
  const terrainMat = new THREE.MeshPhysicalMaterial({ map: groundTex, roughness: 0.96, metalness: 0, specularIntensity: 0 });
  terrainMat.onBeforeCompile = lookShader("terrain", look);
  terrainMat.customProgramCacheKey = () => "himsim-terrain";
  const terrain = new THREE.Mesh(terrainGeo, terrainMat);
  terrain.castShadow = terrain.receiveShadow = true;
  world.add(terrain);

  function naturalGround() { // regional colours by height and slope, when no satellite picture is saved
    const g = scene.ground || {};
    const rock = ramp(g.rock || [[0, "#9a9083"], [1, "#77716b"]]), meadow = g.meadow ? new THREE.Color(g.meadow) : null;
    const meadowTop = g.meadow_below_m != null ? g.meadow_below_m - z0 : -Infinity;
    const W = Math.min(TW, 512), H = Math.max(2, Math.round(W * (ny - 1) / (nx - 1)));
    const img = gctx.createImageData(W, H), d = img.data;
    const sx = (NX - 1) / (W - 1), sy = (NY - 1) / (H - 1), at = (x, y) => elev[clamp(Math.round(y), 0, NY - 1) * NX + clamp(Math.round(x), 0, NX - 1)];
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const e = at(x * sx, y * sy), gxm = (at(x * sx + 1, y * sy) - at(x * sx - 1, y * sy)) / (2 * dx / f), gym = (at(x * sx, y * sy + 1) - at(x * sx, y * sy - 1)) / (2 * dx / f);
      const sl = Math.atan(Math.hypot(gxm, gym)) * 180 / Math.PI, h = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453, nz = (h - Math.floor(h) - 0.5) * 60;
      rock((e - eMin) / (eMax - eMin || 1), tmp);
      if (meadow) tmp.lerp(meadow, (1 - smooth(meadowTop - 150, meadowTop + 150, e + nz * 2)) * (1 - smooth(25, 40, sl)));
      tmp.multiplyScalar(1 - 0.18 * smooth(30, 55, sl) + nz / 1500);
      tmp.convertLinearToSRGB();
      const p = 4 * (y * W + x);
      d[p] = tmp.r * 255; d[p + 1] = tmp.g * 255; d[p + 2] = tmp.b * 255; d[p + 3] = 255;
    }
    const c = document.createElement("canvas"); c.width = W; c.height = H; c.getContext("2d").putImageData(img, 0, 0);
    gctx.drawImage(c, 0, 0, TW, TH);
    groundTex.needsUpdate = true;
    dirty = true;
  }

  // the saved satellite picture of the whole model grid, cut to this view (vertex (i, j) = cell centre)
  async function groundPicture() {
    const base = new URL("ground/", import.meta.url);
    const list = scene.slug && scene.crop ? await fetch(new URL("index.json", base)).then((r) => (r.ok ? r.json() : {})).catch(() => ({})) : {};
    const entry = list[scene.slug];
    if (!alive) return;
    if (!entry) { naturalGround(); setCredit(""); return; }
    const img = new Image();
    img.src = new URL(entry.image, base).href;
    await img.decode();
    if (!alive) return;
    const { row0, col0, step, grid_nx: gnx, grid_ny: gny } = scene.crop;
    const kx = img.naturalWidth / gnx, ky = img.naturalHeight / gny; // picture pixels per model cell
    gctx.drawImage(img, (col0 + 0.5) * kx, (row0 + 0.5) * ky, (nx - 1) * step * kx, (ny - 1) * step * ky, 0, 0, TW, TH);
    groundTex.needsUpdate = true;
    setCredit(entry.credit || "");
    dirty = true;
  }

  // The block's sides: earthy layers, so the landscape sits like a model on a table
  const base = -Math.max(0.5, (eMax - eMin) * k * 0.35);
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
    world.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide })));
    const c = document.createElement("canvas"); c.width = c.height = 128;
    const x = c.getContext("2d"), gr = x.createRadialGradient(64, 64, 8, 64, 64, 64);
    gr.addColorStop(0, "rgba(30,42,56,.26)"); gr.addColorStop(1, "rgba(30,42,56,0)");
    x.fillStyle = gr; x.fillRect(0, 0, 128, 128);
    const w = (nx - 1) * dx * k, h = (ny - 1) * dx * k;
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(w * 1.5, h * 1.5),
      new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = base - 0.35;
    world.add(shadow);
  }

  // Ice: rough and grey where thin, a little blue only where thick, a very faint shine; snow-covered above the
  // snowline (drawn by the same snow look as the ground). Points without ice sink under the ground, so the edges taper.
  const iceIdx = [];
  for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
    const a = j * NX + i, b = a + 1, c = a + NX, d = c + 1;
    if (ever[a] || ever[b] || ever[c] || ever[d]) iceIdx.push(a, c, b, b, c, d);
  }
  const iceVerts = Uint32Array.from(new Set(iceIdx)); // the only points that can ever carry ice: updated each frame
  const icePos = new Float32Array(N * 3), iceCol = new Float32Array(N * 3), iceNrm = new Float32Array(N * 3);
  for (let n = 0; n < N; n++) {
    icePos[3 * n] = px[n]; icePos[3 * n + 1] = yOf(elev[n] - SINK_M); icePos[3 * n + 2] = pz[n]; iceNrm[3 * n + 1] = 1;
  }
  const iceGeo = new THREE.BufferGeometry();
  iceGeo.setAttribute("position", new THREE.BufferAttribute(icePos, 3));
  iceGeo.setAttribute("color", new THREE.BufferAttribute(iceCol, 3));
  iceGeo.setAttribute("normal", new THREE.BufferAttribute(iceNrm, 3));
  iceGeo.setIndex(iceIdx);
  // bounds once, for the thickest ice the scene ever has (so the camera never culls it)
  for (const n of iceVerts) icePos[3 * n + 1] = yOf(elev[n] + Math.max(scene.h_max, 1));
  iceGeo.computeBoundingSphere();
  for (const n of iceVerts) icePos[3 * n + 1] = yOf(elev[n] - SINK_M);
  const iceMat = new THREE.MeshPhysicalMaterial({
    vertexColors: true, roughness: 0.74, metalness: 0, specularIntensity: 0.22,
  }); // no polygon offset: it would draw the sunk, ice-free points over the rock in steep, side-on views
  iceMat.onBeforeCompile = lookShader("ice", look);
  iceMat.customProgramCacheKey = () => "himsim-ice";
  const ice = new THREE.Mesh(iceGeo, iceMat);
  ice.castShadow = ice.receiveShadow = true;
  world.add(ice);
  const thin = new THREE.Color(COLOURS.iceThin), thick = new THREE.Color(COLOURS.iceThick);
  const hNow = new Float32Array(N);
  const fineAll = (src) => { const out = new Float32Array(N); for (let n = 0; n < N; n++) out[n] = Math.max(0, sample(src, (n % NX) / f, Math.floor(n / NX) / f)); return out; };
  // each saved year's ice on the view's ice points, made once when first needed; a frame then only blends two years
  const fineFrames = new Array(nF);
  const fineFrame = (i) => {
    if (!fineFrames[i]) {
      const a = new Float32Array(iceVerts.length), src = iceC[i];
      for (let j = 0; j < iceVerts.length; j++) { const n = iceVerts[j]; a[j] = Math.max(0, sample(src, (n % NX) / f, Math.floor(n / NX) / f)); }
      fineFrames[i] = a;
    }
    return fineFrames[i];
  };
  const ice0 = fineAll(iceC[0]);
  const sx = 2 * dx / f * k; // world distance between a point's two neighbours

  function paintIce() {
    const hMax = Math.max(scene.h_max, 1);
    const thr = minIce * 0.5;
    for (let j = 0; j < iceVerts.length; j++) {
      // ice where the (smooth) thickness passes the threshold; below it the sheet sinks gradually, so its edge
      // follows the thickness field between grid points instead of stepping from point to point
      const n = iceVerts[j], h = hNow[n];
      icePos[3 * n + 1] = yOf(elev[n] + (h >= thr ? Math.max(h, LIFT_M) : LIFT_M - (thr - h) / thr * SINK_M));
      const s = Math.pow(clamp(h / hMax, 0, 1), 1.3), dirt = h < 15 ? 0.9 + 0.1 * h / 15 : 1; // blue only where thick
      iceCol[3 * n] = (thin.r + (thick.r - thin.r) * s) * dirt;
      iceCol[3 * n + 1] = (thin.g + (thick.g - thin.g) * s) * dirt;
      iceCol[3 * n + 2] = (thin.b + (thick.b - thin.b) * s) * dirt;
    }
    // normals straight from the grid (central differences), only where ice can be
    for (let j = 0; j < iceVerts.length; j++) {
      const n = iceVerts[j], i = n % NX, r = (n - i) / NX;
      const l = r * NX + Math.max(i - 1, 0), rt = r * NX + Math.min(i + 1, NX - 1);
      const up = Math.max(r - 1, 0) * NX + i, dn = Math.min(r + 1, NY - 1) * NX + i;
      const gx = (icePos[3 * rt + 1] - icePos[3 * l + 1]) / sx, gz = (icePos[3 * dn + 1] - icePos[3 * up + 1]) / sx;
      const inv = 1 / Math.sqrt(gx * gx + gz * gz + 1);
      iceNrm[3 * n] = -gx * inv; iceNrm[3 * n + 1] = inv; iceNrm[3 * n + 2] = -gz * inv;
    }
    iceGeo.attributes.position.needsUpdate = true;
    iceGeo.attributes.color.needsUpdate = true;
    iceGeo.attributes.normal.needsUpdate = true;
  }

  // Where the ice reached in the first year: a coral line on the ground (marching squares on the first frame)
  {
    const pos = [], w = 0.045, lift = 3 * k;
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
      polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }));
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
  // look at the ice, pulled a little towards the block's centre so the whole block stays in view
  const target = cnt ? new THREE.Vector3(cx / cnt * 0.7, cy / cnt, cz / cnt * 0.7) : new THREE.Vector3(0, yOf((eMin + eMax) / 2), 0);
  let down = lo && hi ? new THREE.Vector2(lo.x - hi.x, lo.z - hi.z) : new THREE.Vector2(0, 1); // head -> tongue
  if (down.length() < 1e-6) down.set(0, 1);
  down.normalize();
  let R = 12.5;
  const VIEWS = {
    Valley: () => new THREE.Vector3(target.x + down.x * R * 0.74, target.y + R * 0.6, target.z + down.y * R * 0.74),
    Above: () => new THREE.Vector3(target.x + down.x * R * 0.08, target.y + R * 1.1, target.z + down.y * R * 0.08),
    Side: () => new THREE.Vector3(target.x - down.y * R * 0.82, target.y + R * 0.45, target.z + down.x * R * 0.82),
  };
  camera.position.copy(VIEWS.Valley());
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.minDistance = 3;
  controls.maxDistance = 28;
  controls.maxPolarAngle = 1.42;
  controls.enablePan = false;
  controls.autoRotate = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  controls.autoRotateSpeed = 0.5;
  controls.update();
  let fly = null;
  controls.addEventListener("start", () => { controls.autoRotate = false; fly = null; hint.style.opacity = 0; });

  // ---------------------------------------------------------------- overlay
  const reliefNote = relief ? `Relief: ${relief.source}` : "";
  root.insertAdjacentHTML("beforeend", `
    <div class="g3d-ui">
      <div class="g3d-top">
        <div class="g3d-year g3d-chip" aria-live="polite"><span class="g3d-yr"></span><span class="g3d-sub"></span>
          <span class="g3d-snow"></span><div class="g3d-meter" aria-hidden="true"><div class="g3d-fill"></div></div></div>
        <div class="g3d-cams g3d-chip" role="group" aria-label="Camera">
          ${Object.keys(VIEWS).map((v, i) => `<button type="button" data-view="${v}" aria-pressed="${i === 0}">${v}</button>`).join("")}
          <div class="g3d-compass" title="North" aria-hidden="true"><svg viewBox="0 0 30 30"><text x="15" y="9.6"
            text-anchor="middle" font-size="8" font-weight="800" fill="#e05a3a" font-family="system-ui,sans-serif">N</text>
            <path d="M15 11 L18.6 18.5 H11.4 Z" fill="#e05a3a"/><path d="M11.4 18.5 H18.6 L15 25.5 Z" fill="#b8c3cf"/></svg></div></div>
      </div>
      <div class="g3d-bottom">
        <div class="g3d-meta">
          <div class="g3d-credit" hidden></div>
          <div class="g3d-legend g3d-chip" aria-hidden="true">
            <span><i style="background:linear-gradient(90deg,${COLOURS.iceThin},${COLOURS.iceThick})"></i>Ice: thin to thick</span>
            <span><i style="background:${COLOURS.snow};box-shadow:inset 0 0 0 1px #cfd8e3"></i>Snow (patches drawn for looks)</span>
            <span><i style="background:${COLOURS.outline}"></i>Ice edge in ${years[0]}</span></div>
        </div>
        <div class="g3d-bar g3d-chip">
          <button type="button" class="g3d-play" aria-label="Play"></button>
          <div class="g3d-track"><input class="g3d-range" type="range" min="0" max="${nF - 1}" step="0.01" value="0"
            aria-label="Year"><div class="g3d-ends"><span>${years[0]}</span><span>${years[nF - 1]}</span></div></div></div>
      </div>
    </div>
    <div class="g3d-tip g3d-chip" hidden></div>
    <div class="g3d-hint g3d-chip">Drag to turn · press ▶ to play</div>`);
  const $ = (s) => root.querySelector(s);
  const yrEl = $(".g3d-yr"), subEl = $(".g3d-sub"), snowEl = $(".g3d-snow"), fill = $(".g3d-fill"), range = $(".g3d-range");
  const playBtn = $(".g3d-play"), tip = $(".g3d-tip"), hint = $(".g3d-hint"), needle = $(".g3d-compass svg"), creditEl = $(".g3d-credit");
  const bottomEl = $(".g3d-bottom");
  const PLAY = `<svg viewBox="0 0 16 16"><path d="M4 2.5v11l9.5-5.5z"/></svg>`;
  const PAUSE = `<svg viewBox="0 0 16 16"><path d="M3.5 2.5h3.2v11H3.5zM9.3 2.5h3.2v11H9.3z"/></svg>`;
  playBtn.innerHTML = PLAY;
  setTimeout(() => { hint.style.opacity = 0; }, 4000);
  function setCredit(ground) {
    const text = [ground, reliefNote].filter(Boolean).join(" · ");
    creditEl.textContent = text;
    creditEl.hidden = !text;
  }
  setCredit("");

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
    const A = fineFrame(i), B = fineFrame(Math.min(i + 1, nF - 1));
    for (let j = 0; j < iceVerts.length; j++) hNow[iceVerts[j]] = A[j] + (B[j] - A[j]) * u;
    paintIce();
    const snowline = nF < 2 ? scene.snowline_m[0] : lerp(scene.snowline_m, t);
    look.uSnowline.value = snowline;
    const year = Math.round(nF < 2 ? years[0] : lerp(years, t));
    const vol = nF < 2 ? scene.volume_million_m3[0] : lerp(scene.volume_million_m3, t);
    const pct = 100 * vol / (scene.volume_million_m3[0] || 1);
    yrEl.textContent = String(year);
    subEl.textContent = `${scene.when ? `${scene.when}: ` : ""}${fmt(vol)} million m³ of ice · ${Math.round(pct)}% of ${years[0]}`;
    snowEl.textContent = `Snowline ${fmt(snowline)} m`;
    fill.style.width = `${clamp(pct, 0, 100)}%`;
    range.value = String(t);
    range.style.setProperty("--fill", `${100 * t / Math.max(nF - 1, 1)}%`); // the site's slider style draws this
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
    tip.style.top = `${Math.max(ev.clientY - r.top, 70)}px`;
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
    const w = root.clientWidth || 600, full = root.clientHeight || 480;
    root.classList.toggle("g3d-narrow", w < 560); // before measuring: these change the controls' height
    root.classList.toggle("g3d-tiny", w < 340);
    // narrow views: the picture ends where the controls begin (8 px gap above them, 8 px margin below)
    const h = w < 560 ? Math.max(full - bottomEl.offsetHeight - 16, 200) : full;
    root.style.setProperty("--g3d-view", `${h}px`);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w < 520 ? 50 : 38; // narrow views: see the whole block
    camera.updateProjectionMatrix();
    R = w < 520 ? 13.5 : 12.5;
    dirty = true;
  }
  const ro = new ResizeObserver(resize);
  ro.observe(root);
  ro.observe(bottomEl); // its height changes when the ground credit arrives or the legend wraps
  const wake = () => { lastTs = 0; loop(); }; // resume where it paused, without jumping ahead
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) wake(); }, { threshold: 0.01 });
  io.observe(root);

  function loop(ts) {
    cancelAnimationFrame(raf);
    if (!alive || !visible || document.hidden) return;
    raf = requestAnimationFrame(loop);
    if (playing && ts) {
      if (lastTs) setTime(t + Math.min(ts - lastTs, 100) / SEG_MS); // a slow frame never skips years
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
  document.addEventListener("visibilitychange", wake);
  controls.addEventListener("change", () => { dirty = true; });

  resize();
  camera.position.copy(VIEWS.Valley());
  controls.update();
  setTime(0);
  loop();
  groundPicture().catch((err) => { console.warn("No satellite ground picture", err); if (alive) naturalGround(); });

  return {
    play: () => setPlaying(true),
    destroy() {
      alive = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      document.removeEventListener("visibilitychange", wake);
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
