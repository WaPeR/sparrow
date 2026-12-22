(function () {
  "use strict";

  var LIMIT = 280;
  var URL_WEIGHT = 23;
  var URL_TRAILING = /[.,;:!?)\]}…'"]+$/;
  var bodyData = document.body ? document.body.dataset : {};
  var TEXT_COPIED = bodyData.copied || "Copiado";
  var TEXT_OVER_LIMIT = bodyData.overLimit || "Acorta el texto: supera el límite de X.";

  // Misma estimación que posting.x_length() en el servidor.
  function charWeight(cp) {
    if (cp === 0x200d || cp === 0xfe0e || cp === 0xfe0f || (cp >= 0x1f3fb && cp <= 0x1f3ff)) {
      return 0;
    }
    if (
      (cp >= 0x1100 && cp <= 0x11ff) ||
      (cp >= 0x2e80 && cp <= 0xa4cf) ||
      (cp >= 0xac00 && cp <= 0xd7a3) ||
      (cp >= 0xf900 && cp <= 0xfaff) ||
      (cp >= 0xfe30 && cp <= 0xfe4f) ||
      (cp >= 0xff00 && cp <= 0xff60) ||
      (cp >= 0xffe0 && cp <= 0xffe6) ||
      (cp >= 0x20000 && cp <= 0x3fffd) ||
      (cp >= 0x1f000 && cp <= 0x1faff) ||
      (cp >= 0x2600 && cp <= 0x27bf) ||
      (cp >= 0x1f1e6 && cp <= 0x1f1ff)
    ) {
      return 2;
    }
    return 1;
  }

  function plainLength(text) {
    var total = 0;
    for (var ch of text) {
      total += charWeight(ch.codePointAt(0));
    }
    return total;
  }

  function xLength(text) {
    var total = 0;
    var pos = 0;
    var re = /https?:\/\/[^\s<>"']+/gi;
    var match;
    while ((match = re.exec(text)) !== null) {
      var raw = match[0];
      var trimmed = raw.replace(URL_TRAILING, "");
      if (!trimmed) {
        continue;
      }
      var start = match.index;
      var end = start + trimmed.length;
      total += plainLength(text.slice(pos, start)) + URL_WEIGHT;
      if (end < start + raw.length) {
        total += plainLength(text.slice(end, start + raw.length));
      }
      pos = start + raw.length;
    }
    total += plainLength(text.slice(pos));
    return total;
  }

  function updateCounter(textarea) {
    var form = textarea.closest("form");
    if (!form) {
      return;
    }
    var length = xLength(textarea.value);
    var over = length > LIMIT;
    var output = form.querySelector("[data-x-counter-output]");
    if (output) {
      output.textContent = length + "/" + LIMIT;
      output.classList.toggle("over", over);
    }
    form.querySelectorAll("[data-requires-fit]").forEach(function (btn) {
      btn.disabled = over;
      if (over) {
        btn.title = TEXT_OVER_LIMIT;
      } else {
        btn.removeAttribute("title");
      }
    });
  }

  document.querySelectorAll("textarea[data-x-input]").forEach(function (textarea) {
    updateCounter(textarea);
    textarea.addEventListener("input", function () {
      updateCounter(textarea);
    });
  });

  // Mostrar/ocultar el bloque de Shorts y la plantilla por defecto según el tipo.
  function updatePlatform() {
    var selected = document.querySelector('input[name="platform"]:checked');
    if (!selected) {
      return;
    }
    document.querySelectorAll("[data-platform-group]").forEach(function (group) {
      group.hidden = group.dataset.platformGroup !== selected.value;
    });
    document.querySelectorAll("textarea[data-default-rss]").forEach(function (textarea) {
      textarea.placeholder =
        selected.value === "youtube" ? textarea.dataset.defaultYoutube : textarea.dataset.defaultRss;
    });
  }

  document.querySelectorAll('input[name="platform"]').forEach(function (radio) {
    radio.addEventListener("change", updatePlatform);
  });
  if (document.querySelector('input[name="platform"]')) {
    updatePlatform();
  }

  document.addEventListener("click", async function (event) {
    if (!(event.target instanceof Element)) {
      return;
    }
    var copyBtn = event.target.closest("[data-copy-target]");
    if (copyBtn) {
      var target = document.getElementById(copyBtn.dataset.copyTarget);
      if (!target) {
        return;
      }
      try {
        await navigator.clipboard.writeText(target.value);
      } catch (_err) {
        target.focus();
        target.select();
        try {
          document.execCommand("copy");
        } catch (_err2) {
          /* sin portapapeles disponible */
        }
      }
      var original = copyBtn.textContent;
      copyBtn.textContent = TEXT_COPIED;
      window.setTimeout(function () {
        copyBtn.textContent = original;
      }, 1500);
      return;
    }
    var confirmBtn = event.target.closest("[data-confirm]");
    if (confirmBtn && !window.confirm(confirmBtn.dataset.confirm)) {
      event.preventDefault();
      event.stopPropagation();
    }
  });
})();
