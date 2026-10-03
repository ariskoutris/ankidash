"""
Dash callbacks for AnkiDash.
All @callback decorators register against the global Dash app instance.
"""

import base64
import json
import time
from datetime import datetime
import pandas as pd
import plotly.graph_objects as go
from dash import Input, Output, State, callback, html, no_update
from dash.exceptions import PreventUpdate

from .config import DATA_DIR, LAST_VIEW_FILE
from .constants import COLORS, DARK_CHART_LAYOUT
from .upload_handler import process_apkg_upload
from anki.errors import SyncError

from .anki_sync import sync_from_ankiweb, login, is_logged_in, get_last_sync_time
from .layout import create_stat_item
from .charts_session import (
    create_daily_reviews_chart,
    create_future_load_chart,
    create_hourly_chart,
    create_success_rate_chart,
    create_efficiency_chart,
)
from .charts_card import (
    create_known_words_chart,
    create_retention_chart,
    create_calibration_chart,
    create_retention_workload_chart,
    create_sim_memorized_chart,
    create_sim_reviews_chart,
    create_retrievability_distribution_chart,
    create_stability_distribution_chart,
    create_difficulty_distribution_chart,
    create_load_timeseries_chart,
    create_load_by_introduction_chart,
    create_lapse_load_chart,
    create_fatigue_chart,
)
from .data_loader import (
    per_db,
    get_daily_reviews,
    get_card_data,
    get_future_load_forecast,
    get_overview_stats,
    get_study_stats,
    get_workload_summary,
    calculate_daily_load,
    get_load_timeseries,
    get_session_data,
    get_hourly_stats,
    get_load_by_introduction,
    get_lapse_load,
    get_session_dates,
    get_deck_list,
    data_version,
)
from .fsrs_engine import (
    get_known_words_timeseries,
    get_retention_timeseries,
    get_calibration_data,
    get_calibration_summary,
    get_retention_workload_curve,
    get_fatigue_curve,
    simulate_future,
    get_true_retention,
    get_deck_sim_defaults,
)


def parse_time_range(time_range):
    """Time-range dropdown value -> number of days (None = all time)."""
    return int(time_range) if time_range and time_range != 'all' else None


def range_cutoff(review_days):
    """First date shown for a Range of review_days (None = all time)."""
    return (None if review_days is None
            else pd.Timestamp(datetime.now().date()) - pd.Timedelta(days=review_days))


def since(df, cutoff):
    """Rows of a DataFrame[date, ...] from cutoff on."""
    return df if cutoff is None or df.empty else df[df['date'] >= cutoff]


def parse_deck(deck_value):
    """Deck dropdown value -> deck id (None = all decks)."""
    return None if deck_value == 'all' else int(deck_value)


# Toast colours; position and shape come from the .toast-msg CSS class
def _toast(color, bg):
    return {'display': 'block', 'color': color, 'backgroundColor': bg,
            'border': f'1px solid {color}'}


_TOAST_SUCCESS = _toast(COLORS['success'], '#162312')
_TOAST_ERROR = {**_toast(COLORS['danger'], '#2a1215'), 'cursor': 'pointer'}


def _ok(message):
    """Toast outputs (text, style, timer disabled, timer count); hides after 2s."""
    return message, _TOAST_SUCCESS, False, 0


def _error(message):
    """Like _ok, but stays until clicked, so there's time to read it."""
    return [message, html.Span('×', className='toast-msg__close')], _TOAST_ERROR, True, 0


def _empty_fig(title, message):
    return go.Figure(layout=dict(
        **DARK_CHART_LAYOUT, title=title,
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        annotations=[dict(text=message, xref='paper', yref='paper', x=0.5, y=0.5,
                          showarrow=False, font=dict(size=13, color=COLORS['text_muted']))],
    ))


def _no_reviews(review_days):
    """Empty-chart message for a chart that follows the Range filter."""
    if review_days is None:
        return 'No reviews in this deck yet'
    return f'No reviews in the last {review_days} days<br>Try a longer range'


