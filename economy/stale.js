// Shows a "newer official data may exist" notice from the day after the
// announced release date. The text is written by data/stale.py and is true on
// any day; this only decides whether it is seen.
(function () {
  "use strict";
  var today = new Date().toISOString().slice(0, 10);
  document.querySelectorAll(".stale-note[hidden]").forEach(function (note) {
    if (today > note.dataset.due) note.hidden = false;
  });
})();
