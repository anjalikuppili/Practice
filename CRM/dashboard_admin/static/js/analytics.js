/**
 * analytics.js  —  User Analytics Dashboard  v2.0
 *
 * Modules (all self-contained, no globals leaked):
 *   1. CountUp       — animates hero metric numbers
 *   2. RowStagger    — staggers table row entry animations
 *   3. LiveUsers     — polls /user-analytics/live/ every 30s
 *   4. TodayFilter   — "Today" quick-filter button
 *   5. SortHeaders   — clickable column sort headers
 *   6. SearchDebounce — auto-submits search after typing pause
 *
 * Rules:
 *   ✅ Vanilla JS only — no frameworks, no jQuery
 *   ✅ IIFE-wrapped — zero global scope pollution
 *   ✅ Endpoint URL read from window.UA_CONFIG (set in template)
 *   ✅ HTML-escaped before DOM insertion (XSS-safe)
 *   ✅ All fetch errors caught silently (non-critical UI)
 *   ✅ Respects prefers-reduced-motion
 */

(function () {
    'use strict';

    /* ══════════════════════════════════════════════════════════
       CONFIGURATION
       Values injected by the Django template via window.UA_CONFIG
    ══════════════════════════════════════════════════════════ */
    const CFG = window.UA_CONFIG || {};

    const LIVE_ENDPOINT    = CFG.liveEndpoint || '/user-analytics/live/';
    const CSRF_TOKEN       = CFG.csrfToken    || '';
    const LIVE_INTERVAL_MS = 60_000;   // Poll every 60 seconds (optimized from 30s)
    const COUNTUP_DURATION = 700;      // ms for number count-up animation
    const SEARCH_DEBOUNCE  = 800;      // ms to wait after last keystroke
    const ROW_STAGGER_MS   = 40;       // ms between each row's animation


    /* ══════════════════════════════════════════════════════════
       UTILITY — HTML escape (XSS protection)
       All server data rendered via JS must pass through this.
    ══════════════════════════════════════════════════════════ */
    function esc(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g,  '&amp;')
            .replace(/</g,  '&lt;')
            .replace(/>/g,  '&gt;')
            .replace(/"/g,  '&quot;')
            .replace(/'/g,  '&#x27;');
    }


    /* ══════════════════════════════════════════════════════════
       UTILITY — Detect reduced motion preference
    ══════════════════════════════════════════════════════════ */
    function prefersReducedMotion() {
        return window.matchMedia &&
               window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 1 — COUNT-UP ANIMATION
       Animates a number from 0 → data-target using easeOutCubic.
       Skipped if reduced-motion is preferred.
    ══════════════════════════════════════════════════════════ */
    function animateCount(el) {
        const target = parseInt(el.dataset.target || '0', 10);
        if (isNaN(target)) { el.textContent = '0'; return; }

        // Skip animation — just show value immediately
        if (prefersReducedMotion() || target === 0) {
            el.textContent = target;
            return;
        }

        const startTime = performance.now();

        function tick(now) {
            const elapsed  = now - startTime;
            const progress = Math.min(elapsed / COUNTUP_DURATION, 1);
            // easeOutCubic: fast start, gentle finish
            const eased    = 1 - Math.pow(1 - progress, 3);
            el.textContent = Math.round(target * eased);
            if (progress < 1) requestAnimationFrame(tick);
        }

        requestAnimationFrame(tick);
    }

    function initCountUps() {
        document.querySelectorAll('[data-target]').forEach(animateCount);
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 2 — TABLE ROW STAGGER
       Sets animation-delay on each tbody tr so they cascade in.
       CSS animation (ua-row-in) handles the actual motion.
    ══════════════════════════════════════════════════════════ */
    function initRowStagger() {
        if (prefersReducedMotion()) return;

        document.querySelectorAll('.ua-table tbody tr').forEach((row, i) => {
            row.style.animationDelay = `${i * ROW_STAGGER_MS}ms`;
        });
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 3 — LIVE USERS STRIP
       Fetches /user-analytics/live/ and renders chips.
       Runs immediately on load, then every LIVE_INTERVAL_MS.
    ══════════════════════════════════════════════════════════ */

    /**
     * Format seconds-ago into a short human string.
     * e.g. 45 → "45s"  |  130 → "2m"
     */
    function formatSince(seconds) {
        if (seconds < 60)   return `${seconds}s`;
        if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
        return `${Math.floor(seconds / 3600)}h`;
    }

    /**
     * Build the HTML for a single live user chip.
     * All values are escaped — server data is not trusted here.
     */
    function buildChip(user, index) {
        return `
            <span class="ua-live-chip" style="animation-delay:${index * 55}ms">
                <span class="ua-live-chip__dot"></span>
                <span>${esc(user.name)}</span>
                <span class="ua-live-chip__role">${esc(user.role)}</span>
                <span class="ua-live-chip__since">${formatSince(user.since)}</span>
            </span>
        `.trim();
    }

    /**
     * Inject live user chips into the strip.
     * Fully replaces inner content — no incremental DOM updates
     * needed since this is a small, bounded list (max 15).
     */
    function renderLiveUsers(users) {
        const container = document.getElementById('ua-live-users');
        if (!container) return;

        if (!Array.isArray(users) || users.length === 0) {
            container.innerHTML =
                '<span class="ua-live-bar__empty">No users online right now.</span>';
            return;
        }

        container.innerHTML = users.map(buildChip).join('');

        // Also update the "Online Now" hero card live
        const onlineCard = document.getElementById('ua-count-online');
        if (onlineCard) {
            onlineCard.dataset.target = String(users.length);
            animateCount(onlineCard);
        }
    }

    async function fetchLiveUsers() {
        try {
            const res = await fetch(LIVE_ENDPOINT, {
                method:      'GET',
                credentials: 'same-origin',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-CSRFToken':      CSRF_TOKEN,
                },
            });

            // Non-2xx responses are silently ignored (e.g. if session expired)
            if (!res.ok) return;

            const data = await res.json();
            renderLiveUsers(data.users || []);

        } catch (_err) {
            // Network error or JSON parse failure — non-critical, fail silently
        }
    }

    function initLivePolling() {
        fetchLiveUsers();                             // Immediate first render
        setInterval(() => {
            if (document.visibilityState === "visible") {
                fetchLiveUsers();
            }
        }, LIVE_INTERVAL_MS);
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 4 — TODAY QUICK-FILTER
       Sets from_date and to_date to today, then submits form.
    ══════════════════════════════════════════════════════════ */
    function initTodayButton() {
        const btn  = document.getElementById('ua-today-btn');
        const form = document.getElementById('ua-filter-form');
        if (!btn || !form) return;

        btn.addEventListener('click', function () {
            // Build today's date in YYYY-MM-DD using local time
            const now    = new Date();
            const yyyy   = now.getFullYear();
            const mm     = String(now.getMonth() + 1).padStart(2, '0');
            const dd     = String(now.getDate()).padStart(2, '0');
            const today  = `${yyyy}-${mm}-${dd}`;

            const fromEl = form.querySelector('[name="from_date"]');
            const toEl   = form.querySelector('[name="to_date"]');
            if (fromEl) fromEl.value = today;
            if (toEl)   toEl.value   = today;

            // Reset to page 1
            const pageEl = document.getElementById('ua-page-input');
            if (pageEl) pageEl.value = '1';

            form.submit();
        });
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 5 — SORTABLE COLUMN HEADERS
       Clicking a .ua-th-sort injects or updates a hidden
       [name="sort"] input and submits the filter form.
       Toggles between asc/desc on repeated clicks.
    ══════════════════════════════════════════════════════════ */
    function initSortHeaders() {
        const form = document.getElementById('ua-filter-form');
        if (!form) return;

        document.querySelectorAll('.ua-th-sort').forEach(function (th) {
            th.addEventListener('click', function () {
                const current  = th.dataset.current  || '';
                const sortAsc  = th.dataset.sortAsc  || '';
                const sortDesc = th.dataset.sortDesc || '';

                // If currently sorted descending on this col → flip to asc
                // Otherwise → go descending (shows highest values first)
                const next = (current === sortDesc) ? sortAsc : sortDesc;

                // Get or create the hidden sort input
                let sortInput = form.querySelector('[name="sort"]');
                if (!sortInput) {
                    sortInput      = document.createElement('input');
                    sortInput.type = 'hidden';
                    sortInput.name = 'sort';
                    form.appendChild(sortInput);
                }
                sortInput.value = next;

                // Always reset to page 1 when sorting changes
                const pageEl = document.getElementById('ua-page-input');
                if (pageEl) pageEl.value = '1';

                form.submit();
            });
        });
    }


    /* ══════════════════════════════════════════════════════════
       MODULE 6 — SEARCH INPUT DEBOUNCE
       Auto-submits the filter form 800ms after the user
       stops typing — avoids a submit on every keystroke.
    ══════════════════════════════════════════════════════════ */
    function initSearchDebounce() {
        const input = document.getElementById('ua-search');
        const form  = document.getElementById('ua-filter-form');
        if (!input || !form) return;

        let debounceTimer = null;

        input.addEventListener('input', function () {
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(function () {
                // Reset to page 1 on every new search
                const pageEl = document.getElementById('ua-page-input');
                if (pageEl) pageEl.value = '1';
                form.submit();
            }, SEARCH_DEBOUNCE);
        });

        // If user presses Enter, submit immediately (clear debounce)
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                clearTimeout(debounceTimer);
                const pageEl = document.getElementById('ua-page-input');
                if (pageEl) pageEl.value = '1';
                // Let the form submit naturally via Enter
            }
        });
    }


    /* ══════════════════════════════════════════════════════════
       INIT — Wire up all modules on DOMContentLoaded
    ══════════════════════════════════════════════════════════ */
    function init() {
        initCountUps();
        initRowStagger();
        initLivePolling();
        initTodayButton();
        initSortHeaders();
        initSearchDebounce();
    }

    // DOMContentLoaded may already have fired if script is deferred
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})(); // end IIFE