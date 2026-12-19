# Exports are rendered in the browser and uploaded to the backend

Charts are drawn with D3 as SVG in the browser. When a Facilitator presses Export, the browser serializes the SVGs it has already drawn and posts them to the backend, which writes `report.html`, the individual `*.svg` files and `scores.csv` to the data directory. We chose this so there is only one chart implementation: exported charts look exactly like the ones on screen, and changes to ellipses, quadrant shading or labels never have to be made twice.

## Considered Options

- **Re-render on the backend with matplotlib**: rejected because two chart implementations would drift apart in appearance and behaviour.
- **Headless-browser rendering on the backend**: rejected as too heavy for a tool that runs from one laptop.
- **Store exports in SQLite**: rejected; exports are files meant to be opened and shared directly.

## Consequences

- Exporting needs a Facilitator's browser to be open on the Results Stage. The backend cannot produce an export by itself.
- The backend has to treat uploaded SVG as untrusted input: check it is SVG and sanitize it before embedding it in `report.html`.
