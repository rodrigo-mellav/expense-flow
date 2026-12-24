/* ExpenseFlow — Lightweight Presentation JS */
(function () {
  'use strict';

  var STORAGE_KEYS = ['expenseflow-theme', 'theme'];

  function getSavedTheme() {
    try {
      return localStorage.getItem(STORAGE_KEYS[0]) || localStorage.getItem(STORAGE_KEYS[1]) || 'dark';
    } catch (e) {
      return 'dark';
    }
  }

  function applyTheme(theme) {
    var html = document.documentElement;
    var isLight = theme === 'light';
    html.classList.toggle('light-mode', isLight);

    var icon = document.getElementById('themeIcon');
    if (icon) {
      icon.classList.toggle('mdi-white-balance-sunny', isLight);
      icon.classList.toggle('mdi-moon-waning-crescent', !isLight);
    }

    var toggle = document.getElementById('themeToggle');
    if (toggle) {
      toggle.setAttribute('aria-pressed', String(isLight));
      toggle.setAttribute('title', isLight ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro');
      toggle.setAttribute('aria-label', isLight ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro');
    }

    try {
      window.dispatchEvent(new CustomEvent('expenseflow:themechange', { detail: { theme: theme } }));
    } catch (e) {
      // Ignore if CustomEvent unavailable
    }
  }

  function closeAllMenus(except) {
    document.querySelectorAll('.ef-dropdown-menu.show').forEach(function (menu) {
      if (menu !== except) {
        menu.classList.remove('show');
        var trigger = menu.parentElement && menu.parentElement.querySelector('[aria-expanded]');
        if (trigger) {
          trigger.setAttribute('aria-expanded', 'false');
        }
      }
    });
  }

  function initDropdowns() {
    document.querySelectorAll('[data-ef-menu-toggle]').forEach(function (btn) {
      var targetId = btn.getAttribute('aria-controls');
      var menu = targetId ? document.getElementById(targetId) : btn.parentElement.querySelector('.ef-dropdown-menu');
      if (!menu) return;

      btn.addEventListener('click', function (event) {
        event.stopPropagation();
        var isOpen = menu.classList.contains('show');
        closeAllMenus(isOpen ? null : menu);
        menu.classList.toggle('show', !isOpen);
        btn.setAttribute('aria-expanded', String(!isOpen));
      });
    });

    document.addEventListener('click', function (event) {
      if (!event.target.closest('.ef-menu-wrap') && !event.target.closest('.navbar-dropdown')) {
        closeAllMenus(null);
      }
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        closeAllMenus(null);
      }
    });
  }

  function initUndoToasts() {
    document.querySelectorAll('[data-recurrence-undo-toast]').forEach(function (toast) {
      var countdown = toast.querySelector('[data-recurrence-undo-countdown]');
      var bar = toast.querySelector('.recurrence-undo-bar');
      var expiresAt = Number(toast.dataset.expiresAt);
      var totalMs = 10000;

      function update() {
        var remainingMs = expiresAt - Date.now();
        var secondsLeft = Math.ceil(remainingMs / 1000);
        if (secondsLeft <= 0) {
          toast.hidden = true;
          return false;
        }
        if (countdown) {
          countdown.textContent = secondsLeft + ' s';
        }
        if (bar) {
          var ratio = Math.max(0, Math.min(1, remainingMs / totalMs));
          bar.style.transform = 'scaleX(' + ratio.toFixed(3) + ')';
        }
        return true;
      }

      if (!update()) return;
      var timer = window.setInterval(function () {
        if (!update()) {
          window.clearInterval(timer);
        }
      }, 200);
    });
  }

  function initThemeToggle() {
    applyTheme(getSavedTheme());
    var toggle = document.getElementById('themeToggle');
    if (!toggle) return;

    toggle.addEventListener('click', function (event) {
      event.preventDefault();
      var nextTheme = document.documentElement.classList.contains('light-mode') ? 'dark' : 'light';
      try {
        localStorage.setItem(STORAGE_KEYS[0], nextTheme);
        localStorage.setItem(STORAGE_KEYS[1], nextTheme);
      } catch (e) {
        // Ignore storage errors
      }
      applyTheme(nextTheme);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initThemeToggle();
    initDropdowns();
    initUndoToasts();
  });
})();
