# History map and calendar

User request: add a collapsed map immediately below Requests by category in History, with its request type filter updating the category table; replace the historical date select with a monthly calendar that navigates across years and highlights dates with published forecasts in orange.

Use the existing SVG component and shared borough/category state. Move its single DOM root between Tomorrow and a History details section. History map labels refer to the selected historical forecast, and its comparison shows same-day observations with their existing admission/provisional status. Filtering also scopes the History summary; a visible reset beside the table restores all categories. Full results always retains all36rows.

Use a native popover containing a Monday-first monthly calendar. Month arrows cross December/January, available dates are orange and selectable, unavailable dates are disabled. The selected day is additionally outlined and marked for assistive technology. Include Escape/outside dismissal, focus restoration, keyboard navigation and a legend. Existing adjacent-publication buttons remain. Only dates from the existing historical calendar API are selectable; no inferred observations, new backend data or dependencies.

Approach: reuse one map instead of duplicating rendering/state; custom month grid rather than a native date input, because the latter cannot reliably color available days. Use existing English product copy and light/dark palette. These implementation choices follow the explicit requested behavior.

Preserve exact NY tomorrow, request cancellation, refresh failure handling, version selection, mobile cards and collapsed full results. Publish through the front job only under the ongoing frontend deployment authorization.
