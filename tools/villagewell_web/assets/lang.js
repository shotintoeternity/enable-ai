/* Change the language when a reader picks one, instead of making them press a button.

   The picker is a GET form with a submit button, and it stays one. A `<select>` that only
   works when a script submits it would be the single control on this hub that a reader without
   scripting could not use, and the whole page is built the other way round: it arrives
   complete, and script improves it. So this is the improvement, and the button underneath is
   what the improvement is layered on.

   With script: picking a language submits immediately and the button is removed, because a
   button nobody needs to press is a choice a reader has to think about and reject.
   Without script: the button is still there and still works, exactly as before.

   Every byte is served by this hub. Nothing here fetches anything. */

(function () {
  "use strict";

  var form = document.querySelector("form.pick");
  if (!form) {
    return;
  }

  var select = form.querySelector("select");
  var button = form.querySelector("button");
  if (!select || !button) {
    return;
  }

  // Removed rather than hidden. A hidden button is still in the accessibility tree, so a
  // reader on a screen reader would be told about a control that does nothing.
  button.parentNode.removeChild(button);
  form.className += " auto";

  select.addEventListener("change", function () {
    form.submit();
  });
})();
