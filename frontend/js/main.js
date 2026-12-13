// Wires the store, the API and the views together. Business rules live on the server.
import { api } from "./api.js";
import { createStore } from "./state.js";
import { cityPicker } from "./views/city-picker.js";
import { spotMap } from "./views/map.js";
import { spotList } from "./views/spot-list.js";
import { spotDetail } from "./views/spot-detail.js";
import { statusBar } from "./views/status-bar.js";

const POLL_MS = 30_000;
const store = createStore({
  city: null, cities: [], overview: null, selectedId: null, detail: null, status: null, error: null,
});

async function attempt(fn) {
  try {
    await fn();
    if (store.get().error) store.set({ error: null });
  } catch (e) {
    store.set({ error: e.message });
  }
}

async function loadDetail() {
  const id = store.get().selectedId;
  store.set({ detail: id ? await api.spot(id) : null });
}

async function loadAll() {
  const [overview, cities, status] = await Promise.all([api.overview(), api.cities(), api.status()]);
  const ids = overview.spots.map((r) => r.spot.id);
  let { selectedId } = store.get();
  if (!ids.includes(selectedId)) selectedId = ids[0] ?? null;
  store.set({ city: overview.city, overview, cities, status, selectedId });
  await loadDetail();
}

const actions = {
  searchCities: (q) => api.searchCities(q),
  selectCity: (choice) => attempt(async () => {
    await api.selectCity(choice);
    store.set({ selectedId: null });
    await loadAll();
  }),
  addPin: (pin) => attempt(async () => {
    const spot = await api.addPin(pin);
    store.set({ selectedId: spot.id });
    await loadAll();
  }),
  deleteSpot: (id) => attempt(async () => {
    await api.deleteSpot(id);
    await loadAll();
  }),
  selectSpot: (id) => attempt(async () => {
    store.set({ selectedId: id });
    await loadDetail();
  }),
  refresh: () => attempt(async () => {
    await api.refresh();
    setTimeout(() => attempt(loadAll), 3000);
  }),
};

const view = (name) => document.querySelector(`[data-view="${name}"]`);
const views = [
  cityPicker(view("city-picker"), actions),
  spotMap(view("map"), actions),
  spotList(view("spot-list"), actions),
  spotDetail(view("spot-detail"), actions),
  statusBar(view("status-bar"), actions),
];
store.subscribe((state) => views.forEach((v) => v.update(state)));
views.forEach((v) => v.update(store.get()));

attempt(loadAll);
setInterval(() => attempt(loadAll), POLL_MS);