def _or_empty(*charts):
    """(figure, title, message) -> figures, each with nothing to plot swapped for the message."""
    return tuple(fig if fig is not None and fig.data else _empty_fig(title, msg)
                 for fig, title, msg in charts)


def _dates_as_ms(*figs):
    """
    Send date x-values as epoch ms on a date axis: same chart, but the browser
    skips parsing thousands of date strings.
    """
    for fig in figs:
        for trace in fig.data:
            if getattr(trace.x, 'dtype', None) is not None and trace.x.dtype.kind == 'M':
                trace.x = trace.x.astype('datetime64[ms]').astype('float64')
                fig.layout[(trace.xaxis or 'x').replace('x', 'xaxis', 1)].type = 'date'
    return figs


# ---------------------------------------------------------------------------
# Callback: Overview stats (stat strip)
# ---------------------------------------------------------------------------

@callback(
    [
        Output('stat-known', 'children'),
        Output('stat-due', 'children'),
        Output('stat-true-retention', 'children'),
        Output('stat-days-studied', 'children'),
        Output('stat-daily-load', 'children'),
        Output('stat-totals', 'children'),
    ],
    [Input('backup-refresh-token', 'data'),
     Input('url', 'pathname'),
     Input('deck-filter', 'value')],
    prevent_initial_call=False
)
def update_overview_container(_refresh_token, _url, deck_value):
    """Populate the stat strip: each stat's value, label and a line of detail."""
    deck_id = parse_deck(deck_value)
    stats = get_overview_stats(deck_id=deck_id)
    study = get_study_stats(deck_id=deck_id)
    workload = get_workload_summary(deck_id=deck_id)
    ret = get_card_data(deck_id=deck_id)['retrievability']
    mean_ret = f"{ret.mean():.0f}%" if len(ret) else '—'

    known_series = get_known_words_timeseries(deck_id=deck_id)['expected_known']
    known_now = float(known_series.iloc[-1]) if len(known_series) else 0.0
    change = known_now - float(known_series.iloc[-31]) if len(known_series) > 30 else None
    known = create_stat_item(
        [f"{known_now:,.0f}"] + ([] if change is None else [html.Span(
            f"{change:+,.0f} in 30d", className='stat-item__delta',
            style={'color': COLORS['success'] if change >= 0 else COLORS['danger']})]),
        'Known Cards',
        f"of {stats['review_cards']:,} learned · avg retrievability {mean_ret}",
        COLORS['primary'],
        title="Cards you'd recall right now: the sum of every seen card's retrievability")

    overdue = workload['overdue_cards']
    due = create_stat_item(
        f"{overdue + workload['due_today']:,}", 'Due Today',
        f"{overdue:,} overdue · {workload['due_this_week']:,} in the next 7 days",
        COLORS['danger'] if overdue > 0 else COLORS['text_primary'])

    true_ret = get_true_retention(deck_id=deck_id)
    fmt = lambda v: '—' if v is None else f"{v:.0f}%"
    true_retention = create_stat_item(
        fmt(true_ret['month']), 'True Retention 30d',
        f"week {fmt(true_ret['week'])} · year {fmt(true_ret['year'])}",
        COLORS['text_muted'] if true_ret['month'] is None
        else COLORS['success'] if true_ret['month'] >= 85 else COLORS['warning'],
        title="Anki's true retention: share of review-card reviews passed (Hard, Good or Easy)")

    days = create_stat_item(
        f"{study['last_30']}/30", 'Days Studied',
        f"streak {study['streak']}d · {study['days_studied']:,} days in total",
        title="Days with reviews in the last 30 days")

    load = create_stat_item(
        f"{calculate_daily_load(deck_id=deck_id):.0f}", 'Scheduled/Day',
        "reviews/day at current intervals",
        title="Σ 1/interval over review cards: how many reviews per day keep every card on schedule")

    totals = create_stat_item(
        f"{stats['total_reviews']:,}", 'Reviews',
        f"{stats['total_hours']:.0f} hours in total")

    return known, due, true_retention, days, load, totals


# ---------------------------------------------------------------------------
# Callback: Handle backup file upload
# ---------------------------------------------------------------------------

