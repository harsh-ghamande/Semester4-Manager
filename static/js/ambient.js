/**
 * Semester4 Manager — Global Ambient Environment & Interactions
 * Pure vanilla JS loaded on every page via base.html:
 *   1. Seasonal ambient particle system (winter snowflakes / autumn leaves)
 *   2. Smooth requestAnimationFrame interactive mouse lighting + glass sheen
 */

(function () {
  'use strict';

  /**
   * Simple seasonal configuration.
   * Switch `season` between 'winter', 'autumn', or 'none' at any time.
   */
  const AMBIENT_CONFIG = {
    season: 'winter', // 'winter' | 'autumn' | 'none'
    winterCount: 28,
    autumnCount: 16,
  };

  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const hasFinePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;

  function randomBetween(min, max) {
    return Math.random() * (max - min) + min;
  }

  /* ------------------------------------------------------------------------
   * 1. Seasonal Ambient Particles (CSS-driven, low CPU, behind all content)
   * ------------------------------------------------------------------------ */
  function createSnowflakeSvg() {
    return (
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">' +
      '<line x1="12" y1="2" x2="12" y2="22"/>' +
      '<line x1="3.34" y1="7" x2="20.66" y2="17"/>' +
      '<line x1="20.66" y1="7" x2="3.34" y2="17"/>' +
      '<polyline points="9.5,4.5 12,7 14.5,4.5"/>' +
      '<polyline points="9.5,19.5 12,17 14.5,19.5"/>' +
      '</svg>'
    );
  }

  function createLeafSvg() {
    return (
      '<svg viewBox="0 0 24 24" fill="currentColor">' +
      '<path d="M19.4 3.6C12.8 3.4 6.9 6.7 5.2 12.9c-.6 2.2-.4 4.3.1 6 1.8.4 4 .3 6.2-.5 6.1-2.2 8.7-8.2 7.9-14.8z" opacity="0.88"/>' +
      '<path d="M4.5 20.5c3.2-4.6 7.5-8.7 12.7-12.1" stroke="rgba(255,248,236,0.55)" stroke-width="1.2" stroke-linecap="round" fill="none"/>' +
      '</svg>'
    );
  }

  function initSeasonalParticles() {
    if (prefersReducedMotion) return;
    const container = document.getElementById('ambient-particles');
    if (!container || AMBIENT_CONFIG.season === 'none') return;

    const fragment = document.createDocumentFragment();

    if (AMBIENT_CONFIG.season === 'winter') {
      for (let i = 0; i < AMBIENT_CONFIG.winterCount; i += 1) {
        const flake = document.createElement('span');
        const isCrystal = i % 5 === 0;
        const size = isCrystal ? randomBetween(10, 15) : randomBetween(4, 9.5);
        const duration = randomBetween(14, 28);

        flake.className = isCrystal
          ? 'ambient-snowflake ambient-snowflake--crystal'
          : 'ambient-snowflake';

        if (isCrystal) {
          flake.innerHTML = createSnowflakeSvg();
          flake.style.setProperty('--spin-duration', `${randomBetween(14, 26).toFixed(1)}s`);
        }

        flake.style.setProperty('--x', `${randomBetween(1, 98).toFixed(2)}%`);
        flake.style.setProperty('--size', `${size.toFixed(1)}px`);
        flake.style.setProperty('--duration', `${duration.toFixed(2)}s`);
        flake.style.setProperty('--delay', `-${randomBetween(0, duration).toFixed(2)}s`);
        flake.style.setProperty('--drift', `${randomBetween(-46, 52).toFixed(1)}px`);
        flake.style.setProperty('--sway', `${randomBetween(10, 26).toFixed(1)}px`);
        flake.style.setProperty('--sway-duration', `${randomBetween(4.5, 8.5).toFixed(2)}s`);
        flake.style.setProperty('--opacity', randomBetween(0.42, 0.85).toFixed(2));
        fragment.appendChild(flake);
      }
    } else if (AMBIENT_CONFIG.season === 'autumn') {
      const palette = ['#b87446', '#c59247', '#9b6447', '#8d8052', '#a85d40'];
      for (let i = 0; i < AMBIENT_CONFIG.autumnCount; i += 1) {
        const leaf = document.createElement('span');
        const size = randomBetween(11, 19);
        const duration = randomBetween(15, 27);

        leaf.className = 'ambient-leaf';
        leaf.innerHTML = createLeafSvg();
        leaf.style.setProperty('--x', `${randomBetween(1, 98).toFixed(2)}%`);
        leaf.style.setProperty('--size', `${size.toFixed(1)}px`);
        leaf.style.setProperty('--duration', `${duration.toFixed(2)}s`);
        leaf.style.setProperty('--delay', `-${randomBetween(0, duration).toFixed(2)}s`);
        leaf.style.setProperty('--drift', `${randomBetween(-55, 92).toFixed(1)}px`);
        leaf.style.setProperty('--sway', `${randomBetween(18, 38).toFixed(1)}px`);
        leaf.style.setProperty('--sway-duration', `${randomBetween(4.2, 7.2).toFixed(2)}s`);
        leaf.style.setProperty('--spin', `${randomBetween(180, 420).toFixed(0)}deg`);
        leaf.style.setProperty('--opacity', randomBetween(0.40, 0.72).toFixed(2));
        leaf.style.setProperty('--leaf-color', palette[i % palette.length]);
        fragment.appendChild(leaf);
      }
    }

    container.appendChild(fragment);
  }

  /* ------------------------------------------------------------------------
   * 2. Interactive Mouse Lighting & Subtle Glass Surface Sheen
   * ------------------------------------------------------------------------ */
  const GLASS_SURFACE_SELECTOR = [
    '.glass-surface',
    '.panel',
    '.subject-card',
    '.document-card',
    '.record-panel',
    '.filter-bar',
    '.module-empty',
    '.form-panel',
    '.exam-stat-card',
    '.exam-card',
    '.exam-history-list',
    '.progress-stat-card',
    '.analytics-card',
    '.achievement-card',
    '.project-card',
    '.project-overview-card',
    '.project-progress-panel',
    '.project-checklist-panel',
    '.calendar-toolbar',
    '.calendar-month',
    '.calendar-day-section',
    '.calendar-event-detail',
    '.timetable-day',
    '.personal-card',
    '.personal-goal-summary',
    '.personal-checklist-section',
    '.settings-section',
  ].join(',');

  function initMouseLighting() {
    if (prefersReducedMotion || !hasFinePointer) return;

    const glow = document.getElementById('mouse-glow');
    if (!glow) return;

    const surfaces = Array.from(document.querySelectorAll(GLASS_SURFACE_SELECTOR));
    const glowHalf = 190; // matches 380px width/height in app.css
    let targetX = -999;
    let targetY = -999;
    let currentX = -999;
    let currentY = -999;
    let hasMoved = false;
    let rafId = null;

    function updateSurfaceSheen(px, py) {
      for (let i = 0; i < surfaces.length; i += 1) {
        const el = surfaces[i];
        const rect = el.getBoundingClientRect();
        const near =
          px >= rect.left - 90 &&
          px <= rect.right + 90 &&
          py >= rect.top - 90 &&
          py <= rect.bottom + 90;

        if (near) {
          el.style.setProperty('--mx', `${(px - rect.left).toFixed(1)}px`);
          el.style.setProperty('--my', `${(py - rect.top).toFixed(1)}px`);
          el.style.setProperty('--sheen-opacity', '1');
        } else {
          el.style.setProperty('--sheen-opacity', '0');
        }
      }
    }

    function tick() {
      const ease = 0.095;
      currentX += (targetX - currentX) * ease;
      currentY += (targetY - currentY) * ease;
      glow.style.transform = `translate3d(${(currentX - glowHalf).toFixed(1)}px, ${(currentY - glowHalf).toFixed(1)}px, 0)`;

      if (Math.abs(targetX - currentX) > 0.25 || Math.abs(targetY - currentY) > 0.25) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        rafId = null;
      }
    }

    document.addEventListener(
      'pointermove',
      (event) => {
        if (event.pointerType && event.pointerType !== 'mouse' && event.pointerType !== 'pen') {
          return;
        }
        targetX = event.clientX;
        targetY = event.clientY;

        if (!hasMoved) {
          currentX = targetX;
          currentY = targetY;
          hasMoved = true;
          glow.classList.add('is-visible');
        }

        updateSurfaceSheen(targetX, targetY);

        if (rafId === null) {
          rafId = window.requestAnimationFrame(tick);
        }
      },
      { passive: true }
    );

    document.addEventListener('pointerleave', () => {
      glow.classList.remove('is-visible');
      for (let i = 0; i < surfaces.length; i += 1) {
        surfaces[i].style.setProperty('--sheen-opacity', '0');
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    initSeasonalParticles();
    initMouseLighting();
  });
})();
