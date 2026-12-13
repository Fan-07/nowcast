// h("p", { class: "quiet", onclick }, "text", child): text is always inserted as text, never HTML.
const SVG = "http://www.w3.org/2000/svg";
function build(el, props, children) {
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(Infinity).filter((c) => c != null && c !== false));
  return el;
}
export const h = (tag, props, ...children) => build(document.createElement(tag), props, children);
export const s = (tag, props, ...children) => build(document.createElementNS(SVG, tag), props, children);

/** Replace a slot's content, keeping focus and opened details (matched by data-focus). */
export function fill(slot, ...children) {
  const key = slot.contains(document.activeElement) ? document.activeElement.dataset.focus : null;
  const open = [...slot.querySelectorAll("details[open]")].map((d) => d.dataset.focus);
  slot.replaceChildren(...children.flat(Infinity).filter(Boolean));
  for (const d of slot.querySelectorAll("details")) d.open = open.includes(d.dataset.focus);
  if (key) slot.querySelector(`[data-focus="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}
