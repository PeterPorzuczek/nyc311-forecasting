# Shareable forecast routes and Tomorrow in History

User request: Tomorrow must also be visible in History; date and Tomorrow views need shareable URLs.

History's calendar includes published target dates through New York tomorrow. Add a visible Tomorrow shortcut with its date and publication availability; choosing it opens that fixed date in History, including its collapsed map and same-day observation status. Label this selection Tomorrow's forecast rather than Past forecast. Unpublished days remain unavailable.

Routes: `/tomorrow` dynamically selects the next New York day; `/forecast/YYYY-MM-DD` selects that fixed date even as time passes. `/` keeps the existing local borough preference on entry and normalizes to `/tomorrow`; `/history` opens the default historical date. Explicit shared routes override recipient local preferences. Query parameters `borough`, `category`, and `run` preserve the current filters and explicitly selected publication. Browser Back/Forward restore the URL state, including while requests are pending; refresh and direct entry work on the server.

Invalid dates/filters and unavailable date/version links show an explicit unavailable state without substituting a different forecast or silently changing the URL. Automatic refresh must not create new navigation entries. Existing midnight safety, map/table coupling, orange date availability, keyboard support and all36full rows remain.

Approaches: use native History API with a narrow server SPA route allowlist rather than hash URLs or a new router dependency. Date links default to the latest published version unless an explicit run is present. Retain only existing API/calendar metadata and read-only frontend deployment; trigger nyc311-front only. These implementation choices follow the explicit request and existing frontend workflow.
