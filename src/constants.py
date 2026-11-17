"""
Shared constants for AnkiDash.
"""

# Dark color palette
COLORS = {
    'bg_canvas': '#0b0c0e',
    'bg_secondary': '#181b23',
    'border': '#2a2d3a',
    'text_primary': '#e0e0e0',
    'text_secondary': '#8b8fa3',
    'text_muted': '#5a5e72',
    'primary': '#5b8dff',
    'secondary': '#b07aff',
    'success': '#2dd4a8',
    'warning': '#f0b429',
    'danger': '#f25f5c',
    'info': '#29b6f6',
}

# Shared dark chart layout
DARK_CHART_LAYOUT = dict(
    plot_bgcolor='#111217',
    paper_bgcolor='#111217',
    font=dict(color='#8b8fa3', size=11),
    margin=dict(l=40, r=32, t=36, b=32),
    legend=dict(
        orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1,
        font=dict(color='#8b8fa3', size=10),
    ),
)

DARK_CHART_AXIS = dict(
    showgrid=True, gridwidth=1, gridcolor='#2a2d3a',
    zeroline=False,
    tickfont=dict(color='#5a5e72', size=10),
    title_font=dict(color='#8b8fa3', size=11),
)

# Custom HTML/CSS template for the Dash app
INDEX_STRING = '''
<!DOCTYPE html>
<html>
    <head>
        {%metas%}
        <title>{%title%}</title>
        {%favicon%}
        {%css%}
        <style>
            *, *::before, *::after { box-sizing: border-box; }

            /* Dark scrollbars (page, dropdown menus, overflow areas) */
            html { color-scheme: dark; scrollbar-color: #2a2d3a #0b0c0e; }
            ::-webkit-scrollbar { width: 10px; height: 10px; }
            ::-webkit-scrollbar-track { background: #0b0c0e; }
            ::-webkit-scrollbar-thumb {
                background: #2a2d3a;
                border: 2px solid #0b0c0e;
                border-radius: 5px;
            }
            ::-webkit-scrollbar-thumb:hover { background: #3a3e50; }
            ::-webkit-scrollbar-corner { background: #0b0c0e; }

            body {
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
                background: #0b0c0e;
                color: #e0e0e0;
                min-height: 100vh;
                margin: 0;
            }

            /* Dashboard container */
            .dashboard {
                max-width: 1800px;
                margin: 0 auto;
                padding: 8px 12px;
            }

            /* Top bar */
            .top-bar {
                display: flex;
                align-items: center;
                padding: 6px 12px;
                background: #181b23;
                border: 1px solid #2a2d3a;
                border-radius: 4px;
                margin-bottom: 8px;
                flex-wrap: wrap;
            }
            .top-bar__title {
                font-size: 15px;
                font-weight: 600;
                color: #e0e0e0;
                padding: 0 16px 0 4px;
                white-space: nowrap;
            }
            .top-bar__controls {
                display: flex;
                align-items: center;
                gap: 14px;
                padding: 6px 14px;
                flex-wrap: wrap;
                margin-left: auto;
            }
            .top-bar__separator {
                width: 1px;
                height: 24px;
                background: #2a2d3a;
            }
            .top-bar__group {
                display: flex;
                align-items: center;
                gap: 8px;
            }
            .top-bar__label {
                font-size: 11px;
                color: #5a5e72;
                white-space: nowrap;
            }
            .top-bar__actions {
                display: flex;
                align-items: center;
                gap: 6px;
            }

            /* Top-bar controls share one height (27px): 12px/17px text,
               4px vertical padding, 1px border */
            .segmented { display: flex; }
            .segmented label {
                padding: 4px 10px; font-size: 12px; font-weight: 500; line-height: 17px;
                cursor: pointer; color: #8b8fa3; background: #181b23;
                border: 1px solid #2a2d3a; border-left: none;
            }
            .segmented label:first-child { border-left: 1px solid #2a2d3a; border-radius: 3px 0 0 3px; }
            .segmented label:last-child { border-radius: 0 3px 3px 0; }
            .segmented label:hover { color: #e0e0e0; }
            .segmented input { display: none; }
            .segmented--small label { padding: 0 6px; font-size: 10px; line-height: 16px; }
            .segmented label:has(input:checked) {
                color: #fff; background: #5b8dff; border-color: #5b8dff;
            }
            .top-bar__btn {
                font: inherit; font-size: 12px; font-weight: 500; line-height: 17px;
                padding: 4px 12px; border: 1px solid transparent; border-radius: 3px;
                color: #fff; cursor: pointer;
            }
            .top-bar__btn:hover { filter: brightness(1.1); }
            .top-bar__btn:disabled, .sim-run-btn:disabled { opacity: 0.6; cursor: progress; filter: none; }
            #last-sync-indicator { font-variant-numeric: tabular-nums; }
            .top-bar__btn--sync:disabled { animation: busy-pulse 1s ease-in-out infinite alternate; }
            @keyframes busy-pulse { from { opacity: 0.9; } to { opacity: 0.4; } }
            .top-bar__btn--sync { background: #2dd4a8; }
            .top-bar__btn--upload { background: #5b8dff; }

            /* Stat strip */
            .stat-strip {
                display: flex;
                align-items: center;
                justify-content: space-around;
                gap: 6px;
                padding: 6px 12px;
                background: #111217;
                border: 1px solid #2a2d3a;
                border-radius: 4px;
                margin-bottom: 8px;
                flex-wrap: wrap;
            }
            .stat-item {
                display: flex;
                flex-direction: column;
                align-items: center;
                padding: 2px 10px;
                min-width: 80px;
            }
            .stat-item__value {
                font-size: 18px;
                font-weight: 700;
                line-height: 1.2;
            }
            .stat-item__sub {
                font-size: 11px;
                color: #8b8fa3;
                line-height: 1.3;
                white-space: nowrap;
            }
            .stat-item__delta {
                font-size: 11px;
                font-weight: 600;
                margin-left: 4px;
            }
            .stat-item__label {
                font-size: 10px;
                color: #5a5e72;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                line-height: 1.3;
            }

            /* Chart grid */
            .chart-panel {
                background: #111217;
                border: 1px solid #2a2d3a;
                border-radius: 4px;
                padding: 4px;
                min-height: 0;
            }

            /* Chart grid (behaviour in assets/grid.js) */
            .chart-grid {
                display: grid;
                grid-template-columns: repeat(3, minmax(0, 1fr));
                grid-auto-rows: 300px;
                gap: 8px;
            }
            .grid-panel { position: relative; min-width: 0; }
            .grid-panel__corner {
                position: absolute; top: 3px; right: 18px; z-index: 2;
                display: flex; align-items: center; gap: 4px;
            }
            .grid-panel__grip {
                padding: 0 10px; border-radius: 3px;
                font-size: 12px; color: #5a5e72; cursor: grab;
                user-select: none; touch-action: none;
                opacity: 0; transition: opacity 0.15s;
            }
            .backlog-toggle label {
                display: flex; align-items: center; gap: 4px;
                color: #8b8fa3; font-size: 10px; cursor: pointer;
                white-space: nowrap;
            }
            .backlog-toggle input { margin: 0; accent-color: #f0b429; }
            .grid-panel:hover .grid-panel__grip,
            .grid-panel.is-moving .grid-panel__grip { opacity: 1; }
            .grid-panel__grip:hover { background: #2a2d3a; color: #e0e0e0; }
            .grid-panel__resize {
                position: absolute; top: 0; right: -7px; width: 12px; height: 100%;
                z-index: 2; cursor: ew-resize; touch-action: none;
            }
            .grid-panel__resize::after {
                content: ''; position: absolute; top: 25%; bottom: 25%; left: 5px;
                width: 2px; border-radius: 1px; background: #5b8dff;
                opacity: 0; transition: opacity 0.15s;
            }
            .grid-panel__resize:hover::after,
            .grid-panel.is-resizing .grid-panel__resize::after { opacity: 1; }
            .grid-panel.is-moving { outline: 1px dashed #5b8dff; }
            body.grid-busy { user-select: none; }
            .grid-reset {
                display: block; margin: 6px 0 0 auto; padding: 2px 4px;
                background: none; border: none; font: inherit; font-size: 11px;
                color: #8b8fa3; cursor: pointer;
            }
            .grid-reset:hover { color: #e0e0e0; text-decoration: underline; }
            .grid-reset[hidden] { display: none; }
            .dash-graph .gtitle, .dash-graph .xtitle, .dash-graph .ytitle {
                pointer-events: all; cursor: help;
            }
            .chart-hint {
                position: fixed; z-index: 1000; max-width: 280px;
                padding: 6px 9px; border: 1px solid #3a3e50; border-radius: 4px;
                background: #181b23; color: #e0e0e0; font: 12px/1.4 sans-serif;
                white-space: pre-line; pointer-events: none;
            }
            body.grid-busy .js-plotly-plot { pointer-events: none; }
            @media (max-width: 900px) {
                .chart-grid { grid-template-columns: minmax(0, 1fr); }
                .grid-panel { grid-column: auto !important; }
                .grid-panel__resize { display: none; }
            }

            /* Forecast simulator */
            .sim-section { margin-top: 20px; }
            .sim-header {
                display: flex; justify-content: space-between; align-items: flex-end;
                flex-wrap: wrap; gap: 16px; margin-bottom: 10px;
            }
            .section__title { font-size: 15px; font-weight: 600; color: #e0e0e0; margin: 0; }
            .section__desc { font-size: 12px; color: #8b8fa3; margin: 2px 0 0; }
            .sim-controls { display: flex; align-items: flex-end; gap: 12px; flex-wrap: wrap; }
            .sim-input { display: flex; flex-direction: column; gap: 3px; }
            .sim-input__label { font-size: 10px; color: #8b8fa3; text-transform: uppercase; letter-spacing: 0.4px; }
            .sim-input__wrap { display: flex; align-items: center; gap: 4px; }
            .sim-input__field {
                width: 84px; padding: 5px 8px; font-size: 13px;
                background: #181b23; color: #e0e0e0;
                border: 1px solid #2a2d3a; border-radius: 4px;
            }
            .sim-input__field:focus { outline: none; border-color: #5b8dff; }
            .sim-input__suffix { font-size: 12px; color: #8b8fa3; }
            .sim-run-btn {
                padding: 6px 18px; font-size: 13px; font-weight: 600;
                background: #5b8dff; color: #fff; border: none; border-radius: 4px; cursor: pointer;
            }
            .sim-run-btn:hover { background: #7aa2ff; }
            .sim-charts { display: flex; gap: 8px; }
            @media (max-width: 900px) { .sim-charts { flex-direction: column; } }

            /* Toast message */
            .toast-msg {
                position: fixed;
                top: 12px;
                right: 12px;
                z-index: 1000;
                padding: 8px 14px;
                border-radius: 4px;
                font-size: 12px;
                max-width: 360px;
                box-shadow: 0 4px 12px rgba(0,0,0,0.5);
            }
            .toast-msg__close { margin-left: 10px; font-size: 14px; line-height: 1; opacity: 0.7; }

            /* AnkiWeb login panel */
            .login-panel {
                position: fixed;
                top: 48px;
                right: 12px;
                z-index: 999;
                width: 240px;
                flex-direction: column;
                gap: 8px;
                padding: 14px;
                background: #111217;
                border: 1px solid #2a2d3a;
                border-radius: 4px;
                box-shadow: 0 4px 12px rgba(0,0,0,0.5);
            }
            .login-panel__title { font-size: 13px; font-weight: 600; color: #e0e0e0; }
            .login-panel__field { width: 100%; box-sizing: border-box; }
            .login-panel__note { font-size: 11px; color: #5a5e72; }

            /* ---- Dash component dark overrides ---- */

            /* Dropdown button */
            button.dash-dropdown {
                background-color: #181b23 !important;
                border: 1px solid #2a2d3a !important;
                color: #e0e0e0 !important;
                border-radius: 3px !important;
            }
            button.dash-dropdown:hover {
                border-color: #5b8dff !important;
            }
            .top-bar button.dash-dropdown {
                min-height: 27px !important;
                height: 27px !important;
                padding: 0 !important;
                font-size: 12px !important;
                font-weight: 500 !important;
            }
            .top-bar .dash-dropdown-trigger {
                min-height: 0 !important;
                height: 100%;
                padding: 0 8px !important;
            }
            .dash-dropdown-trigger-icon {
                color: #5a5e72 !important;
            }
            .dash-dropdown-value,
            .dash-dropdown-value-item {
                color: #e0e0e0 !important;
            }

            /* Dropdown menu (popover content) */
            .dash-dropdown-content {
                background-color: #181b23 !important;
                border: 1px solid #2a2d3a !important;
                box-shadow: 0 4px 12px rgba(0,0,0,0.5) !important;
            }
            .dash-dropdown-search-container {
                background-color: #111217 !important;
                border-color: #2a2d3a !important;
            }
            .dash-dropdown-search {
                background-color: #111217 !important;
                border-color: #2a2d3a !important;
                color: #e0e0e0 !important;
            }
            .dash-dropdown-search::placeholder {
                color: #5a5e72 !important;
            }
            .dash-dropdown-search-icon {
                color: #5a5e72 !important;
            }
            .dash-dropdown-option {
                background-color: #181b23 !important;
                color: #e0e0e0 !important;
            }
            .dash-dropdown-option:hover,
            .dash-dropdown-option[data-highlighted] {
                background-color: #2a2d3a !important;
            }
            .dash-dropdown-option[data-state="checked"] {
                color: #5b8dff !important;
            }

            /* Responsive breakpoints */
            @media (max-width: 768px) {
                .top-bar {
                    flex-direction: column;
                    align-items: flex-start;
                }
                .top-bar__title {
                    margin-right: 0;
                }
                .stat-strip {
                    justify-content: center;
                }
            }
        </style>
    </head>
    <body>
        {%app_entry%}
        <footer>
            {%config%}
            {%scripts%}
            {%renderer%}
        </footer>
        <script>
        /* Explanatory hints for chart and axis titles, and for any element's
           title attribute (pywebview doesn't show native title tooltips). */
        (function () {
            var HINTS = {
                'daily-reviews': {
                    title: 'Bars count review answers, including learning repetitions, with a trailing 7-day average and zero-review dates. Today may be partial. Sessions mode uses study days. Estimated due reconstructs cards due from recorded positive intervals; Include backlog adds overdue cards at the start of each date. Past rescheduling, deck membership and suspension changes can affect the estimate.',
                    x: 'Calendar date (or session index in sessions mode).',
                    y: 'Bars count review answers; Estimated due counts cards.'
                },
                'retention': {
                    title: 'Share of reviews recalled each month vs what FSRS predicted. Reviews within a day of the previous one (learning steps) are left out.',
                    y: 'Percent of reviews rated Hard, Good or Easy.'
                },
                'chart-known-words': {
                    title: 'Estimated cards known over time, summing the retrievability of every seen card.',
                    y: 'Number of known cards.'
                },
                'chart-future-load': {
                    title: 'Upcoming due cards as a calendar heatmap, with a 7-day average trend.',
                    y: 'Average cards due per day.'
                },
                'chart-calibration': {
                    title: 'FSRS-predicted recall vs your observed recall.',
                    x: 'FSRS-predicted probability of recall.',
                    y: 'Fraction you actually recalled.'
                },
                'retrievability': {
                    title: 'Distribution of current recall probability across your cards.',
                    x: 'Probability of recalling the card now.',
                    y: 'Number of cards.'
                },
                'stability': {
                    title: 'Distribution of memory stability across your cards.',
                    x: 'Days until recall falls to 90%.',
                    y: 'Number of cards.'
                },
                'chart-retention-workload': {
                    title: 'Anki’s workload estimate for each desired-retention target, relative to your current setting.',
                    x: 'Desired retention setting.',
                    y: 'Review time relative to the current setting, including relearning after lapses.'
                },
                'hourly': {
                    title: 'Success rate by hour of day, with the number of reviews done in each hour as bars.',
                    x: 'Hour of day the review was done.',
                    y: 'Percent of reviews rated Hard, Good or Easy in that hour.'
                },
                'recall-rate': {
                    title: 'Share of reviews answered correctly over time.',
                    x: 'Calendar date (or session index in sessions mode).',
                    y: 'Percent of reviews rated Hard, Good or Easy.'
                },
                'review-speed': {
                    title: 'Average seconds spent per card over time.',
                    x: 'Calendar date (or session index in sessions mode).',
                    y: 'Seconds spent per card.'
                },
                'difficulty': {
                    title: 'Distribution of FSRS difficulty across your cards.',
                    x: 'FSRS difficulty (0 easy to 10 hard).',
                    y: 'Number of cards.'
                },
                'load-intro': {
                    title: 'Estimated scheduled review rate contributed by cards, grouped by when they were introduced.',
                    x: 'Month the cards were first introduced.',
                    y: 'Estimated reviews per day from those cards (Σ 1/stored interval).'
                },
                'load-trend': {
                    title: 'Estimated scheduled review rate over time, reconstructed from stored review intervals.',
                    x: 'Calendar date.',
                    y: 'Estimated reviews per day from stored intervals (Σ 1/interval).'
                },
                'lapse-load': {
                    title: 'Estimated scheduled review rate from cards with each lapse count.',
                    x: 'Number of times the card has lapsed.',
                    y: 'Estimated reviews per day from those cards (Σ 1/stored interval).'
                },
                'fatigue': {
                    title: 'Success rate as a study session progresses.',
                    x: 'Card position within a session.',
                    y: 'Percent of reviews rated Hard, Good or Easy at that position.'
                },
                'chart-sim-memorized': {
                    title: 'Projected future knowledge under the simulator settings above.',
                    x: 'Projected future date.',
                    y: 'Projected cards known.'
                },
                'chart-sim-reviews': {
                    title: 'Projected future daily reviews under the simulator settings above.',
                    x: 'Projected future date.',
                    y: 'Projected reviews per day.'
                }
            };

            var hint = document.createElement('div');
            hint.className = 'chart-hint';
            hint.hidden = true;
            document.body.appendChild(hint);
            document.addEventListener('pointermove', function (e) {
                // Take the title over, so browsers don't show both tooltips
                var tagged = e.target.closest('[title], [data-hint]');
                if (tagged && tagged.title) {
                    tagged.dataset.hint = tagged.title;
                    tagged.removeAttribute('title');
                }
                var label = e.target.closest('.gtitle, .xtitle, .ytitle');
                var graph = label && label.closest('.dash-graph');
                // Panels with views: hints follow the selected view
                var view = graph && graph.parentNode.querySelector('.segmented input:checked');
                var tips = graph && HINTS[view ? view.value : graph.id];
                var key = label && (label.classList.contains('gtitle') ? 'title'
                    : label.classList.contains('xtitle') ? 'x' : 'y');
                var message = tagged ? tagged.dataset.hint : tips && tips[key];
                hint.hidden = !message;
                if (!message) return;
                hint.textContent = message;
                hint.style.left = Math.max(8, Math.min(e.clientX + 12,
                    window.innerWidth - hint.offsetWidth - 8)) + 'px';
                hint.style.top = Math.max(8, Math.min(e.clientY + 12,
                    window.innerHeight - hint.offsetHeight - 8)) + 'px';
            });
            document.addEventListener('pointerleave', function () { hint.hidden = true; });
        })();
        </script>
    </body>
</html>
'''
