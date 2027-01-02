import { s } from "./dom.js";

const path = (d) => ["path", { d }];

/** A soft-edged disc with `lobes` bumps. */
function scallop(cx, cy, r, lobes = 8, depth = 0.07) {
  const points = Array.from({ length: 96 }, (_, i) => {
    const angle = (i / 96) * 2 * Math.PI, reach = r * (1 + depth * Math.cos(lobes * angle));
    return `${(cx + reach * Math.cos(angle)).toFixed(2)} ${(cy + reach * Math.sin(angle)).toFixed(2)}`;
  });
  return `M${points.join("L")}Z`;
}
const part = (name, d) => ["path", { class: name, d }];
const LOW_CLOUD = part("cloud", "M10.2 19.5a3.7 3.7 0 0 1-.3-7.4 5 5 0 0 1 9.4 1.3 3.1 3.1 0 0 1 0 6.1Z");
const RAIN_CLOUD = part("cloud", "M6.8 14.5a4 4 0 0 1-.3-8A5.6 5.6 0 0 1 17 8a3.3 3.3 0 0 1 .4 6.5Z");
const drop = (x, y) => part("drop", `M${x} ${y}c1.1 1.6 1.9 2.5 1.9 3.6a1.9 1.9 0 0 1-3.8 0c0-1.1.8-2 1.9-3.6Z`);
const flake = (x, y) => part("flake", `M${x} ${y - 2}v4M${x - 1.8} ${y - 1}l3.6 2M${x + 1.8} ${y - 1}l-3.6 2`);

