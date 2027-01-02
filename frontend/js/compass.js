// Which way the phone points, from its own compass. Not every device has one.

const rad = (d) => (d * Math.PI) / 180;

/** Degrees from north for the way you look past the top of the screen, whether the phone lies flat
 * or is held upright. Angles as the browser gives them; `screen` is how far the page is turned. */
export function headingOf({ alpha, beta, gamma }, screen = 0) {
  const [a, b, g, s] = [alpha, beta, gamma, screen].map(rad);
  const right = [Math.cos(a) * Math.cos(g) - Math.sin(a) * Math.sin(b) * Math.sin(g), Math.sin(a) * Math.cos(g) + Math.cos(a) * Math.sin(b) * Math.sin(g)];
  const top = [-Math.sin(a) * Math.cos(b), Math.cos(a) * Math.cos(b)];
  const back = [-Math.cos(a) * Math.sin(g) - Math.sin(a) * Math.sin(b) * Math.cos(g), -Math.sin(a) * Math.sin(g) + Math.cos(a) * Math.sin(b) * Math.cos(g)];
  const [east, north] = [0, 1].map((i) => top[i] * Math.cos(s) + right[i] * Math.sin(s) + back[i]);
  return ((Math.atan2(east, north) * 180) / Math.PI + 360) % 360;
}

/** Calls onTurn(degrees) whenever the phone turns. */
export function watchCompass(onTurn) {
  const turned = (e) => {
    const screen = window.screen.orientation?.angle ?? 0;
    if (e.webkitCompassHeading != null) onTurn((e.webkitCompassHeading + screen) % 360); // iPhone
    else if (e.absolute && e.alpha != null) onTurn(headingOf(e, screen));
  };
  addEventListener("ondeviceorientationabsolute" in window ? "deviceorientationabsolute" : "deviceorientation", turned);
}

/** iPhones only share the compass after a question, and only ask it while you are pressing something. */
export const askCompass = () => window.DeviceOrientationEvent?.requestPermission?.().catch(() => {});
