/* Send the recording as soon as there is one, instead of making the reader press a second
   button. Without script the button under the microphone is still there and still works.
   Every byte is served by this hub. */

(function () {
  "use strict";

  var form = document.querySelector("form.talk");
  if (!form) {
    return;
  }
  var input = form.querySelector('input[type="file"]');
  var button = form.querySelector("button");
  if (!input || !button) {
    return;
  }
  button.parentNode.removeChild(button);
  input.addEventListener("change", function () {
    if (input.files && input.files.length) {
      form.className += " sending";
      form.submit();
    }
  });
})();
