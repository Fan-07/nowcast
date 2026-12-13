import { h, mount } from "../dom.js";
import { cityLabel } from "../format.js";

// Search for a city, or switch to one chosen before.
export function cityPicker(el, actions) {
  const input = h("input", { type: "search", placeholder: "Search for a city", "aria-label": "Search for a city" });
  const results = h("ul", { class: "city-results", hidden: true });
  const saved = h("select", { "aria-label": "Saved cities", onChange: () => {
    const city = savedCities.find((c) => String(c.id) === saved.value);
    if (city) actions.selectCity(city);
  } });
  let savedCities = [];
  let timer;

  async function search() {
    const q = input.value.trim();
    if (q.length < 2) return mount(results), (results.hidden = true);
    try {
      const hits = await actions.searchCities(q);
      mount(results, hits.length ? hits.map((c) => h("li", {}, h("button", { type: "button", onClick: () => {
        input.value = "";
        results.hidden = true;
        actions.selectCity(c);
      } }, cityLabel(c)))) : h("li", { class: "muted" }, "No matches"));
    } catch (e) {
      mount(results, h("li", { class: "error" }, e.message));
    }
    results.hidden = false;
  }

  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 300); });
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") results.hidden = true; });
  mount(el, input, results, saved);

  return {
    update(state) {
      savedCities = state.cities;
      saved.hidden = state.cities.length === 0;
      mount(saved,
        h("option", { value: "", disabled: true, selected: !state.city }, "Saved cities"),
        state.cities.map((c) => h("option", { value: c.id, selected: state.city?.id === c.id }, cityLabel(c))),
      );
    },
  };
}
