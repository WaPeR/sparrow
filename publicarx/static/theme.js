(function () {
  "use strict";

  // Se carga en el <head> antes del CSS para aplicar el tema sin parpadeo.
  var STORAGE_KEY = "publicarx-theme";
  var root = document.documentElement;
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function storedTheme() {
    try {
      var value = window.localStorage.getItem(STORAGE_KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch (_err) {
      return null;
    }
  }

  function systemTheme() {
    return media && media.matches ? "dark" : "light";
  }

  function updateButtons() {
    var dark = root.dataset.theme === "dark";
    var labelDark = root.dataset.themeLabelDark || "Activar tema oscuro";
    var labelLight = root.dataset.themeLabelLight || "Activar tema claro";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      var label = dark ? labelLight : labelDark;
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
    });
  }

  function applyTheme(theme, persist) {
    root.dataset.theme = theme;
    if (persist) {
      try {
        window.localStorage.setItem(STORAGE_KEY, theme);
      } catch (_err) {
        /* almacenamiento no disponible: el tema solo dura la visita */
      }
    }
    updateButtons();
  }

  applyTheme(storedTheme() || systemTheme(), false);

  if (media) {
    var onSystemChange = function () {
      if (!storedTheme()) {
        applyTheme(systemTheme(), false);
      }
    };
    if (media.addEventListener) {
      media.addEventListener("change", onSystemChange);
    } else if (media.addListener) {
      media.addListener(onSystemChange);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    updateButtons();
    document.addEventListener("click", function (event) {
      if (!(event.target instanceof Element)) {
        return;
      }
      var btn = event.target.closest("[data-theme-toggle]");
      if (!btn) {
        return;
      }
      applyTheme(root.dataset.theme === "dark" ? "light" : "dark", true);
    });
  });
})();
