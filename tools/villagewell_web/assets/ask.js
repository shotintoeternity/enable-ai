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
  var shown = null;

  // Found on an iPhone, 23 December 2026: the region was replaced every second for as long as
  // the books were being searched, which is minutes, and the player went with it -- reset
  // under the reader's thumb, again and again. So nothing is replaced unless it changed, the
  // player that is there is kept when the new region has the same one, and a fold the reader
  // opened stays open.
  function swap(html) {
    var typing = region.querySelector("form.followup");
    // Someone typing a follow-up keeps their keyboard: the page waits until they stop.
    if (typing && typing.contains(document.activeElement)) {
      return false;
    }
    var player = region.querySelector("audio.hear");
    var button = region.querySelector("button.hear");
    var opened = [];
    Array.prototype.forEach.call(region.querySelectorAll("details"), function (fold) {
      opened.push(fold.open);
    });
    region.innerHTML = html;
    shown = html;
    var fresh = region.querySelector("audio.hear");
    if (player && fresh && player.getAttribute("src") === fresh.getAttribute("src")) {
      fresh.parentNode.replaceChild(player, fresh);
      if (button) {
        player.parentNode.insertBefore(button, player);
      }
    }
    // The follow-up box goes back exactly as it was: what was typed, and the keyboard.
    var box = region.querySelector("form.followup");
    if (typing && box) {
      box.parentNode.replaceChild(typing, box);
    }
    Array.prototype.forEach.call(region.querySelectorAll("details"), function (fold, i) {
      if (opened[i]) {
        fold.open = true;
      }
    });
    hearButton();
    return true;
  }

  // The browser's player reads as a media file to someone new to phones. One round button
  // instead, the microphone's twin: tap to hear, tap to stop. A phone cannot be made to
  // start the sound by itself -- browsers refuse sound nobody tapped for.
  var SPEAKER =
    '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 9h4l5-4v14l-5-4H4z"/>' +
    '<path d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>';

  function hearButton() {
    var typing = region.querySelector("form.followup");
    // Someone typing a follow-up keeps their keyboard: the page waits until they stop.
    if (typing && typing.contains(document.activeElement)) {
      return false;
    }
    var player = region.querySelector("audio.hear");
    if (!player || region.querySelector("button.hear")) {
      return;
    }
    var button = document.createElement("button");
    button.type = "button";
    button.className = "hear";
    button.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-label", "\u25B6");
    button.innerHTML = SPEAKER;
    player.parentNode.insertBefore(button, player);
    player.hidden = true;
    button.addEventListener("click", function () {
      var now = region.querySelector("audio.hear");
      if (now.paused) {
        now.play();
      } else {
        now.pause();
      }
    });
    player.addEventListener("play", function () {
      button.setAttribute("aria-pressed", "true");
    });
    player.addEventListener("pause", function () {
      button.setAttribute("aria-pressed", "false");
    });
    player.addEventListener("ended", function () {
      button.setAttribute("aria-pressed", "false");
      player.currentTime = 0;
    });
  }

  hearButton();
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
        var waiting = false;
        if (typeof payload.html === "string" && payload.html !== shown) {
          waiting = !swap(payload.html);
        }
        if (!payload.done || waiting) {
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