// Weather parts (sun, moon, cloud, drop, bolt, flake) have their own colours. Of the rest, "solid"
// shapes are filled and everything else is drawn with a line.
const SHAPES = {
  clear: [part("sun", scallop(12, 12, 8.6))],
  night: [part("moon", "M20.5 14.8A9 9 0 0 1 9.2 3.5a9 9 0 1 0 11.3 11.3Z")],
  partly: [part("sun", scallop(9.5, 9, 6.6)), LOW_CLOUD],
  "partly-night": [part("moon", "M13.4 11.6A6.4 6.4 0 0 1 8 2.8a6.6 6.6 0 1 0 5.4 8.8Z"), LOW_CLOUD],
  cloudy: [part("cloud", "M7 18.5a4.6 4.6 0 0 1-.4-9.2A6.3 6.3 0 0 1 18.4 11a3.8 3.8 0 0 1 .3 7.5Z")],
  fog: [path("M4 8h16M6.5 12h11M4 16h16")],
  wind: [path("M3 9h11a2.8 2.8 0 1 0-2.8-2.8M3 13h15a2.8 2.8 0 1 1-2.8 2.8M3 17h7")],
  rain: [RAIN_CLOUD, drop(12, 16.2)],
  heavy_rain: [RAIN_CLOUD, drop(7, 16), drop(12, 17), drop(17, 16)],
  snow: [RAIN_CLOUD, flake(8, 19), flake(15.5, 19.5)],
  storm: [RAIN_CLOUD, part("bolt", "M13.4 12.2 8.8 18h3l-1.3 4.6 5-6.4h-3Z")],
  map: [path("M9 4.5 3.5 6.8v12.7L9 17.2l6 2.3 5.5-2.3V4.5L15 6.8ZM9 4.5v12.7M15 6.8v12.7")],
  places: [path("M4 7h10M4 12h7M4 17h6"), path("M17 20.5s-3.6-3.2-3.6-6a3.6 3.6 0 0 1 7.2 0c0 2.8-3.6 6-3.6 6Z")],
  weather: [["circle", { cx: 9, cy: 9, r: 3.4 }], path("M9 2.6v1M2.6 9h1M4.5 4.5l.7.7M13.5 4.5l-.7.7M11 19.5a3.3 3.3 0 0 1-.2-6.6 4.5 4.5 0 0 1 8.5 1.2 2.7 2.7 0 0 1 0 5.4Z")],
  clock: [["circle", { cx: 12, cy: 12, r: 9, class: "solid" }], ["path", { class: "cut", d: "M12 7v5.4l3.2 1.9" }]],
  calendar: [path("M5 6.5h14V19H5ZM8.5 4v4M15.5 4v4"), ["path", { class: "solid", d: "M5 6.5h14V10H5Z" }]],
  umbrella: [path("M4 12.5a8 8 0 0 1 16 0ZM12 12.5v5.3a2 2 0 0 0 4 0M12 4.5V3")],
  uv: [["circle", { cx: 12, cy: 12, r: 4, class: "solid" }], path("M12 3.5v1.6M12 18.9v1.6M3.5 12h1.6M18.9 12h1.6M6 6l1.1 1.1M16.9 16.9 18 18M6 18l1.1-1.1M16.9 7.1 18 6")],
  humidity: [path("M12 3.5c3.6 4.4 5.8 7.3 5.8 10.6a5.8 5.8 0 0 1-11.6 0c0-3.3 2.2-6.2 5.8-10.6Z")],
  pressure: [path("M5 17.5a8.5 8.5 0 1 1 14 0M12 13l3.5-4")],
  visibility: [path("M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12Z"), ["circle", { cx: 12, cy: 12, r: 2.6, class: "solid" }]],
  air: [path("M4 8.5c2.7-2.6 5.3-2.6 8 0s5.3 2.6 8 0M4 15.5c2.7-2.6 5.3-2.6 8 0s5.3 2.6 8 0")],
  edit: [path("M5 19h3.5L18.7 8.800l-3.5-3.5L5 15.5ZM13 7.5 16.5 11")],
  search: [["circle", { cx: 11, cy: 11, r: 6 }], path("M15.5 15.5 20 20")],
  back: [path("M14.5 5.5 8 12l6.5 6.5")],
  close: [path("M6 6l12 12M18 6 6 18")],
  bell: [path("M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15ZM10 20.5h4")],
  locate: [["circle", { cx: 12, cy: 12, r: 6 }], ["circle", { cx: 12, cy: 12, r: 1.8, class: "solid" }], path("M12 2.5V6M12 18v3.5M2.5 12H6M18 12h3.5")],
  compass: [part("needle", "M12 3.5 15.2 12H8.8Z"), ["path", { class: "solid", d: "M12 20.5 8.8 12h6.4Z" }]],
  swap: [path("M8 4v15M4.5 15.5 8 19l3.5-3.5M16 20V5M12.5 8.5 16 5l3.5 3.5")],
  plus: [path("M12 5v14M5 12h14")],
  drive: [path("M5 16.5v-4l2-5.5h10l2 5.5v4ZM5 12.5h14M6.5 16.5v2M17.5 16.5v2"), ["circle", { cx: 8.5, cy: 14.5, r: 0.9, class: "solid" }], ["circle", { cx: 15.5, cy: 14.5, r: 0.9, class: "solid" }]],
  bicycle: [["circle", { cx: 6, cy: 15.5, r: 3.5 }], ["circle", { cx: 18, cy: 15.5, r: 3.5 }], path("M6 15.5 9.5 8.5h6L18 15.5M9.5 8.5l3 7h-6M12.5 15.5l3-7M8.5 6h3M14.5 6.5h2")],
  walk: [["circle", { cx: 13, cy: 4.8, r: 1.8, class: "solid" }], path("M9.5 21l2.3-6.5L10 11.5l1.3-3.5 3 2.7 2.7.8M11.8 14.5l2.7 2.5V21M11.3 8l-3 1.5-1 3")],
  hazard: [path("M12 4 21 19.5H3Z"), path("M12 10v4.5M12 16.8v.2")],
  home: [path("M4.5 11 12 4.5l7.5 6.5M6.5 9.5V19h11V9.5")],
  work: [path("M4.5 8.5h15V19h-15ZM9 8.5V5.5h6v3M4.5 13h15")],
  star: [path("M12 4.5l2.3 4.8 5.2.7-3.8 3.6.9 5.2-4.6-2.5-4.6 2.5.9-5.2L4.5 10l5.2-.7Z")],
  road: [path("M8.5 4 5.5 20M15.5 4l3 16M12 5v2.5M12 10.5v3M12 16.5v2.5")],
  pin: [path("M12 21s-6.5-5.7-6.5-11a6.5 6.5 0 0 1 13 0c0 5.3-6.5 11-6.5 11Z"), ["circle", { cx: 12, cy: 10, r: 2, class: "solid" }]],
  download: [path("M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14")],
  straight: [path("M12 20.5V4.5M6.5 10 12 4.5 17.5 10")],
  "turn-right": [path("M7 20.5V12a3 3 0 0 1 3-3h8.5M14 4.5 18.5 9 14 13.5")],
  "slight-right": [path("M8.5 20.5V14L17 5.5M10.5 5.5H17V12")],
  uturn: [path("M16.5 20.5V9.5a4.5 4.5 0 0 0-9 0V17M3.5 13l4 4 4-4")],
  roundabout: [["circle", { cx: 12, cy: 11, r: 4.5 }], path("M12 21v-5.5M16.5 11H21M18.5 8.5 21 11l-2.5 2.5")],
};
const MIRRORED = { "turn-left": "turn-right", "slight-left": "slight-right" };

export function icon(name, { isDay = true } = {}) {
  const shape = (!isDay && { clear: "night", partly: "partly-night" }[name]) || (MIRRORED[name] ?? name);
  return s("svg", { class: "icon", viewBox: "0 0 24 24", "aria-hidden": "true" },
    s("g", MIRRORED[name] && { transform: "translate(24 0) scale(-1 1)" }, SHAPES[shape].map(([tag, props]) => s(tag, props))));
}
