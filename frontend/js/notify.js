// Browser notifications and the optional chime. No server calls and no DOM rendering here.

const CHIME_KEY = "nowcast.chime";

export const chime = {
  enabled: () => localStorage.getItem(CHIME_KEY) !== "off",
  setEnabled: (on) => localStorage.setItem(CHIME_KEY, on ? "on" : "off"),
  play() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    [880, 660].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const start = ctx.currentTime + i * 0.22;
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.25, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.2);
      osc.connect(gain).connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.21);
    });
    setTimeout(() => ctx.close(), 800);
  },
};

export const notifications = {
  supported: () => "Notification" in window,
  permission: () => ("Notification" in window ? Notification.permission : "unsupported"),
  request: () => Notification.requestPermission(),
  show(alert) {
    if (this.permission() !== "granted") return;
    const n = new Notification(alert.title, {
      body: alert.body,
      tag: `nowcast-${alert.id}`,
      requireInteraction: true,
    });
    n.onclick = () => { window.focus(); n.close(); };
  },
};
