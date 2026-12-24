/* The microphone.

   Where the browser allows a live microphone -- an HTTPS page -- the button is a real one:
   tap, talk, tap again, and the question is on its way. Nothing else opens.

   Where it does not, the button is the file field it was served as, which hands the job to
   the phone's own recorder (on an iPhone, the video camera), and this script only sends the
   recording as soon as there is one. Without script at all, the button underneath does.

   Every byte is served by this hub. The recording goes to this hub and nowhere else.

   A hub that serves HTTPS says so on the form (`data-secure`). On the plain page, this
   script then asks the HTTPS address for the hub's icon. Only if that arrives -- so the
   name resolves and the certificate is good today -- does a tap on the microphone go to
   the HTTPS page, which starts listening at once. If it does not arrive, nothing changes.

   Run on 13 December 2026 in headless Chromium 156 on the AWS build machine, with a fake
   microphone and a stand-in for Whisper: from the plain page and from the HTTPS page, tap,
   tap again, and the question page opened. Not yet run on a phone, in Safari, or inside a
   phone's Wi-Fi sign-in window. */

(function () {
  "use strict";

  var form = document.querySelector("form.talk");
  if (!form) {
    return;
  }
  var label = form.querySelector("label");
  var input = form.querySelector('input[type="file"]');
  var submit = form.querySelector("button");
  if (!label || !input || !submit) {
    return;
  }
  submit.parentNode.removeChild(submit);

  function send(body) {
    form.className = "talk sending";
    fetch(form.getAttribute("action"), { method: "POST", body: body })
      .then(function (response) {
        // The hub answers with a redirect to the question; go where it ended up.
        window.location.assign(response.url);
      })
      .catch(function () {
        form.className = "talk";
      });
  }

  input.addEventListener("change", function () {
    if (input.files && input.files.length) {
      form.className = "talk sending";
      form.submit();
    }
  });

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
          window.location.assign(securePage + "#talk");
        });
      };
      probe.src = secure + "/icon.svg?" + Date.now();
    }
    return;
  }

  // A real button in place of the file field, wearing the same picture and words.
  var mic = document.createElement("button");
  mic.type = "button";
  mic.className = "mic";
  mic.setAttribute("aria-pressed", "false");
  mic.appendChild(label.querySelector("svg"));
  mic.appendChild(label.querySelector("span"));
  label.hidden = true;
  form.insertBefore(mic, label);

  var recorder = null;
  var stream = null;
  var timer = null;
  var LONGEST_MS = 60000;

  // A clock under the microphone while it listens: digits read the same in every language,
  // and they show both that it is recording and how much of the minute is left.
  var clock = document.createElement("span");
  clock.className = "clock";
  clock.setAttribute("aria-hidden", "true");
  clock.hidden = true;
  form.insertBefore(clock, label);
  var ticking = null;

  function tick(began) {
    var seconds = Math.floor((Date.now() - began) / 1000);
    clock.textContent = Math.floor(seconds / 60) + ":" + ("0" + (seconds % 60)).slice(-2);
  }

  function giveUp() {
    // No microphone after all -- refused, or missing. Put the file field back.
    label.insertBefore(mic.querySelector("span"), label.firstChild);
    label.insertBefore(mic.querySelector("svg"), label.firstChild);
    mic.parentNode.removeChild(mic);
    label.hidden = false;
    form.className = "talk";
  }

  function stop() {
    window.clearTimeout(timer);
    window.clearInterval(ticking);
    if (recorder && recorder.state !== "inactive") {
      recorder.stop();
    }
  }

  function start() {
    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then(function (granted) {
        var pieces = [];
        stream = granted;
        recorder = new MediaRecorder(stream);
        recorder.addEventListener("dataavailable", function (event) {
          if (event.data && event.data.size) {
            pieces.push(event.data);
          }
        });
        recorder.addEventListener("stop", function () {
          var type = recorder.mimeType || "audio/webm";
          var kind = type.indexOf("mp4") !== -1 ? "mp4" : type.indexOf("ogg") !== -1 ? "ogg" : "webm";
          stream.getTracks().forEach(function (track) {
            track.stop();
          });
          mic.setAttribute("aria-pressed", "false");
          mic.disabled = true;
          var body = new FormData();
          body.append("audio", new Blob(pieces, { type: type }), "voice." + kind);
          send(body);
        });
        recorder.start();
        mic.setAttribute("aria-pressed", "true");
        form.className = "talk recording";
        var began = Date.now();
        tick(began);
        clock.hidden = false;
        ticking = window.setInterval(function () {
          tick(began);
        }, 1000);
        timer = window.setTimeout(stop, LONGEST_MS);
      })
      .catch(giveUp);
  }

  mic.addEventListener("click", function () {
    if (recorder && recorder.state === "recording") {
      stop();
    } else {
      start();
    }
  });

  // Arrived from the plain page's microphone button: the tap has already been made.
  if (window.location.hash === "#talk") {
    start();
  }
})();
