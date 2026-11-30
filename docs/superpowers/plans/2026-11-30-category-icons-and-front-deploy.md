# Category icons and frontend deployment

User request: display saved model evidence when present, give every request category an icon, keep Other requests last, and deploy the frontend.

Design: retain the prepared model audit UI and read-only database joins. Use six distinct local SVG line icons beside category names in the map, summary, full results and diagnostics. Keep text labels and the native accessible filter; show the selected icon beside that control. Pin Other last in every category list, retaining the existing order/ranking of the remaining categories. Preserve mobile cards, desktop tables and Apache prefix compatibility.

Execute inline using executing-plans and one fresh review of the category changes and integration. Reuse feat/model-decision-details. The user's deployment instruction supersedes the earlier plan's no-Jenkins constraint for the frontend job only.

1. Add browser regressions for icons, Other-last ordering, map filtering, saved audit evidence and mobile widths. Watch the new checks fail before implementation.
2. Add the shared SVG renderer, category order and safe DOM integration; register the asset. Verify Node, native-Mongo presentation tests, browser layouts and gateway adapter compatibility.
3. Review the completed delta, commit, update/merge PR 10 and deploy the exact merged app revision with nyc311-front. Verify the live HTTPS route, real saved audit data, icons/order and responsive layout. Leave fetch/model/seed and gateway configuration untouched.

Review focus: missing/legacy audit records, decorative accessible SVGs and safe unknown labels, ordering with large Other counts, full-results and diagnostic grouping, prefixed module loading, mobile wrapping and filter synchronization.

Ledger: artifacts/category-icons-progress.md.
