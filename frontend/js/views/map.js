import { h } from "../dom.js";
import { spotLabel } from "../format.js";

// Leaflet map: shows every spot, clicking the map offers to pin a new one.
export function spotMap(el, actions) {
  const L = window.L;
  const map = L.map(el, { zoomControl: true }).setView([20, 0], 2);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const layer = L.layerGroup().addTo(map);
  let cityId = null;

  map.on("click", (e) => {
    const name = h("input", { type: "text", placeholder: "Name (optional)", maxlength: 60 });
    const form = h("form", { class: "pin-form", onSubmit: (ev) => {
      ev.preventDefault();
      map.closePopup();
      actions.addPin({ name: name.value, latitude: e.latlng.lat, longitude: e.latlng.lng });
    } }, name, h("button", { type: "submit", class: "button--primary" }, "Pin spot"));
    L.popup().setLatLng(e.latlng).setContent(form).openOn(map);
    name.focus();
  });

  return {
    update(state) {
      layer.clearLayers();
      const spots = state.overview?.spots.map((row) => row.spot) ?? [];
      for (const spot of spots) {
        const selected = spot.id === state.selectedId;
        L.circleMarker([spot.latitude, spot.longitude], {
          radius: selected ? 9 : 6,
          weight: selected ? 3 : 1,
          className: `marker marker--${spot.kind}${selected ? " marker--selected" : ""}`,
        })
          .bindTooltip(spotLabel(spot))
          .on("click", () => actions.selectSpot(spot.id))
          .addTo(layer);
      }
      if (state.city && state.city.id !== cityId && spots.length) {
        cityId = state.city.id;
        map.fitBounds(L.latLngBounds(spots.map((s) => [s.latitude, s.longitude])).pad(0.3));
      }
    },
  };
}
