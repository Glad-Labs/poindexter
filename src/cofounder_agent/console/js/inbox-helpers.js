/* ══════════════════════════════════════════════════════════════
   Action Inbox merge — pure helper (window.PXInbox)
   ──────────────────────────────────────────────────────────────
   "Needs you" is one list fed by four loaders on their own timers:
   approvals (5 min), social, gates and media (60 s). Each may only
   touch its own rows. The approvals loader used to set the whole
   list, so on page load and every five minutes it wiped the other
   three kinds until their next poll: "2 need attention" with four
   more videos waiting (2026-12-24).

   Kept out of app.jsx so the node:test + vm suite runs the real
   logic with no DOM.
   ══════════════════════════════════════════════════════════════ */
(function () {
  // One fixed order, so a card does not jump when some other kind reloads.
  const ORDER = ['gate', 'approve', 'media', 'social'];
  const rank = (i) => {
    const at = ORDER.indexOf(i.kind);
    return at === -1 ? ORDER.length : at;
  };

  // The list with every row of `kind` swapped for `rows`; the rest untouched.
  function replaceKind(list, kind, rows) {
    const others = (list || []).filter((i) => i.kind !== kind);
    return [...others, ...(rows || [])].sort((a, b) => rank(a) - rank(b));
  }
  window.PXInbox = { replaceKind };
})();
