# AGENTS.md

## Project overview

Interactive Plotly Dash dashboard for analysing Anki flashcard reviews on FSRS-enabled decks. Syncs from AnkiWeb in the background (at startup, then every 30 min, once logged in); also supports manual sync and .apkg upload. The page polls for new data and refreshes itself.

## File map

```
src/
  __init__.py
  app.py                    – Slim orchestrator: Dash init, layout, callback registration, entry point
  desktop.py                – Desktop entry point: pywebview window + Dash on a free port in a thread
  config.py                 – Project root + single DB path (data/anki.db)
  constants.py              – COLORS, DARK_CHART_LAYOUT, INDEX_STRING (HTML/CSS template)
  layout.py                 – create_stat_card, create_section_container, tab builders, create_main_layout
  assets/grid.js            – Chart grid move/resize (plain CSS grid, order + widths in localStorage); shows/handles the #grid-reset button
  assets/plotly-cartesian.min.js – plotly.js cartesian build, served instead of Dash's full bundle (app.py drops it from `dcc._js_dist`); must match `plotly.offline.get_plotlyjs_version()`, so replace it when upgrading plotly
  callbacks.py              – All @callback functions + parse_time_range
  charts_session.py         – Daily reviews + upcoming reviews charts, session-mode helpers
  charts_card.py            – Card/analytics chart functions (pure: DataFrame → Figure)
  upload_handler.py         – .apkg file upload processing
  anki_sync.py              – AnkiWeb login + full download → data/anki.db via the `anki` package (skipped when `sync_status` on the current anki.db reports no changes; a lock keeps the background and button syncs apart); sync key in data/ankiweb.json, last successful sync in data/last_sync.json (`get_last_sync_time()`)
  data_loader.py            – All SQL queries, FSRS calculations, DataFrame construction, summary stats
  fsrs_engine.py            – FSRS analytics on Anki's backend (`anki` package) (see below)
pyproject.toml              – Project metadata + dependencies (numpy, zstandard, pandas, dash, plotly, pywebview, anki); managed with uv
uv.lock                     – Pinned dependency lockfile
scripts/install-launcher.sh – Builds ~/Applications/AnkiDash.app (macOS) pointing at this checkout
assets/icon.png             – 1024px app icon (converted to .icns by the install script)
scripts/make-icon.py        – Renders assets/icon.png with AppKit
data/                       – Not tracked. Contains single anki.db snapshot
```

## Architecture

### Data flow

```
.apkg file → upload via UI → data/anki.db
   or
AnkiWeb → background sync / Sync button → data/anki.db
                                   ↓
                            src/data_loader.py   (SQL → pandas DataFrames)
                                   ↓
                     src/charts_session.py / src/charts_card.py  (DataFrames → Plotly figures)
                                   ↓
                            src/callbacks.py     (orchestrates data → charts → layout)
                                   ↓
                              src/app.py          (Dash init + layout assembly)
```

### Module dependency graph (no cycles)

```
constants.py            (leaf – zero internal deps)
    ^
    |--- layout.py
    |--- charts_session.py  (+ data_loader)
    |--- charts_card.py
    |
    +--- callbacks.py   (+ layout, charts_session, charts_card, data_loader, upload_handler, anki_sync)
              ^
              |
           app.py       (+ constants, layout, anki_sync)
```

### config.py

Simple path helpers. Key exports:

- `DATA_DIR` – project `data/` directory (sync, upload and last-sync file all live here)
- `get_db_path()` – returns `data/anki.db` (single snapshot, no date selection)

### data_loader.py

Data layer. Plain SQL goes through `connect_db()` (sqlite3); anything Anki computes (FSRS retrievability, future-due counts, rollover, deck names) goes through `open_collection()`, which opens data/anki.db as an Anki `Collection` under a lock (the backend raises DBError on concurrent opens; Dash runs callbacks in parallel). `deck_search(deck_id)` is the Anki-search twin of `build_deck_filter`. Every function a callback calls is wrapped in `@per_db`: an `lru_cache` keyed on (anki.db inode, current hour). Sync and upload `os.replace` the file, so the inode changes; mtime can't be used because Anki writes to the file itself on first use after a download. Cached DataFrames are shared, so never mutate them in place.

