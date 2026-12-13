import { s } from "./dom.js";

const path = (d) => ["path", { d }];
const CLOUD = path("M7 17.5a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.6 1.3A3.4 3.4 0 0 1 17 17.5Z");
const HIGH_CLOUD = path("M7 14a3.6 3.6 0 0 1-.3-7.2A5.2 5.2 0 0 1 16.8 8 3.1 3.1 0 0 1 17 14Z");

// Filled shapes carry class "solid"; everything else is drawn with a line.
const SHAPES = {
  clear: [["circle", { cx: 12, cy: 12, r: 4.5, class: "solid" }], path("M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4")],
  night: [["path", { class: "solid", d: "M19.5 14.2A8 8 0 0 1 9.8 4.5a8 8 0 1 0 9.7 9.7Z" }]],
  partly: [["circle", { cx: 8.5, cy: 8, r: 3.2, class: "solid" }], path("M9.5 19a3.6 3.6 0 0 1-.3-7.2 5 5 0 0 1 9.5 1.2 3 3 0 0 1 .1 6Z")],
  cloudy: [["path", { class: "solid", d: CLOUD[1].d }]],
  fog: [path("M4 8h16M6.5 12h11M4 16h16")],
  wind: [path("M3 9h11a2.8 2.8 0 1 0-2.8-2.8M3 13h15a2.8 2.8 0 1 1-2.8 2.8M3 17h7")],
  rain: [HIGH_CLOUD, path("M8 17l-1 3M12.5 17l-1 3M17 17l-1 3")],
  heavy_rain: [["path", { class: "solid", d: HIGH_CLOUD[1].d }], path("M7 16.5l-1.6 5M11 16.5l-1.6 5M15 16.5l-1.6 5M19 16.5l-1.6 5")],
  snow: [path("M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5")],
  storm: [HIGH_CLOUD, ["path", { class: "solid", d: "M13 11l-4.5 6H12l-1.5 5 5-6.5H12Z" }]],
  search: [["circle", { cx: 11, cy: 11, r: 6 }], path("M15.5 15.5 20 20")],
  back: [path("M14.5 5.5 8 12l6.5 6.5")],
  close: [path("M6 6l12 12M18 6 6 18")],
  bell: [path("M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15ZM10 20.5h4")],
  locate: [["circle", { cx: 12, cy: 12, r: 6 }], ["circle", { cx: 12, cy: 12, r: 1.8, class: "solid" }], path("M12 2.5V6M12 18v3.5M2.5 12H6M18 12h3.5")],
  swap: [path("M8 4v15M4.5 15.5 8 19l3.5-3.5M16 20V5M12.5 8.5 16 5l3.5 3.5")],
  plus: [path("M12 5v14M5 12h14")],
  home: [path("M4.5 11 12 4.5l7.5 6.5M6.5 9.5V19h11V9.5")],
  work: [path("M4.5 8.5h15V19h-15ZM9 8.5V5.5h6v3M4.5 13h15")],
  star: [path("M12 4.5l2.3 4.8 5.2.7-3.8 3.6.9 5.2-4.6-2.5-4.6 2.5.9-5.2L4.5 10l5.2-.7Z")],
  road: [path("M8.5 4 5.5 20M15.5 4l3 16M12 5v2.5M12 10.5v3M12 16.5v2.5")],
  pin: [path("M12 21s-6.5-5.7-6.5-11a6.5 6.5 0 0 1 13 0c0 5.3-6.5 11-6.5 11Z"), ["circle", { cx: 12, cy: 10, r: 2, class: "solid" }]],
  straight: [path("M12 20.5V4.5M6.5 10 12 4.5 17.5 10")],
  "turn-right": [path("M7 20.5V12a3 3 0 0 1 3-3h8.5M14 4.5 18.5 9 14 13.5")],
  "slight-right": [path("M8.5 20.5V14L17 5.5M10.5 5.5H17V12")],
  uturn: [path("M16.5 20.5V9.5a4.5 4.5 0 0 0-9 0V17M3.5 13l4 4 4-4")],
  roundabout: [["circle", { cx: 12, cy: 11, r: 4.5 }], path("M12 21v-5.5M16.5 11H21M18.5 8.5 21 11l-2.5 2.5")],
};
const MIRRORED = { "turn-left": "turn-right", "slight-left": "slight-right" };

export function icon(name, { isDay = true } = {}) {
  const shape = name === "clear" && !isDay ? "night" : (MIRRORED[name] ?? name);
  return s("svg", { class: "icon", viewBox: "0 0 24 24", "aria-hidden": "true" },
    s("g", MIRRORED[name] && { transform: "translate(24 0) scale(-1 1)" }, SHAPES[shape].map(([tag, props]) => s(tag, props))));
}
