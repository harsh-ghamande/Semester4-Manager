/**
 * Semester4 Manager — Dashboard Live Clock & Dynamic Greeting
 * Global seasonal particles and mouse lighting live in static/js/ambient.js.
 */

(function () {
  'use strict';

  function initClock() {
    const clockEl = document.getElementById('clock');
    const greetingEl = document.getElementById('greeting');
    if (!clockEl || !greetingEl) return;

    const config = window.DASHBOARD_CLOCK_CONFIG || {
      timeZone: 'Asia/Kolkata',
      hour12: true,
    };

    const clockFormatter = new Intl.DateTimeFormat('en-IN', {
      timeZone: config.timeZone,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: Boolean(config.hour12),
    });

    const hourFormatter = new Intl.DateTimeFormat('en-US', {
      timeZone: config.timeZone,
      hour: 'numeric',
      hourCycle: 'h23',
    });

    function updateClock() {
      const now = new Date();
      clockEl.textContent = clockFormatter
        .formatToParts(now)
        .map((part) => part.value)
        .join('');

      const hour = Number(hourFormatter.format(now));
      greetingEl.textContent =
        hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
    }

    updateClock();
    setInterval(updateClock, 1000);
  }

  document.addEventListener('DOMContentLoaded', initClock);
})();
