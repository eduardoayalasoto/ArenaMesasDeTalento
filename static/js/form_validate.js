/* Validación en pantalla ANTES de enviar (DESIGN_SYSTEM.md §6 «Formularios»).
 * Uso: <form method="post" data-validate novalidate> ... campos con `required` ...
 * - Si falta algo: NO se hace el POST; cada campo marca su error justo debajo y se enfoca el primero.
 * - Radios/casillas se validan por grupo (name); el mensaje va debajo del grupo.
 * - Tras un POST con errores del servidor, se lleva la vista al primer error.
 */
(function () {
  var MSG = {
    required: "Este campo es obligatorio.",
    radio: "Elige una opción.",
    type: "El formato no es válido.",
    min: "El valor es menor al permitido.",
    max: "El valor es mayor al permitido."
  };

  function holder(el) {
    // Contenedor donde cuelga el mensaje: el grupo de radios, o el bloque del campo.
    var group = el.closest("[role=radiogroup]");
    if (group) return group;
    return el.closest("[data-field], fieldset, div") || el.parentElement;
  }

  function clear(el) {
    var h = holder(el);
    var old = h.parentElement && h.parentElement.querySelector(':scope > p[data-js-error="' + (el.name || el.id) + '"]');
    if (old) old.remove();
    el.classList.remove("input-error", "textarea-error", "select-error");
    el.removeAttribute("aria-invalid");
  }

  function show(el, text) {
    clear(el);
    var h = holder(el);
    var p = document.createElement("p");
    p.className = "mt-1 text-base text-error";
    p.setAttribute("role", "alert");
    p.setAttribute("data-js-error", el.name || el.id);
    p.textContent = text;
    h.insertAdjacentElement("afterend", p);
    el.setAttribute("aria-invalid", "true");
    if (el.classList.contains("input")) el.classList.add("input-error");
    else if (el.classList.contains("textarea")) el.classList.add("textarea-error");
    else if (el.classList.contains("select")) el.classList.add("select-error");
  }

  function problem(el, seen) {
    if (el.disabled || el.type === "hidden" || el.type === "submit" || el.type === "button") return null;
    if (el.type === "radio") {
      if (seen[el.name]) return null;
      seen[el.name] = true;
      var form = el.form;
      var checked = form.querySelector('input[type=radio][name="' + el.name + '"]:checked');
      return (el.required && !checked) ? MSG.radio : null;
    }
    var v = el.validity;
    if (!v || v.valid) return null;
    if (v.valueMissing) return MSG.required;
    if (v.rangeUnderflow) return MSG.min;
    if (v.rangeOverflow) return MSG.max;
    return MSG.type;
  }

  function validate(form) {
    var seen = {}, first = null, n = 0;
    form.querySelectorAll("input, select, textarea").forEach(function (el) {
      var msg = problem(el, seen);
      if (msg) {
        show(el, msg); n++;
        if (!first) first = el;
      } else if (el.type !== "radio") {
        clear(el);
      }
    });
    if (first) {
      var target = first.type === "radio" ? holder(first) : first;
      target.scrollIntoView({ behavior: "smooth", block: "center" });
      if (first.type !== "radio") first.focus({ preventScroll: true });
    }
    return n;
  }

  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (!form.matches || !form.matches("form[data-validate]")) return;
    if (validate(form) > 0) ev.preventDefault();
  }, true);

  document.addEventListener("input", function (ev) {
    var el = ev.target;
    if (el.form && el.form.matches("form[data-validate]")) {
      if (el.type === "radio") {
        el.form.querySelectorAll('input[type=radio][name="' + el.name + '"]').forEach(clear);
      } else if (el.validity && el.validity.valid) {
        clear(el);
      }
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-validate]").forEach(function (form) {
      var err = form.querySelector("p.text-error");
      if (err) err.scrollIntoView({ block: "center" });
    });
  });
})();
