/* ExpenseFlow — Lightweight Presentation JS */
(function () {
  'use strict';

  var STORAGE_KEYS = ['expenseflow-theme', 'theme'];

  function getSavedTheme() {
    try {
      var stored = localStorage.getItem(STORAGE_KEYS[0]) || localStorage.getItem(STORAGE_KEYS[1]);
      if (stored === 'dark' || stored === 'light') {
        return stored;
      }
    } catch (e) {
      // Ignore storage access errors
    }
    return 'light';
  }

  function applyTheme(theme) {
    var html = document.documentElement;
    var isLight = theme !== 'dark';
    html.setAttribute('data-theme', 'forest');
    html.setAttribute('data-mode', isLight ? 'light' : 'dark');
    html.classList.toggle('light-mode', isLight);

    var iconIds = ['themeIcon', 'railThemeIcon'];
    iconIds.forEach(function (id) {
      var icon = document.getElementById(id);
      if (!icon) return;
      icon.classList.toggle('mdi-white-balance-sunny', isLight);
      icon.classList.toggle('mdi-moon-waning-crescent', !isLight);
    });

    var railLabel = document.getElementById('railThemeLabel');
    if (railLabel) {
      railLabel.textContent = isLight ? 'Modo oscuro' : 'Modo claro';
    }

    var toggleIds = ['themeToggle', 'railThemeToggle'];
    toggleIds.forEach(function (id) {
      var btn = document.getElementById(id);
      if (!btn) return;
      btn.setAttribute('aria-pressed', String(!isLight));
      var label = isLight ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro';
      btn.setAttribute('title', label);
      btn.setAttribute('aria-label', label);
    });

    try {
      window.dispatchEvent(new CustomEvent('expenseflow:themechange', { detail: { theme: isLight ? 'light' : 'dark' } }));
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

  function initDrawer() {
    var rail = document.getElementById('efRail');
    var toggle = document.getElementById('efDrawerToggle');
    var closeBtn = document.getElementById('efDrawerClose');
    var backdrop = document.getElementById('efDrawerBackdrop');
    if (!rail || !toggle) return;

    function setOpen(open) {
      rail.classList.toggle('is-open', open);
      if (backdrop) backdrop.classList.toggle('show', open);
      toggle.setAttribute('aria-expanded', String(open));
      document.body.classList.toggle('ef-modal-open', open);
    }

    toggle.addEventListener('click', function (event) {
      event.stopPropagation();
      setOpen(!rail.classList.contains('is-open'));
    });

    if (closeBtn) {
      closeBtn.addEventListener('click', function () {
        setOpen(false);
        toggle.focus();
      });
    }

    if (backdrop) {
      backdrop.addEventListener('click', function () {
        setOpen(false);
      });
    }

    rail.querySelectorAll('a.ef-rail-link').forEach(function (link) {
      link.addEventListener('click', function () {
        if (window.innerWidth < 992) {
          setOpen(false);
        }
      });
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && rail.classList.contains('is-open')) {
        setOpen(false);
        toggle.focus();
      }
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth >= 992 && rail.classList.contains('is-open')) {
        setOpen(false);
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

    function handleToggle(event) {
      event.preventDefault();
      var currentlyLight = document.documentElement.classList.contains('light-mode');
      var nextTheme = currentlyLight ? 'dark' : 'light';
      try {
        localStorage.setItem(STORAGE_KEYS[0], nextTheme);
        localStorage.setItem(STORAGE_KEYS[1], nextTheme);
      } catch (e) {
        // Ignore storage errors
      }
      applyTheme(nextTheme);
    }

    ['themeToggle', 'railThemeToggle'].forEach(function (id) {
      var btn = document.getElementById(id);
      if (btn) btn.addEventListener('click', handleToggle);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initThemeToggle();
    initDropdowns();
    initDrawer();
    initUndoToasts();
  });
})();
