// Small pieces every panel shares.
import { h } from "../dom.js";
import { DAY_NAMES, conditionName, degrees, headlineText } from "../format.js";
import { icon } from "../icons.js";

export const iconButton = (name, label, onclick, extra = {}) =>
  h("button", { class: "icon-button", type: "button", "aria-label": label, title: label, onclick, ...extra }, icon(name));
export const button = (text, onclick, primary) =>
  h("button", { class: primary ? "button button--primary" : "button", type: "button", onclick, "data-focus": text }, text);

export const panelHead = (title, onBack, ...actions) =>
  h("header", { class: "panel-head" }, onBack && iconButton("back", "Back", onBack), h("h1", { class: "panel-head__title" }, title), actions);

/** One saved thing: an icon, two lines of text and something on the right. With `onRemove`, an
 * X beside it takes it away at once. */
export function row({ key, glyph, title, detail, side, onclick, onRemove }) {
  const open = h("button", { class: "row", type: "button", "data-focus": key, onclick }, icon(glyph), h("span", { class: "row__text" }, h("span", { class: "row__title" }, title), detail && h("span", { class: "row__detail" }, detail)), side && h("span", { class: "row__side" }, side));
  return onRemove ? h("div", { class: "row-line" }, open, iconButton("close", `Remove ${title}`, onRemove, { "data-focus": `x${key}` })) : open;
}

/** A condition icon and a temperature, like "☁ 16°". Nothing at all when the weather is unknown. */
export const miniBadge = (w) =>
  w && h("span", { class: "mini-badge", "data-condition": w.condition, "aria-label": `${conditionName(w.condition, w.is_day)}, ${degrees(w.temperature)}` }, icon(w.condition, { isDay: w.is_day }), h("span", { "aria-hidden": "true" }, degrees(w.temperature)));

/** One stop of a route or plan: its name, when you are there, its weather, and an X. */
export const stopRow = ({ key, name, time, weather, onclick, onRemove }) =>
  h("li", { class: "stops__stop" },
    h(onclick ? "button" : "span", { class: "stops__name", type: onclick && "button", "data-focus": key, onclick }, h("span", { class: "row__title" }, name), time && h("span", { class: "stops__time" }, time)),
    miniBadge(weather),
    onRemove && iconButton("close", `Remove ${name}`, onRemove, { "data-focus": `x${key}` }));

export const headlineLine = (headline, subject) =>
  headline && h("p", { class: "headline-line", "data-condition": headline.kind }, icon(headline.kind), headlineText(headline, subject));

export const field = (label, input) => h("label", { class: "field" }, h("span", { class: "field__label" }, label), input);

export const days = (chosen = "0123456") =>
  h("fieldset", { class: "days" }, h("legend", { class: "field__label" }, "Days"),
    DAY_NAMES.map((name, i) => h("label", { class: "days__day" }, h("input", { class: "visually-hidden", type: "checkbox", name: "day", value: i, checked: chosen.includes(i), "aria-label": name }), h("span", { "aria-hidden": "true" }, name[0]))));

/** A panel holding one form. fields: elements with names. onSave gets the form's values. */
export function formPanel({ title, fields, action, onSave, onBack, danger }) {
  const form = h("form", { class: "form", onsubmit: (e) => {
    e.preventDefault();
    const data = new FormData(form), chosen = data.getAll("day").join("");
    const boxes = form.querySelectorAll("[name=day]");
    if (boxes.length) {
      boxes[0].setCustomValidity(chosen ? "" : "Choose at least one day.");
      if (!form.reportValidity()) return boxes[0].addEventListener("change", () => boxes[0].setCustomValidity(""), { once: true });
    }
    onSave({ ...Object.fromEntries(data), ...(boxes.length && { days: chosen }) });
  } }, fields, h("div", { class: "actions" }, h("button", { class: "button button--primary" }, action), danger));
  return { el: h("div", { class: "panel" }, panelHead(title, onBack), form) };
}