@callback(
    [
        Output('upload-status-message', 'children'),
        Output('upload-status-message', 'style'),
        Output('upload-message-interval', 'disabled'),
        Output('upload-message-interval', 'n_intervals'),
        Output('backup-refresh-token', 'data', allow_duplicate=True),
    ],
    [Input('upload-backup-button', 'contents')],
    [State('upload-backup-button', 'filename')],
    prevent_initial_call=True
)
def handle_backup_upload(contents, filename):
    """Process uploaded .apkg file."""
    if not contents:
        return "", {'display': 'none'}, False, 0, no_update

    if not filename or not filename.lower().endswith('.apkg'):
        return _error("Invalid file format. Upload an .apkg file.") + (no_update,)

    try:
        content_type, content_string = contents.split(',')
        file_bytes = base64.b64decode(content_string)

        success, message = process_apkg_upload(file_bytes, DATA_DIR)

        if success:
            return _ok(message) + (time.time(),)
        return _error(message) + (no_update,)

    except Exception as e:
        return _error(f"Upload error: {str(e)}") + (no_update,)


# ---------------------------------------------------------------------------
# Callbacks: Sync from AnkiWeb + login
# ---------------------------------------------------------------------------

_LOGIN_SHOWN = {'display': 'flex'}
_LOGIN_HIDDEN = {'display': 'none'}


def _sync_outputs():
    """Run a sync; returns (toast text, toast style, interval disabled, n_intervals, refresh, login style)."""
    success, message = sync_from_ankiweb(DATA_DIR)
    login_style = _LOGIN_HIDDEN if is_logged_in(DATA_DIR) else _LOGIN_SHOWN
    if success:
        return _ok(message) + (time.time(), login_style)
    return _error(message) + (no_update, login_style)


_SYNC_OUTPUTS = [
    Output('upload-status-message', 'children', allow_duplicate=True),
    Output('upload-status-message', 'style', allow_duplicate=True),
    Output('upload-message-interval', 'disabled', allow_duplicate=True),
    Output('upload-message-interval', 'n_intervals', allow_duplicate=True),
    Output('backup-refresh-token', 'data', allow_duplicate=True),
    Output('ankiweb-login', 'style', allow_duplicate=True),
]


@callback(
    _SYNC_OUTPUTS,
    [Input('sync-from-anki-button', 'n_clicks')],
    [State('ankiweb-login', 'style')],
    # Same label while busy (a longer one would shift the top bar); CSS pulses it
    running=[(Output('sync-from-anki-button', 'disabled'), True, False),
             (Output('sync-from-anki-button', 'title'), 'Syncing…', 'Sync from AnkiWeb')],
    prevent_initial_call=True
)
def handle_anki_sync(n_clicks, login_style):
    """Sync from AnkiWeb, or toggle the login panel when no sync key is stored."""
    if not n_clicks:
        return (no_update,) * 6
    if not is_logged_in(DATA_DIR):
        shown = (login_style or {}).get('display') != 'none'
        return (no_update,) * 5 + (_LOGIN_HIDDEN if shown else _LOGIN_SHOWN,)
    return _sync_outputs()


@callback(
    _SYNC_OUTPUTS + [Output('ankiweb-password', 'value')],
    [Input('ankiweb-login-button', 'n_clicks'),
     Input('ankiweb-password', 'n_submit')],
    [State('ankiweb-email', 'value'),
     State('ankiweb-password', 'value')],
    running=[(Output('ankiweb-login-button', 'disabled'), True, False),
             (Output('ankiweb-login-button', 'children'), 'Logging in…', 'Log in and sync')],
    prevent_initial_call=True
)
def handle_ankiweb_login(_clicks, _submits, email, password):
    """Log in to AnkiWeb (stores only the sync key), then sync."""
    if not email or not password:
        return _error("Enter your AnkiWeb email and password.") + (no_update,) * 3
    try:
        login(DATA_DIR, email.strip(), password)
    except SyncError as e:
        return _error(f"AnkiWeb login failed: {e}") + (no_update, no_update, '')
    return _sync_outputs() + ('',)


