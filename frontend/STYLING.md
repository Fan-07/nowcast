# Restyling Nowcast

Change files in `styles/` only. Scripts output class names and `data-` attributes, and never set a
style. `uv run pytest` fails if that stops being true, or if a raw colour appears outside `tokens.css`.

- `styles/tokens.css`: every colour, font, size and radius. Most changes start and end here. The map
  reads its colours from the `--map-*` and `--weather-*` tokens too.
- `styles/layout.css`: where the panel, headline and buttons sit, on phones and wide screens.
- `styles/components/`: one file per component.

## Hooks

| Hook | Values |
|---|---|
| `body[data-view]` | `home`, `find`, `place`, `route`, `drive`, `alerts` and the forms |
| `data-condition` | `clear`, `partly`, `cloudy`, `fog`, `wind`, `rain`, `heavy_rain`, `snow`, `storm` |
| `.badge` with `data-kind` | what a map label marks: a place, a stop, or a change in the weather |
| `.timeline` columns with `data-level` | `0` to `5` lit dots |
| `body[data-busy]` | present while something is saving |

## Keep

- Weather shown by an icon or word as well as colour.
- A visible `:focus-visible` outline, and the reduced-motion rules in `base.css`.
- The map credit, which the data licences require.
