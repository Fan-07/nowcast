import { h } from "../dom.js";

/**
 * A row of dot columns to drag across. Column: { level: 0-5, condition, tick, text }.
 * Kept across updates so dragging is never interrupted.
 */
export function createTimeline({ label, onPick }) {
  let columns = [], picked = 0, looks = "";
  const row = h("div", { class: "timeline__columns", "aria-hidden": "true" });
  const ticks = h("div", { class: "timeline__ticks", "aria-hidden": "true" });
  const slider = h("input", { class: "visually-hidden timeline__slider", type: "range", min: 0, step: 1, "aria-label": label, oninput: () => pick(+slider.value) });
  const pick = (i) => { if (i !== picked && columns[i]) onPick(i); };
  const fromPointer = (e) => {
    const box = row.getBoundingClientRect();
    pick(Math.max(0, Math.min(columns.length - 1, Math.floor(((e.clientX - box.left) / box.width) * columns.length))));
  };
  row.addEventListener("pointerdown", (e) => { row.setPointerCapture(e.pointerId); slider.focus({ preventScroll: true }); fromPointer(e); });
  row.addEventListener("pointermove", (e) => row.hasPointerCapture(e.pointerId) && fromPointer(e));

  return {
    el: h("div", { class: "timeline" }, slider, row, ticks),
    update(next, index) {
      columns = next;
      picked = index;
      const key = JSON.stringify(next);
      if (key !== looks) {
        looks = key;
        row.replaceChildren(...next.map((c) => h("span", { class: "timeline__column", "data-level": c.level, "data-condition": c.condition })));
        ticks.replaceChildren(...next.map((c) => h("span", { class: "timeline__tick" }, c.tick && h("span", null, c.tick))));
      }
      [...row.children].forEach((el, i) => el.toggleAttribute("data-picked", i === index));
      slider.max = next.length - 1;
      slider.value = index;
      slider.setAttribute("aria-valuetext", next[index]?.text ?? "");
    },
  };
}

/** Dots to light for a chance of rain; anything wet shows at least one. */
export const level = (chance, wet) => Math.max(wet ? 1 : 0, Math.min(5, Math.round((chance ?? 0) / 20)));
