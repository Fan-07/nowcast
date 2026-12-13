// Maps are painted by their own engines, so they read their colours from styles/tokens.css.
export function readPalette() {
  const css = getComputedStyle(document.documentElement);
  const token = (name) => css.getPropertyValue(`--${name}`).trim();
  return {
    weather: (condition) => token(`weather-${condition.replace("_", "-")}`),
    land: token("map-land"), water: token("map-water"), park: token("map-park"), building: token("map-building"),
    road: token("map-road"), highway: token("map-highway"), border: token("map-border"),
    label: token("map-label"), labelStrong: token("map-label-strong"),
    ghost: token("map-ghost"), traffic: { slow: token("signal-amber"), jam: token("signal-crimson") },
  };
}