**Session-level queries:**
- `get_daily_reviews(review_days)` – reviews, successes and minutes per Anki day, with `first_review_date` in DataFrame attrs for calendar-average padding
- `get_session_data(review_days)` / `get_hourly_stats(review_days)` – per-day success rate + speed, per-hour stats (panel views)
- `get_load_timeseries()` – Σ(1/interval) per day, reconstructed from the revlog (Load Trend)
- `get_estimated_due()` – due-card counts and start-of-day backlog per Anki day, reconstructed from the revlog: a review's interval counts from its day, a reschedule's (type 4) from the card's last review (how Anki logs FSRS rescheduling and Set Due Date); cards rescheduled into the past or left in a learning step overnight join the backlog; filtered-deck previews are ignored. Uses current deck membership and excludes currently suspended cards; today's values match Anki's due today + overdue

**Card-level queries:**
- `get_card_data()` – learning/review cards: stability, difficulty, retrievability via Anki's SQL functions (`extract_fsrs_variable`, `extract_fsrs_retrievability`; values rounded back from float32)

**Summaries:**
- `get_overview_stats()` – review cards, review count, total hours
- `calculate_daily_load()` – Σ(1/stored interval) for review cards; an estimated scheduled review rate
- `get_card_load()` → `get_load_by_introduction()` / `get_lapse_load()` – that rate per card, by introduction month / lapse count (panel views)
- `get_future_load_forecast(days_ahead)` – due counts per day from Anki's `graphs().future_due` (day 0 = Anki's today)

