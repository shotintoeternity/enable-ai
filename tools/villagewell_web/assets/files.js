/* Adding a file, with a bar that fills while it goes.

   A 25 MB video over a busy hub's Wi-Fi can take a minute, and a plain form shows nothing
   for all of it, so the page looks stuck and people tap again. This sends the same form
   with XMLHttpRequest, whose upload reports its progress, and draws that as a bar and a
   number: neither needs translating. When the hub answers, the page goes where the hub sent
   it, exactly as the plain form would have. Without script the plain form still works. */

(function () {
  "use strict";

  var form = document.querySelector("form.addfile");
  if (!form || !window.XMLHttpRequest || !window.FormData) {
    return;
  }
  var button = form.querySelector("button");

  var meter = document.createElement("div");
  meter.className = "sending";
  meter.hidden = true;
  var bar = document.createElement("progress");
  bar.max = 100;
  bar.value = 0;
  var label = form.querySelector('input[type="file"]').getAttribute("aria-label");
  if (label) {
    bar.setAttribute("aria-label", label);
  }
  var share = document.createElement("span");
  share.setAttribute("aria-hidden", "true");
  share.textContent = "0%";
  meter.appendChild(bar);
  meter.appendChild(share);
  form.appendChild(meter);

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var request = new XMLHttpRequest();
    request.open("POST", form.getAttribute("action"));
    request.upload.addEventListener("progress", function (sent) {
      if (sent.lengthComputable) {
        var done = Math.round((sent.loaded / sent.total) * 100);
        bar.value = done;
        share.textContent = done + "%";
      }
    });
    request.addEventListener("load", function () {
      window.location.assign(request.responseURL || form.getAttribute("action"));
    });
    request.addEventListener("error", function () {
      // Hand it to the browser instead, which at least says what went wrong.
      form.submit();
    });
    meter.hidden = false;
    if (button) {
      button.disabled = true;
    }
    request.send(new FormData(form));
  });
})();
