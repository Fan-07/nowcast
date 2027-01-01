import { api } from "./api.js";
import { headlineText } from "./format.js";

// Browser notifications and the chime. Each alert is announced once, across tabs and reloads.
const NOTIFIED = "nowcast.notified", CHIMED = "nowcast.chimed", CHIME = "nowcast.chime";
const SOON_SECONDS = 3600; // alerts this close are urgent: they chime and stay on screen
const CHIME_WITHIN_SECONDS = 120; // a chime for old news would only confuse
let audio;

// Inside the Android app there is no browser push: the app shows alerts itself, and checks for
// new ones in the background while it is closed.
const inApp = () => window.NowcastApp;

export const notificationState = () =>
  inApp() ? inApp().notificationState() : !window.isSecureContext ? "insecure" : "Notification" in window ? Notification.permission : "unsupported";
export const chimeOn = () => localStorage.getItem(CHIME) === "on";

export async function enableNotifications() {
  if (inApp() && notificationState() === "default") await new Promise((done) => { window.nowcastAllowed = done; inApp().askNotifications(); });
  else if (notificationState() === "default") await Notification.requestPermission();
  await enablePush();
}

const fromBase64 = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

/** Alerts with the app closed: asks the browser's push service for an address and hands it to the server. */
export async function enablePush() {
  if (inApp()) return notificationState() === "granted" && inApp().watchAlerts();
  if (notificationState() !== "granted" || !("serviceWorker" in navigator) || !("PushManager" in window)) return false;
  try {
    const worker = await navigator.serviceWorker.ready;
    let subscription = await worker.pushManager.getSubscription();
    if (!subscription) {
      const { key } = await api.pushKey();
      subscription = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: fromBase64(key) });
    }
    await api.pushOn(subscription.toJSON());
    return true;
  } catch {
    return false; // the page still shows alerts while it is open
  }
}

/** Call from a click: browsers only allow sound after one. */
export function setChime(on) {
  localStorage.setItem(CHIME, on ? "on" : "off");
  if (on) playChime();
}

export async function playChime() {
  try {
    audio ??= new AudioContext();
    await audio.resume();
    [880, 1174.7].forEach((frequency, i) => {
      const at = audio.currentTime + i * 0.18, tone = audio.createOscillator(), volume = audio.createGain();
      tone.frequency.value = frequency;
      volume.gain.setValueAtTime(0.0001, at);
      volume.gain.exponentialRampToValueAtTime(0.25, at + 0.02);
      volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.6);
      tone.connect(volume).connect(audio.destination);
      tone.start(at);
      tone.stop(at + 0.65);
    });
  } catch {
    // No sound available; the banner and notification still show.
  }
}

const idOf = (a) => `${a.id}:${a.created_at}`;

/** The alerts no tab has handled yet, now marked as handled by this one. */
function claim(key, alerts) {
  const done = JSON.parse(localStorage.getItem(key) ?? "[]");
  const fresh = alerts.filter((a) => !done.includes(idOf(a)));
  if (fresh.length) localStorage.setItem(key, JSON.stringify([...done, ...fresh.map(idOf)].slice(-100)));
  return fresh;
}

const urgent = (a) => a.headline.starts_at - a.created_at < SOON_SECONDS || a.headline.severity > 1;

/** With several tabs open, each announcement is made by a tab that is actually able to make it. */
export function announce(alerts) {
  if (notificationState() === "granted") {
    for (const a of claim(NOTIFIED, alerts)) {
      if (inApp()) { inApp().notify(headlineText(a.headline, a.subject), a.label, `nowcast-${idOf(a)}`); continue; }
      const n = new Notification(headlineText(a.headline, a.subject), { body: a.label, tag: `nowcast-${idOf(a)}`, requireInteraction: urgent(a) });
      n.onclick = () => { window.focus(); n.close(); };
    }
  }
  const canPlay = audio?.state === "running" || navigator.userActivation?.hasBeenActive;
  const recent = alerts.filter((a) => urgent(a) && Date.now() / 1000 - a.created_at < CHIME_WITHIN_SECONDS);
  if (chimeOn() && canPlay && claim(CHIMED, recent).length) playChime();
}
