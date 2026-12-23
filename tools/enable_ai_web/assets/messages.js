/* The shared room.

   Without this script the page is a form and a list, and both work. With it: messages arrive
   by themselves, sending one does not reload the page, the phone remembers the name, and
   where the browser allows a live microphone (an HTTPS page) the microphone is a real one.
   On the plain page the microphone goes to the hub's HTTPS page if that answers, as on the
   front page (see talk.js), and otherwise opens the phone's own recorder.

   A recording is never sent by itself. It can be played back first, and goes when the person
   presses Send, because everyone on the hub will hear it. */

(function () {
  "use strict";

  var form = document.querySelector("form.say");
  var list = document.querySelector(".said");
  if (!form || !list || !window.fetch || !window.FormData) {
    return;
  }
  var none = document.querySelector(".none");
  var refused = form.querySelector(".caution");
  var name = form.querySelector('input[name="name"]');
  var text = form.querySelector("textarea");
  var label = form.querySelector("label.mic");
  var input = form.querySelector('input[type="file"]');
  var send = form.querySelector("button.send");
  var newest = list.hasAttribute("data-newest");
  var EVERY_MS = 4000;
  var LONGEST_MS = 120000;

  /* -- how long ago, in the reader's language ------------------------------------------- */

  var ago = null;
  try {
    ago = new Intl.RelativeTimeFormat(document.documentElement.lang, { numeric: "auto" });
  } catch (error) {
    ago = null;
  }

  function showTimes() {
    if (!ago) {
      return;
    }
    Array.prototype.forEach.call(list.querySelectorAll(".when[data-age]"), function (when) {
      if (!when.sentAt) {
        when.sentAt = Date.now() - Number(when.getAttribute("data-age")) * 1000;
      }
      var seconds = (Date.now() - when.sentAt) / 1000;
      when.textContent =
        seconds < 60 ? ago.format(0, "second")
        : seconds < 3600 ? ago.format(-Math.floor(seconds / 60), "minute")
        : seconds < 86400 ? ago.format(-Math.floor(seconds / 3600), "hour")
        : ago.format(-Math.floor(seconds / 86400), "day");
    });
  }

  /* -- messages arriving ---------------------------------------------------------------- */

  var asking = false;

  function refresh() {
    if (!newest || asking) {
      return Promise.resolve();
    }
    asking = true;
    var first = list.querySelector("li");
    var after = first ? first.id.slice(1) : "0";
    return fetch("/messages.json?after=" + after)
      .then(function (response) {
        return response.json();
      })
      .then(function (answer) {
        var kept = {};
        answer.ids.forEach(function (id) {
          kept["m" + id] = true;
        });
        Array.prototype.slice.call(list.children).forEach(function (item) {
          if (!kept[item.id]) {
            list.removeChild(item);
          }
        });
        // Written and escaped by the hub, exactly as the page itself is.
        list.insertAdjacentHTML("afterbegin", answer.html);
        none.hidden = list.children.length > 0;
        showTimes();
      })
      .catch(function () {
        /* Out of range of the hub, most likely. The next turn asks again. */
      })
      .then(function () {
        asking = false;
      });
  }

  window.setInterval(function () {
    if (!document.hidden) {
      showTimes();
      refresh();
    }
  }, EVERY_MS);
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      refresh();
    }
  });
  showTimes();

  /* -- the name, remembered on this phone only -------------------------------------------- */

  var REMEMBERED = "village-well-name";
  var arrived = /^#talk(?:=(.*))?$/.exec(window.location.hash);
  try {
    name.value = name.value || window.localStorage.getItem(REMEMBERED) || "";
    if (arrived && arrived[1]) {
      name.value = decodeURIComponent(arrived[1]);
    }
  } catch (error) {
    /* A browser that keeps nothing asks for the name each time. */
  }

  /* -- the recording waiting to be sent ---------------------------------------------------- */

  var clip = null;
  var preview = document.createElement("audio");
  preview.controls = true;
  preview.hidden = true;
  form.insertBefore(preview, send);

  function hold(blob, filename) {
    if (preview.src) {
      URL.revokeObjectURL(preview.src);
    }
    clip = blob ? { blob: blob, filename: filename } : null;
    preview.hidden = !clip;
    if (clip) {
      preview.src = URL.createObjectURL(blob);
    } else {
      preview.removeAttribute("src");
      input.value = "";
    }
  }

  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    hold(file || null, file ? file.name : "");
  });

  /* -- sending ------------------------------------------------------------------------------ */

  var recorder = null;
  var sendWhenStopped = false;

  function post() {
    if (!clip && !text.value.trim()) {
      text.focus();
      return;
    }
    var body = new FormData();
    body.append("name", name.value);
    body.append("text", text.value);
    if (clip) {
      body.append("voice", clip.blob, clip.filename);
    }
    try {
      window.localStorage.setItem(REMEMBERED, name.value);
    } catch (error) {
      /* Not kept; nothing else changes. */
    }
    send.disabled = true;
    fetch(form.getAttribute("action"), { method: "POST", body: body })
      .then(function (response) {
        if (!response.ok || /[?&]sent=no/.test(response.url)) {
          throw new Error("refused");
        }
        refused.hidden = true;
        text.value = "";
        hold(null);
        if (!newest) {
          window.location.assign(response.url);
        }
        return refresh();
      })
      .catch(function () {
        // What was typed or said is still here to try again.
        refused.hidden = false;
      })
      .then(function () {
        send.disabled = false;
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (recorder && recorder.state === "recording") {
      sendWhenStopped = true;
      recorder.stop();
    } else {
      post();
    }
  });

  /* -- the microphone ------------------------------------------------------------------------ */

  var live =
    window.isSecureContext &&
    navigator.mediaDevices &&
    navigator.mediaDevices.getUserMedia &&
    window.MediaRecorder;
  if (!live) {
    var secure = form.getAttribute("data-secure");
    var securePage = form.getAttribute("data-secure-page");
    if (secure && securePage && !window.isSecureContext) {
      var probe = new Image();
      probe.onload = function () {
        label.addEventListener("click", function (event) {
          event.preventDefault();
          window.location.assign(securePage + "#talk=" + encodeURIComponent(name.value));
        });
      };
      probe.src = secure + "/icon.svg?" + Date.now();
    }
    return;
  }

  var mic = document.createElement("button");
  mic.type = "button";
  mic.className = "mic";
  mic.setAttribute("aria-pressed", "false");
  mic.appendChild(label.querySelector("svg"));
  mic.appendChild(label.querySelector("span"));
  form.replaceChild(mic, label);

  // AAC first: it is the one kind of recording every phone can play.
  var KINDS = ["audio/mp4;codecs=mp4a.40.2", "audio/webm", "audio/mp4", "audio/ogg"];

  function start() {
    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then(function (stream) {
        var pieces = [];
        var kinds = KINDS.filter(function (kind) {
          return MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(kind);
        });
        recorder = new MediaRecorder(stream, kinds.length ? { mimeType: kinds[0] } : {});
        var timer = window.setTimeout(function () {
          if (recorder.state === "recording") {
            recorder.stop();
          }
        }, LONGEST_MS);
        recorder.addEventListener("dataavailable", function (event) {
          if (event.data && event.data.size) {
            pieces.push(event.data);
          }
        });
        recorder.addEventListener("stop", function () {
          var type = recorder.mimeType || "audio/webm";
          var kind = /mp4/.test(type) ? "m4a" : /ogg/.test(type) ? "ogg" : "webm";
          window.clearTimeout(timer);
          stream.getTracks().forEach(function (track) {
            track.stop();
          });
          mic.setAttribute("aria-pressed", "false");
          hold(new Blob(pieces, { type: type }), "voice." + kind);
          if (sendWhenStopped) {
            sendWhenStopped = false;
            post();
          }
        });
        recorder.start();
        mic.setAttribute("aria-pressed", "true");
      })
      .catch(function () {
        // Refused, or no microphone. Typing still works.
        mic.disabled = true;
      });
  }

  mic.addEventListener("click", function () {
    if (recorder && recorder.state === "recording") {
      recorder.stop();
    } else {
      start();
    }
  });

  if (arrived) {
    start();
  }
})();
