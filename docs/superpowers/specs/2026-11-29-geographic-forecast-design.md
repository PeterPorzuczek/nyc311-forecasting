# Geographic forecast and request type filter

The user approved the interactive SVG map with a visible Request type selector and explicitly requested deployment. Implement it in the existing Tomorrow view using live run data. History remains accessible, with the existing date/version navigation and observed status rules.

- Use sourced NYC DCP 26c borough geometry, projected using d3-geo offline. Bundle vector paths locally; no map tiles, network geocoding, browser map dependencies or illustrative request points.
- Show five borough totals as proportional circles with exact numeric labels. UNKNOWN counts stay outside the map and remain included in the NYC total. Missing, duplicated or invalid group data must not become zero or an apparently complete total.
- A visible Request type selector supports All and the six existing model groups. Selecting a category keeps all five boroughs visible; selecting a borough changes its profile while retaining the category and city comparison. With All types, a selected borough may zoom into its boundary with a city inset.
- Default to All types and the existing remembered location. Category clicks and the selector share one state. Category state survives switching to History and back; History keeps its existing all-category interpretation and does not display the map filter.
- The Tomorrow profile, map, city total and checked weekday comparison must use the same category. Full results always contains all 36 rows, initially collapsed and collapsed on date changes, below Same weekday history. Model/publication details remain secondary.
- Retain exact New York tomorrow, midnight invalidation, retry, race protection, mobile cards, keyboard access and reduced motion. Responsive map labels must not overlap or clip at 320–1280px; put the legend outside the map drawing area.
- Deploy only nyc311-front after tests and independent review. Do not run fetch/model or mutate production data.

The chosen design combines a geographic overview with a scoped profile. A static map would not support filtering; a street heatmap would imply spatial precision absent from borough-level forecasts. The preview used a fixed data snapshot; production must never import those forecast values or fixed dates.