# ---------------------------------------------------------------------------
# Callback: Last sync indicator
# ---------------------------------------------------------------------------

@callback(
    [Output('last-sync-indicator', 'children'),
     Output('last-sync-indicator', 'title')],
    [Input('backup-refresh-token', 'data'),
     Input('url', 'pathname'),
     Input('data-poll', 'n_intervals')],
)
def update_last_sync_indicator(_refresh_token, _url, _poll):
    """Show when the last successful AnkiWeb sync happened (uploads don't count)."""
    ts = get_last_sync_time(DATA_DIR)
    if ts is None:
        return 'Never synced', 'No successful sync from AnkiWeb recorded'

    synced = datetime.fromtimestamp(ts)
    days_ago = (datetime.now().date() - synced.date()).days
    if days_ago == 0:
        when = f"today {synced:%H:%M}"
    elif days_ago == 1:
        when = f"yesterday {synced:%H:%M}"
    else:
        when = f"{synced:%b} {synced.day}"
    return f"Synced {when}", f"Last successful sync from AnkiWeb: {synced:%Y-%m-%d %H:%M}"


# ---------------------------------------------------------------------------
# Callback: Auto-dismiss upload message
# ---------------------------------------------------------------------------

@callback(
    [
        Output('upload-status-message', 'style', allow_duplicate=True),
        Output('upload-message-interval', 'disabled', allow_duplicate=True),
    ],
    [Input('upload-message-interval', 'n_intervals')],
    prevent_initial_call=True
)
def auto_dismiss_upload_message(n):
    """Hide a success message after 2 seconds."""
    if not n:
        return no_update, no_update
    return {'display': 'none'}, True


@callback(
    Output('upload-status-message', 'style', allow_duplicate=True),
    Input('upload-status-message', 'n_clicks'),
    prevent_initial_call=True
)
def dismiss_message_on_click(_n):
    return {'display': 'none'}


# ---------------------------------------------------------------------------
# Callbacks: Pick up new data (background sync, day rollover)
# ---------------------------------------------------------------------------

@callback(
    Output('data-version', 'data'),
    Input('backup-refresh-token', 'data'),
)
def record_data_version(_refresh_token):
    """The data version the page is showing (set on load and every refresh)."""
    return data_version()


@callback(
    Output('backup-refresh-token', 'data', allow_duplicate=True),
    Input('data-poll', 'n_intervals'),
    State('data-version', 'data'),
    prevent_initial_call=True
)
def refresh_on_new_data(_n, shown):
    """Refresh the page's data when a background sync or Anki's new day changed it."""
    return time.time() if data_version() != shown else no_update


@callback(
    Output('deck-filter', 'options'),
    Input('backup-refresh-token', 'data'),
    prevent_initial_call=True
)
def update_deck_options(_refresh_token):
    """Re-read the deck list after a sync or upload (decks may be added or renamed)."""
    return [{'label': 'All Decks', 'value': 'all'}] + [
        {'label': d['name'], 'value': str(d['id'])} for d in get_deck_list()]


# ---------------------------------------------------------------------------
# Callback: Forecast simulator
# ---------------------------------------------------------------------------

@callback(
    [Output('sim-retention', 'value'),
     Output('sim-new', 'value'),
     Output('sim-maxrev', 'value')],
    [Input('deck-filter', 'value'),
     Input('url', 'pathname')],
    prevent_initial_call=False,
)
def sync_sim_defaults_from_preset(deck_value, _url):
    """Auto-fill the simulator inputs from the selected deck's Anki preset."""
    deck_id = parse_deck(deck_value)
    d = get_deck_sim_defaults(deck_id)
    return d['retention'], d['new_per_day'], d['rev_per_day']


