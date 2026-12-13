// Wires the store, the API and the views together. Business rules live on the server.
import { api } from "./api.js";
import { chime, notifications } from "./notify.js";
import { createStore } from "./state.js";
import { alertBanners } from "./views/alert-banners.js";
import { consensusFeed } from "./views/consensus-feed.js";
import { planTimeline } from "./views/plan-timeline.js";
import { spotGrid } from "./views/spot-grid.js";
import { topBar } from "./views/top-bar.js";

const POLL_MS = 60_000; // a fallback; the live stream announces every update
const store = createStore({
  city: null, cities: [], overview: null, selectedId: null, detail: null, status: null,
  plan: null, alerts: [], error: null, refreshing: false, live: null,
  chime: chime.enabled(), notificationPermission: notifications.permission(),
});

async function attempt(fn) {
  try {
    await fn();
    if (store.get().error) store.set({ error: null });
    return true;
  } catch (e) {
    store.set({ error: e.message });
    return false;
  }
}

async function loadDetail() {
  const id = store.get().selectedId;
  store.set({ detail: id ? await api.spot(id) : null });
}

async function loadAll() {
  const [overview, cities, status, alerts] = await Promise.all([
    api.overview(), api.cities(), api.status(), api.alerts(),
  ]);
  const ids = overview.spots.map((r) => r.spot.id);
  let { selectedId } = store.get();
  if (!ids.includes(selectedId)) selectedId = ids[0] ?? null;
  const plan = overview.city ? await api.plan() : null;
  store.set({ city: overview.city, overview, cities, status, alerts, plan, selectedId });
  await loadDetail();
}

let reloadTimer;
function reloadSoon() {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(() => attempt(loadAll), 250);
}

function receiveAlert(alert) {
  const { alerts } = store.get();
  if (!alerts.some((a) => a.id === alert.id)) store.set({ alerts: [alert, ...alerts] });
  notifications.show(alert);
  if (store.get().chime) chime.play();
}

const actions = {
  searchCities: (q) => api.searchCities(q),
  selectCity: (choice) => attempt(async () => {
    await api.selectCity(choice);
    store.set({ selectedId: null, plan: null });
    await loadAll();
  }),
  addPin: (pin) => attempt(async () => {
    const spot = await api.addPin(pin);
    store.set({ selectedId: spot.id });
    await loadAll();
  }),
  selectSpot: (id) => attempt(async () => {
    store.set({ selectedId: id });
    await loadDetail();
  }),
  refresh: () => attempt(async () => {
    store.set({ refreshing: true });
    try {
      await api.refresh();
      await loadAll();
    } finally {
      store.set({ refreshing: false });
    }
  }),
  simulate: () => attempt(async () => {
    receiveAlert(await api.simulateShift()); // the stream delivers it too; duplicates are ignored
    store.set({ plan: await api.plan() });
  }),
  addStop: (stop) => attempt(async () => store.set({ plan: await api.addStop(stop) })),
  editStop: (id, stop) => attempt(async () => store.set({ plan: await api.editStop(id, stop) })),
  deleteStop: (id) => attempt(async () => store.set({ plan: await api.deleteStop(id) })),
  dismissAlert: (id) => attempt(async () => {
    await api.dismissAlert(id);
    store.set({ alerts: store.get().alerts.filter((a) => a.id !== id) });
  }),
  enableNotifications: async () => {
    if (notifications.supported()) await notifications.request();
    store.set({ notificationPermission: notifications.permission() });
  },
  setChime: (on) => {
    chime.setEnabled(on);
    store.set({ chime: on });
    if (on) chime.play();
  },
};

const view = (name) => document.querySelector(`[data-view="${name}"]`);
const views = [
  topBar(view("top-bar"), actions),
  alertBanners(view("alert-banners"), actions),
  spotGrid(view("spot-grid"), actions),
  planTimeline(view("plan-timeline"), actions),
  consensusFeed(view("consensus-feed"), actions),
];
store.subscribe((state) => views.forEach((v) => v.update(state)));
views.forEach((v) => v.update(store.get()));

api.subscribe({
  onAlert: receiveAlert,
  onUpdate: reloadSoon,
  onOpen: () => { store.set({ live: true }); reloadSoon(); },
  onError: () => store.set({ live: false }),
});
attempt(loadAll);
setInterval(() => attempt(loadAll), POLL_MS);
