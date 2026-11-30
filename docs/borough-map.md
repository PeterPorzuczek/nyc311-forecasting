# Borough map geometry

Source: NYC Department of City Planning, Borough Boundaries (water areas excluded), release 26c, fetched 2026-11-29 from https://data.cityofnewyork.us/resource/gthc-hcne.geojson. Dataset metadata: https://data.cityofnewyork.us/City-Government/Borough-Boundaries/gthc-hcne.

The five MultiPolygon features were simplified with a 0.00010-degree Douglas–Peucker tolerance, keeping rings with fewer than four simplified coordinates intact. Coordinates were rounded to six decimals. Rings were oriented for d3-geo and projected with `geoMercator().fitExtent([[26,22],[774,618]], collection)` using D3 7.9.0, then converted to two-decimal SVG paths with `geoPath`. These paths, projected centroids and bounds are bundled in `nyc311/frontend/boroughs.mjs`.

The browser fits these vectors to the available drawing area. Circle areas represent forecast counts aggregated over a borough; their centers are geometric anchors, not predicted request locations. UNKNOWN is never assigned to a location. All forecast quantities and publication dates come from the live run API, independently of the geometry.

To update the boundaries, use the official five-feature shoreline dataset, repeat the projection, verify all five borough keys/bounds and visually inspect the map at desktop and mobile widths. No online geometry or basemap fetch happens in production.