@callback(
    [Output('chart-sim-memorized', 'figure'),
     Output('chart-sim-reviews', 'figure')],
    [Input('sim-run', 'n_clicks')],
    [State('sim-days', 'value'),
     State('sim-retention', 'value'),
     State('sim-new', 'value'),
     State('sim-maxrev', 'value'),
     State('deck-filter', 'value')],
    prevent_initial_call=True,
)
def run_forecast_simulation(_n, days, retention, new_per_day, max_reviews, deck_value):
    """Run the FSRS forward simulation and render the projection charts."""
    deck_id = parse_deck(deck_value)
    days = int(days or 365)
    retention = min(max(float(retention or 90) / 100.0, 0.70), 0.97)
    new_per_day = max(int(new_per_day or 0), 0)
    max_reviews = max(int(max_reviews or 200), 1)

    sim = simulate_future(
        deck_id=deck_id, days=days, desired_retention=retention,
        new_per_day=new_per_day, max_reviews=max_reviews,
    )
    return create_sim_memorized_chart(sim), create_sim_reviews_chart(sim)


# ---------------------------------------------------------------------------
# Callback: Update session charts (2 figures)
# ---------------------------------------------------------------------------

@callback(
    [
        Output('chart-daily-reviews', 'figure'),
        Output('chart-future-load', 'figure'),
    ],
    [Input('session-time-range', 'value'),
     Input('xaxis-mode', 'value'),
     Input('backup-refresh-token', 'data'),
     Input('deck-filter', 'value')],
    prevent_initial_call=False
)
@per_db
def update_session_charts(time_range, xaxis_mode, _refresh_token, deck_value):
    """Update session charts based on time range and x-axis mode."""
    review_days = parse_time_range(time_range)
    deck_id = parse_deck(deck_value)
    forecast_days = 365

    fig_daily = create_daily_reviews_chart(
        get_daily_reviews(review_days, deck_id=deck_id),
        load_df=since(get_load_timeseries(deck_id=deck_id), range_cutoff(review_days)),
        use_sessions=(xaxis_mode == 'sessions'))
    fig_forecast = create_future_load_chart(
        get_future_load_forecast(forecast_days, deck_id=deck_id), days_ahead=forecast_days)

    return _dates_as_ms(*_or_empty(
        (fig_daily, 'Daily Reviews', _no_reviews(review_days)),
        (fig_forecast, 'Upcoming Reviews', 'Nothing due in the next year'),
    ))


# ---------------------------------------------------------------------------
# Callback: Update card charts (6 figures)
# ---------------------------------------------------------------------------

@callback(
    [
        Output('chart-known-words', 'figure'),
        Output('chart-retention', 'figure'),
        Output('chart-calibration', 'figure'),
        Output('chart-retrievability-dist', 'figure'),
        Output('chart-stability-dist', 'figure'),
        Output('chart-retention-workload', 'figure'),
    ],
    [Input('backup-refresh-token', 'data'),
     Input('deck-filter', 'value'),
     Input('session-time-range', 'value'),
     Input('xaxis-mode', 'value')],
    prevent_initial_call=False
)
def update_card_charts(_refresh_token, deck_value, time_range, xaxis_mode):
    """Update card charts based on filters and date range."""
    # Remember the view, so the next startup warms the cache for it (app.py)
    with open(LAST_VIEW_FILE, 'w') as f:
        json.dump([deck_value, time_range, xaxis_mode], f)
    return _card_charts(deck_value, time_range)


# The card callback's charts in output order: (title, follows the Range filter)
_CARD_CHARTS = [
    ('Known Cards', True), ('Retention', True), ('FSRS Calibration', False),
    ('Retrievability Distribution', False), ('Stability Distribution', False),
    ('Retention ⇄ Workload Tradeoff', False),
]


@per_db
def _card_charts(deck_value, time_range):
    """The card chart figures (cached; kept apart from the last-view write)."""
    deck_id = parse_deck(deck_value)
    review_days = parse_time_range(time_range)
    cutoff = range_cutoff(review_days)
    cards_df = get_card_data(deck_id=deck_id)

    if cards_df.empty:
        return _or_empty(*((None, title, 'No review cards in this deck yet')
                           for title, _ in _CARD_CHARTS))

    figs = (
        create_known_words_chart(since(get_known_words_timeseries(deck_id=deck_id), cutoff)),
        create_retention_chart(since(get_retention_timeseries(deck_id=deck_id), cutoff)),
        create_calibration_chart(
            get_calibration_data(deck_id=deck_id),
            summary=get_calibration_summary(deck_id=deck_id),
        ),
        create_retrievability_distribution_chart(cards_df),
        create_stability_distribution_chart(cards_df),
        create_retention_workload_chart(get_retention_workload_curve(deck_id=deck_id)),
    )
    no_reviews = _no_reviews(review_days)
    return _dates_as_ms(*_or_empty(*(
        (fig, title, no_reviews if ranged else 'Not enough reviews yet')
        for fig, (title, ranged) in zip(figs, _CARD_CHARTS))))


