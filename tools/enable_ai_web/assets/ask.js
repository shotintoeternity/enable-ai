/* Bring the answer in as it is written, for readers whose browser can.

   The page this runs on is already complete and already correct without it. Without
   JavaScript the document carries a `meta refresh` and the whole page comes back every four
   seconds with the answer as far as it has got; with JavaScript, this asks for the same
   fragment once a second and swaps it in, so words appear roughly as the model writes them.

   That is the whole of the enhancement. There is no router, no framework and no state here:
   the server renders the answer region, this replaces one element with it, and the two can
   never disagree because there is only one renderer. docs/WEB_INTERFACE.md records why the
   no-JavaScript rule was relaxed this far and no further.

   Every byte is served by the hub. Nothing here fetches from anywhere but this origin. */

(function () {
  "use strict";

  var region = document.getElementById("answer");
  if (!region || !window.fetch) {
    // No fetch means an older browser than this enhancement targets. The meta refresh is
    // left in place and the page behaves exactly as it does with scripting switched off.
    return;
  }

  var search = window.location.search;
  if (!new URLSearchParams(search).get("q")) {
    return;
  }

  // There is no meta refresh to cancel: the server puts it inside <noscript>, so a browser
  // running this script never parsed one.
  //
  // This used to remove the tag and a comment here claimed that cancelled the pending reload.
  // It does not. A meta refresh is acted on when parsed, and removing the element afterwards
  // changes nothing -- so every answer page reloaded every four seconds, script or no script,
  // for as long as the grounded pass ran. The fix belonged in the markup rather than here.

  var INTERVAL_MS = 1000;
  var MAX_FAILURES = 5;
  var failures = 0;

  function poll() {
    // The whole query string, not just the question. A follow-up is identified by the turn it
    // answers as well as by its words, so dropping `after` and `on` here would poll a
    // different record from the one the page is showing -- and would start a second answer.
    fetch("/ask.json" + search, {
      headers: { Accept: "application/json" },
      cache: "no-store"
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("status " + response.status);
        }
        return response.json();
      })
      .then(function (payload) {
        failures = 0;
        if (typeof payload.html === "string") {
          region.innerHTML = payload.html;
        }
        if (!payload.done) {
          window.setTimeout(poll, INTERVAL_MS);
        }
      })
      .catch(function () {
        // A hub on a weak radio drops requests. Retrying is right; retrying forever is not,
        // because a reader staring at a stale answer should get the page's own reload back.
        failures += 1;
        if (failures >= MAX_FAILURES) {
          window.location.reload();
          return;
        }
        window.setTimeout(poll, INTERVAL_MS * 2);
      });
  }

  window.setTimeout(poll, INTERVAL_MS);
})();