- `get_study_stats()` – days with reviews (by Anki's day): all time, last 30 days, current streak
- `get_workload_summary()` – overdue, due today, due this week (today included), all from `future_due`
- `data_version()` – [anki.db inode, Anki's current day]; the page polls it to know when to refresh

**Key SQL conventions:**
- Anki day: `anki_date_sql()` (local date shifted back by the rollover hour); `anki_today()` is Anki's current day
- `r.type != 4` excludes manual reschedules
- `c.queue != -1` excludes suspended cards
- Review timestamps are `r.id/1000` (ms → seconds since epoch)
- Due dates for review cards: `collection_start + timedelta(days=c.due)`

### fsrs_engine.py

FSRS analytics layer. Memory states, presets, the simulator and the workload
estimate all come from Anki's own backend via the `anki` package, so they match
what Anki schedules with. `open_collection()` (in data_loader) opens data/anki.db as an Anki `Collection`;
plain sqlite3 reads keep working alongside it.

- `get_deck_fsrs_configs()` – deck_id → decay/desired retention/daily
  limits from `col.decks.config_dict_for_deck_id` (17/19-param sets migrated
  to 21 by appending `[0,0]` / `[0,0.5]`). "All decks" uses the preset of the
  deck with the most review cards (`_main_config`).
- `replay_reviews(deck_id)` – one row per genuine review (types 0-3, ease 1-4,
  card still in collection) with predicted retrievability + stability after,
  from `col.card_stats_data(cid).revlog[*].memory_state`
  (exact match to `cards.data`). Cached via `per_db`.
- `get_known_words_timeseries` – Σ retrievability over all seen cards per day
  (hero chart, full-width row)
- `get_calibration_data` / `get_calibration_summary` – predicted vs observed
  recall, equal-count bins, Wilson CIs; same-day reviews excluded
- `get_retention_workload_curve` – Anki's `get_retention_workload` (deck
  options' "help me decide"): review time cost at 70–99% retention incl.
  relearning, shown relative to the current setting (1×)
- `get_true_retention` – Anki's true retention (Stats screen) for week/month/year via `graphs()`;
  30-day value in the stat strip, week/month/year in its tooltip
- `get_retention_timeseries` – monthly observed vs predicted recall on the
  calibration sample, Wilson CIs (Retention chart)
- `get_fatigue_curve` – accuracy/answer-time vs within-session position
  (sessions split on >30 min gaps; a Daily Reviews view)
- `simulate_future` – Anki's FSRS simulator (`simulate_fsrs_review`),
  seeded with the deck's current cards and preset; returns per-day memorized
  (Σ retrievability) and reviews. Powers the Forecast Simulator section
  (controls + 2 charts, below the grid).

FSRS-6 forgetting curve used throughout: `R(t) = (1 + factor·t/S)^decay`,
`decay = −w20`, `factor = 0.9^(1/decay) − 1`.

### constants.py

Shared styling constants used across all dashboard modules:
- `COLORS` dict – primary palette for charts
- `DARK_CHART_LAYOUT` / `DARK_CHART_AXIS` – shared Plotly dark theme
- `INDEX_STRING` – custom HTML/CSS template for `app.index_string`

### layout.py

Layout builders:
- `create_stat_item(value, label, sub, color, title)` – one stat in the stat strip; `sub` is a visible detail line, `title` a definition tooltip
- `DEFAULT_GRID` – the chart grid's charts, order and default widths
- `PANEL_VIEWS` – panels with alternate views (panel id → [(tab label, view)], first = default; a panel's views share axes or show the same quantity another way), picked with small `_segmented` tabs in the panel's corner (`<panel>-view`, remembered via persistence)
- `_segmented(id, options)` – top-bar toggle (Range, X-axis): `dcc.RadioItems` styled by the `.segmented` CSS class, value remembered via Dash `persistence`; the deck dropdown starts from `data/last_view.json`
- `_grid_panel(id, width)` – grid chart panel: move grip, resize handle, view tabs for `PANEL_VIEWS` panels, and a locally persisted Include backlog checkbox for Daily Reviews
- `create_main_layout()` – assembles the full page layout (top bar includes the `last-sync-indicator` span next to Sync/Upload, plus the hidden `ankiweb-login` panel; `data-poll` interval + `data-version` store; `grid-reset` button under the grid)

### charts_session.py

- Helpers: `get_time_period_markers()`, `add_session_time_markers()`, `_add_trend_with_ci()`
- Charts: `create_daily_reviews_chart` (per Anki day, given Anki's today: review-answer bars + trailing 7-calendar-day average including zero-review dates through today + Estimated due line with optional backlog; Sessions uses a 7-study-day average), `create_future_load_chart`; views: `create_hourly_chart`, `create_success_rate_chart`, `create_efficiency_chart` (both via `_session_scatter_chart`)

### charts_card.py

Pure functions – DataFrame in, Figure out:
- `create_known_words_chart`, `create_retention_chart`, `create_calibration_chart`, `create_retention_workload_chart`, `create_retrievability_distribution_chart`, `create_stability_distribution_chart`, `create_sim_memorized_chart`, `create_sim_reviews_chart`
- Views: `create_load_timeseries_chart`, `create_load_by_introduction_chart`, `create_lapse_load_chart`, `create_fatigue_chart`, `create_difficulty_distribution_chart`

### callbacks.py

All `@callback` functions + `parse_time_range` utility. The chart callbacks' figures are cached with `per_db` too (`update_card_charts` writes data/last_view.json, then calls the cached `_card_charts`). Charts with nothing to plot become a titled message via `_or_empty` (e.g. "No reviews in the last 7 days"). Toasts come from `_ok` (hides after 2s) / `_error` (stays until clicked):

| Callback | Trigger | Output |
|----------|---------|--------|
| `update_overview_container` | `backup-refresh-token` / `url` / deck | Stat strip (6 stats, each with a detail line) |
| `handle_backup_upload` | upload button | Processes .apkg uploads → data/anki.db |
| `handle_anki_sync` | sync button | Syncs from AnkiWeb → data/anki.db (button disabled and pulsing via `running`, same label so the top bar doesn't shift); toggles the login panel when not logged in |
| `handle_ankiweb_login` | login button / Enter in password | Stores AnkiWeb sync key, then syncs |
| `update_last_sync_indicator` | `backup-refresh-token` / `url` / `data-poll` | "Synced today HH:MM" / "Never synced" from data/last_sync.json (only successful Anki syncs, not uploads) |
| `auto_dismiss_upload_message` | interval | Hides a success toast after 2s |
| `dismiss_message_on_click` | toast click | Hides the toast |
| `record_data_version` | `backup-refresh-token` | `data-version` store: the data the page shows |
| `refresh_on_new_data` | `data-poll` (60s) | Bumps `backup-refresh-token` when `data_version()` changed (background sync, Anki day rollover) |
| `update_deck_options` | `backup-refresh-token` | Re-reads the deck dropdown's options |
| `update_card_charts` | time-range / refresh-token / deck | The panels without views: Known Cards, Calibration, Upcoming Reviews, Retention ⇄ Workload |
| `update_daily_reviews_panel` | Daily Reviews view / time-range / xaxis-mode / refresh-token / deck / Include backlog | Cached selected figure; backlog checkbox shown in Reviews view |
| `update_panel_view` (other `PANEL_VIEWS` panels) | `<panel>-view` / time-range / xaxis-mode / refresh-token / deck | The selected view's figure (cached `_view_figure`, built from `_VIEWS`) ; other views aren't computed until picked |

### app.py

Slim orchestrator:
1. `app = dash.Dash(...)` + `app.index_string = INDEX_STRING`
2. `app.layout = create_main_layout` (rebuilds on each page load so the saved deck is restored)
3. Side-effect import of `callbacks` (registers all `@callback` decorators)
4. Cache warm-up (`_warm_up`): computes the overview callback, cached card charts and each panel's default view for the last-used view (data/last_view.json, written by `update_card_charts`), so the first page load hits the cache without rewriting the saved view. Then a daemon thread (`_sync_forever`) syncs from AnkiWeb now and every 30 min (skips when not logged in or offline), re-warming when the data changed
5. `if __name__ == '__main__'` entry point

**Critical ordering:** app creation → layout → callback import → warm-up → background sync (callbacks reference component IDs created in layout). The page shows the data already on disk while the sync runs.

**Page layout** (top to bottom):

| Part | Contents |
|------|----------|
| Stat strip | Known cards (+30-day change), due today (incl. overdue), true retention 30d, days studied of the last 30, scheduled reviews/day, total reviews |
| Chart grid (`DEFAULT_GRID`) | Known Cards · Card distributions / Daily Reviews · Study patterns / Retention · FSRS Calibration / Upcoming Reviews (full width) / Load · Retention ⇄ Workload |
| Forecast Simulator | Controls + projected memorized / reviews per day |

Panel views (tabs): Card distributions = Retrievability / Stability / Difficulty histograms · Daily Reviews = Reviews / Speed (per study day) · Study patterns = success rate By hour / By position in session · Retention = Monthly (vs FSRS) / Daily · Load = scheduled reviews/day Over time / By intro month / By lapses.

**Session mode:** the X-axis toggle switches Daily Reviews (and the Speed, Daily retention, Load over time and By intro views) to sequential study-day indices, with year-boundary markers drawn as vertical lines.

## Conventions

- FSRS params live in `cards.data` as JSON: `{"s": stability, "d": difficulty, "lrt": last_review_timestamp_sec, ...}`
- Retrievability: Anki's own `extract_fsrs_retrievability` (card snapshot) / FSRS-6 curve with each deck's decay (replay)
- All SQL filters are built via `build_time_filter()` which returns a SQL fragment
- Date x-values reach the browser as epoch ms on `type='date'` axes (`_dates_as_ms` in callbacks.py, applied to every chart callback's figures), so Plotly skips parsing date strings
- Tooltips: plain `title=` attributes; the hint script in `INDEX_STRING` shows them (pywebview doesn't show native ones), as well as the chart/axis-title hints in its `HINTS`
- Charts use a shared `COLORS` dict and `DARK_CHART_LAYOUT` for consistent styling (defined in `constants.py`)
- All modules use relative imports (`from .constants import COLORS`); run via `uv run python -m src.app`

## Running

```bash
uv run python -m src.app      # dev server on http://127.0.0.1:8050 (debug + hot reload)
uv run python -m src.desktop  # native window, no debug; what the .app launcher runs
```

The `.app` launcher's `Contents/MacOS/launch` runs `uv sync` then `exec`s `.venv/bin/python -m src.desktop`
(exec, not `uv run`, so the Dock shows the bundle's name/icon). Output goes to
`~/Library/Logs/ankidash.log`. First launch triggers a macOS privacy prompt for the repo's folder
(e.g. ~/Documents); until accepted, the launcher hangs silently on `uv sync`.