# ---------------------------------------------------------------------------
# Callbacks: More charts (computed only while open)
# ---------------------------------------------------------------------------

@callback(
    [Output('extra-charts', 'style'),
     Output('extras-toggle', 'children')],
    Input('extras-toggle', 'n_clicks'),
    prevent_initial_call=True,
)
def toggle_extra_charts(n_clicks):
    """Show or hide the More charts grid."""
    if n_clicks % 2:
        return {}, 'Fewer charts ▾'
    return {'display': 'none'}, 'More charts ▸'


@callback(
    [
        Output('chart-recall-rate', 'figure'),
        Output('chart-hourly', 'figure'),
        Output('chart-review-speed', 'figure'),
        Output('chart-fatigue', 'figure'),
        Output('chart-load-trend', 'figure'),
        Output('chart-lapse-load', 'figure'),
        Output('chart-load-intro', 'figure'),
        Output('chart-difficulty-dist', 'figure'),
    ],
    [Input('extras-toggle', 'n_clicks'),
     Input('session-time-range', 'value'),
     Input('xaxis-mode', 'value'),
     Input('backup-refresh-token', 'data'),
     Input('deck-filter', 'value')],
    prevent_initial_call=True,
)
def update_extra_charts(n_clicks, time_range, xaxis_mode, _refresh_token, deck_value):
    """The More charts figures; nothing is computed while the section is closed."""
    if not n_clicks or not n_clicks % 2:
        raise PreventUpdate
    return _extra_charts(deck_value, time_range, xaxis_mode)


@per_db
def _extra_charts(deck_value, time_range, xaxis_mode):
    deck_id = parse_deck(deck_value)
    use_sessions = (xaxis_mode == 'sessions')
    review_days = parse_time_range(time_range)
    cutoff = range_cutoff(review_days)
    session_df = get_session_data(review_days, deck_id=deck_id)
    cards_df = get_card_data(deck_id=deck_id)
    session_dates = get_session_dates(deck_id=deck_id)

    intro_df = get_load_by_introduction(deck_id=deck_id)
    if cutoff is not None and not intro_df.empty:
        intro_df = intro_df[intro_df['intro_date'] >= cutoff]

    no_reviews = _no_reviews(review_days)
    no_cards = 'No review cards in this deck yet'
    return _dates_as_ms(*_or_empty(
        (create_success_rate_chart(session_df, use_sessions=use_sessions),
         'Recall Rate', no_reviews),
        (create_hourly_chart(get_hourly_stats(review_days, deck_id=deck_id)),
         'Hourly Performance', no_reviews),
        (create_efficiency_chart(session_df, use_sessions=use_sessions),
         'Review Speed', no_reviews),
        (create_fatigue_chart(get_fatigue_curve(deck_id=deck_id)),
         'Session Fatigue', 'Not enough reviews yet'),
        (create_load_timeseries_chart(since(get_load_timeseries(deck_id=deck_id), cutoff),
                                      use_sessions=use_sessions, session_dates=session_dates),
         'Load Trend', no_reviews),
        (create_lapse_load_chart(get_lapse_load(deck_id=deck_id)), 'Lapse Load', no_cards),
        (create_load_by_introduction_chart(intro_df, use_sessions=use_sessions,
                                           session_dates=session_dates),
         'Load by Introduction', no_reviews),
        (create_difficulty_distribution_chart(cards_df) if not cards_df.empty else None,
         'Difficulty Distribution', no_cards),
    ))
