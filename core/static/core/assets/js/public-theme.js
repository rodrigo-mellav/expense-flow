(function () {
  var KEYS = ["expenseflow-theme", "theme"];
  var root = document.documentElement;

  function preferredTheme() {
    try {
      var saved = window.localStorage.getItem(KEYS[0]) || window.localStorage.getItem(KEYS[1]);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (e) {
      // Ignore storage access errors
    }
    return "light";
  }

  function applyTheme(theme) {
    var isDark = theme === "dark";
    root.setAttribute("data-theme", "forest");
    root.setAttribute("data-mode", isDark ? "dark" : "light");
    root.classList.toggle("light-mode", !isDark);

    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      var icon = button.querySelector("i");
      var text = button.querySelector("span");
      if (icon) {
        icon.className = isDark ? "mdi mdi-moon-waning-crescent" : "mdi mdi-white-balance-sunny";
      }
      if (text) {
        text.textContent = isDark ? "Modo claro" : "Modo oscuro";
      }
      button.setAttribute("aria-pressed", String(isDark));
      button.setAttribute("aria-label", isDark ? "Cambiar a modo claro" : "Cambiar a modo oscuro");
      button.setAttribute("title", isDark ? "Cambiar a modo claro" : "Cambiar a modo oscuro");
    });
  }

  function saveTheme(theme) {
    try {
      window.localStorage.setItem(KEYS[0], theme);
      window.localStorage.setItem(KEYS[1], theme);
    } catch (e) {
      // Ignore storage access errors
    }
  }

  function toggleTheme() {
    var isDark = root.getAttribute("data-mode") === "dark" || !root.classList.contains("light-mode");
    var next = isDark ? "light" : "dark";
    saveTheme(next);
    applyTheme(next);
  }

  document.addEventListener("DOMContentLoaded", function () {
    applyTheme(preferredTheme());

    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      button.addEventListener("click", toggleTheme);
    });
  });
})();
