"""
Session chart builders for AnkiDash.
"""

import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .constants import COLORS, DARK_CHART_LAYOUT, DARK_CHART_AXIS
from .fsrs_engine import _wilson_interval


def get_time_period_markers(df, date_col='date'):
    """Row positions (after sorting by date) where the year changes, labelled with the new year."""
    years = pd.to_datetime(df.sort_values(date_col)[date_col]).dt.year.reset_index(drop=True)
    return [{'index': i, 'label': str(years[i])} for i in years.index[years.diff().fillna(0) != 0]]


def add_session_time_markers(fig, markers):
    """Add year-change divider lines with an offset label (matching the
    median reference lines on the distribution charts)."""
    for marker in markers:
        fig.add_vline(
            x=marker['index'],
            line=dict(color='#e0e0e0', width=1, dash='dash'),
            annotation_text=marker['label'],
            annotation_position='top right',
            annotation_font=dict(color='#8b8fa3', size=10),
        )


def _add_trend_with_ci(fig, x_values, y_vals, color, custom_data, hover_label,
                       y_min=None, y_max=None, window=15):
    """
    Add a centered rolling-mean trend with a 95% CI band (rolling SEM).
    Local estimate — unlike a global polynomial fit, it cannot invent
    structure across long gaps in the data.
    """
    n = len(y_vals)
    if n < 5:
        return None  # too few points for a meaningful trend; autorange y

    y = pd.Series(np.asarray(y_vals, dtype=float))

    w = min(window, max(3, n))
    roll = y.rolling(w, center=True, min_periods=max(2, w // 3))
    y_fit = roll.mean().to_numpy()
    sem = (roll.std() / np.sqrt(roll.count())).fillna(0).to_numpy()

    y_upper = y_fit + 1.96 * sem
    y_lower = y_fit - 1.96 * sem

    if y_max is not None:
        y_upper = np.minimum(y_upper, y_max)
    if y_min is not None:
        y_lower = np.maximum(y_lower, y_min)

    # Extract rgba fill color from hex
    r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
    fill_color = f'rgba({r},{g},{b},0.15)'

    if custom_data is not None:
        hover_fit = 'Session %{x}<br>%{customdata|%b %d, %Y}<br>' + hover_label + ': %{y:.1f}<extra></extra>'
    else:
        hover_fit = '%{x|%b %d, %Y}<br>' + hover_label + ': %{y:.1f}<extra></extra>'

    fig.add_trace(go.Scatter(
        x=x_values, y=y_upper, mode='lines', line=dict(width=0),
        showlegend=False, hoverinfo='skip'
    ))
    fig.add_trace(go.Scatter(
        x=x_values, y=y_lower, mode='lines', line=dict(width=0),
        fill='tonexty', fillcolor=fill_color, name='95% CI', hoverinfo='skip'
    ))
    fig.add_trace(go.Scatter(
        x=x_values, y=y_fit, mode='lines', name='Trend',
        line=dict(color=color, width=2),
        customdata=custom_data, hovertemplate=hover_fit
    ))

    y_range = [np.nanmin([np.nanmin(y_lower), np.nanmin(y_fit)]) / 1.03,
               np.nanmax([np.nanmax(y_upper), np.nanmax(y_fit)]) * 1.03]
    if not all(np.isfinite(y_range)):
        return None
    if y_max is not None:
        y_range[1] = min(y_range[1], y_max)
    return y_range


def _session_scatter_chart(df, y_col, color, title, y_title, hover_value,
                           use_sessions=False, y_max=None):
    """
    One dot per study day plus a rolling trend with 95% CI. The x-axis is
    the date, or a sequential session number with year dividers.
    """
    if df.empty:
        return go.Figure()

    d = df.sort_values('date').reset_index(drop=True)
    if use_sessions:
        x_values, x_range = d.index, [-0.5, len(d) - 0.5]
        custom_data, x_title = d['date'], 'Session Number'
        hover = 'Session %{x}<br>%{customdata|%b %d, %Y}<br>' + hover_value + '<extra></extra>'
    else:
        x_values, x_range = d['date'], [d['date'].min(), d['date'].max()]
        custom_data, x_title = None, 'Date'
        hover = '%{x|%b %d, %Y}<br>' + hover_value + '<extra></extra>'

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x_values,
        y=d[y_col],
        mode='markers',
        name='Session',
        marker=dict(size=6, color=color, opacity=0.5, line=dict(width=1, color='#111217')),
        customdata=custom_data,
        hovertemplate=hover
    ))

    y_range = _add_trend_with_ci(
        fig, x_values, d[y_col].values, color, custom_data, 'Trend', y_min=0, y_max=y_max
    )

    fig.update_layout(title=title, xaxis_title=x_title, yaxis_title=y_title, **DARK_CHART_LAYOUT)
    fig.update_xaxes(range=x_range, **DARK_CHART_AXIS)
    fig.update_yaxes(range=y_range, **DARK_CHART_AXIS)

    if use_sessions:
        add_session_time_markers(fig, get_time_period_markers(d))
    return fig


def create_hourly_chart(df):
    """
    Success rate by hour of day with a Wilson 95% CI band, and review counts
    as bars on a secondary axis; styled like the session fatigue chart.
    """
    if df.empty:
        return go.Figure()

    df = df.sort_values('hour')
    n = df['review_count'].to_numpy(dtype=float)
    ci_low, ci_high = _wilson_interval(df['success_rate'].to_numpy() / 100 * n, n)

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df['hour'], y=df['review_count'], name='Reviews', yaxis='y2',
        marker=dict(color='rgba(139, 143, 163, 0.18)', cornerradius=2),
        hovertemplate='Reviews: %{y:,}<extra></extra>',
    ))
    fig.add_trace(go.Scatter(
        x=pd.concat([df['hour'], df['hour'][::-1]]),
        y=np.concatenate([ci_high, ci_low[::-1]]) * 100,
        fill='toself', fillcolor='rgba(41, 182, 246, 0.12)',
        line=dict(width=0), hoverinfo='skip', showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=df['hour'], y=df['success_rate'], mode='lines+markers', name='Success rate',
        line=dict(color=COLORS['info'], width=2), marker=dict(size=6),
        hovertemplate='%{x}:00<br>Success rate: %{y:.1f}%<extra></extra>',
    ))

    fig.update_layout(
        title='Hourly Performance',
        xaxis_title='Hour of day',
        yaxis_title='Success Rate (%)',
        yaxis2=dict(
            title=dict(text='Reviews', font=dict(color='#8b8fa3', size=11)),
            overlaying='y', side='right',
            showgrid=False, zeroline=False, rangemode='tozero',
            tickfont=dict(color='#5a5e72', size=10),
        ),
        hovermode='x unified',
        **DARK_CHART_LAYOUT,
    )
    fig.update_xaxes(range=[-0.5, 23.5], tickvals=list(range(0, 24, 3)),
                     ticksuffix=':00', **DARK_CHART_AXIS)
    fig.update_yaxes(**DARK_CHART_AXIS)
    return fig


def create_success_rate_chart(df, use_sessions=False):
    """Recall rate per study day."""
    return _session_scatter_chart(df, 'success_rate', COLORS['success'], 'Recall Rate',
                                  'Success Rate (%)', 'Success Rate: %{y:.1f}%',
                                  use_sessions, y_max=100)


def create_efficiency_chart(df, use_sessions=False):
    """Review speed (seconds per card, the inverse of cards/min) per study day."""
    if not df.empty:
        df = df.assign(sec_per_card=60.0 / df['cards_per_minute'].where(df['cards_per_minute'] > 0))
    return _session_scatter_chart(df, 'sec_per_card', COLORS['secondary'], 'Review Speed',
                                  'Sec/card', 'Speed: %{y:.1f} sec/card', use_sessions)


def create_daily_reviews_chart(df, today, due_df=None, use_sessions=False, display_start=None,
                               include_backlog=False):
    """
    Review-answer bars, a trailing seven-day average and estimated due cards
    per Anki day. Dates include zero-review days through today (Anki's current
    day); sessions count study days. Input before display_start supplies the
    calendar average's lookback.
    """
    has_due = due_df is not None and not due_df.empty
    if df.empty and not has_due:
        return go.Figure()

    today = pd.Timestamp(today).normalize()
    d = (df.sort_values('date').copy() if not df.empty
         else pd.DataFrame(columns=['date', 'daily_reviews', 'minutes']))
    first = d['date'].min() if not d.empty else due_df['date'].min()
    start = pd.Timestamp(display_start).normalize() if display_start is not None else first
    visible = d[d['date'].between(start, today)]
    due = (due_df.set_index('date')['due_count'].copy() if has_due
           else pd.Series(dtype=float, index=pd.DatetimeIndex([])))
    if has_due and include_backlog:
        due = due + due_df.set_index('date')['backlog_count']
    due_in_range = due[(due.index >= start) & (due.index <= today)]
    if visible.empty and (use_sessions or not (due_in_range > 0).any()):
        return go.Figure()

    if use_sessions:
        d = visible.reset_index(drop=True)
        d['average'] = d['daily_reviews'].rolling(7, min_periods=1).mean()
        x_values, x_range = d.index, [-0.5, len(d) - 0.5]
        x_title, average_name = 'Session Number', '7-study-day average'
        bar_width = 0.8
        due_x, due_y = d.index, due.reindex(d['date']).to_numpy()
        when = 'Session %{x}<br>%{customdata[1]}<br>'
    else:
        history_start = pd.Timestamp(df.attrs.get('first_review_date', first))
        calendar = pd.date_range(max(history_start, start - pd.Timedelta(days=6)), today)
        d = d.set_index('date')[['daily_reviews', 'minutes']].reindex(calendar, fill_value=0)
        d['average'] = d['daily_reviews'].rolling(7, min_periods=1).mean()
        d = d.reindex(pd.date_range(start, today), fill_value=0).rename_axis('date').reset_index()
        x_values = d['date']
        x_range = [start - pd.Timedelta(hours=12), today + pd.Timedelta(hours=12)]
        x_title, average_name = None, '7-day average'
        bar_width = 0.8 * 86400000
        due_x, due_y = due_in_range.index, due_in_range.to_numpy()
        when = '%{customdata[1]}<br>'

    color = COLORS['primary']
    custom_data = pd.DataFrame({
        'minutes': d['minutes'], 'date': d['date'].dt.strftime('%b %d, %Y'),
    }).to_numpy()
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=x_values, y=d['daily_reviews'], name='Reviews', width=bar_width,
        marker=dict(color=color, opacity=0.5), customdata=custom_data,
        hovertemplate=when + 'Reviews: %{y:.0f} (%{customdata[0]:.0f} min)<extra></extra>',
    ))
    fig.add_trace(go.Scatter(
        x=x_values, y=d['average'], mode='lines', name=average_name,
        line=dict(color=color, width=2), customdata=custom_data,
        hovertemplate=when + average_name + ': %{y:.1f}<extra></extra>',
    ))
    finite_due = due_y[np.isfinite(due_y)]
    if len(finite_due):
        due_name = 'Estimated due + backlog' if include_backlog else 'Estimated due'
        fig.add_trace(go.Scatter(
            x=due_x, y=due_y, mode='lines', name=due_name,
            line=dict(color=COLORS['warning'], width=1.5),
            hovertemplate=due_name + ': %{y:.0f} cards<extra></extra>',
        ))

    peak = max(d['daily_reviews'].max(), d['average'].max(), finite_due.max(initial=0))
    y_range = [0, max(1, peak * 1.05)]

    fig.update_layout(title='Daily Reviews', xaxis_title=x_title, yaxis_title='Count',
                      hovermode='x unified', **DARK_CHART_LAYOUT)
    fig.update_xaxes(range=x_range, **DARK_CHART_AXIS)
    fig.update_yaxes(range=y_range, **DARK_CHART_AXIS)

    if use_sessions:
        add_session_time_markers(fig, get_time_period_markers(d))
    return fig


def create_future_load_chart(df, days_ahead=60):
    """
    Upcoming review load as a GitHub-style calendar heatmap (weekday rows ×
    week columns) with a 7-day-average trend line above, sharing the same
    week-based x-axis so peaks line up with their columns.
    """
    if df.empty:
        return go.Figure()

    d = df.copy()
    d['date'] = pd.to_datetime(d['date'])
    first = d['date'].min()
    week_start = first - pd.Timedelta(days=int(first.weekday()))  # Monday
    offset = (d['date'] - week_start).dt.days
    d['week'] = (offset // 7).astype(int)
    d['wd'] = (offset % 7).astype(int)
    n_weeks = int(d['week'].max()) + 1

    # Calendar matrix (weekday × week); NaN = day outside the forecast window
    z = np.full((7, n_weeks), np.nan)
    date_txt = np.empty((7, n_weeks), dtype=object)
    for _, r in d.iterrows():
        z[r['wd'], r['week']] = r['due_count']
        date_txt[r['wd'], r['week']] = r['date'].strftime('%a %b %d')

    week_centers = [w + 0.5 for w in range(n_weeks)]
    blue_scale = [
        [0.0, '#1a2030'], [0.12, '#20365f'], [0.35, '#2f5db0'],
        [0.65, '#4f86e8'], [1.0, '#9cc0ff'],
    ]

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.5, 0.5], vertical_spacing=0.05,
    )

    # Trend line (7-day average), positioned on the shared week axis
    fig.add_trace(go.Scatter(
        x=(offset + 0.5) / 7.0,
        y=d['ma7'],
        mode='lines',
        name='7-day avg',
        line=dict(color=COLORS['warning'], width=2, shape='spline'),
        fill='tozeroy', fillcolor='rgba(240, 180, 41, 0.10)',
        customdata=d['due_count'],
        hovertemplate='7-day avg: %{y:.0f} · that day: %{customdata}<extra></extra>',
    ), row=1, col=1)

    # Calendar heatmap
    fig.add_trace(go.Heatmap(
        x=week_centers, y=list(range(7)), z=z,
        customdata=date_txt,
        colorscale=blue_scale, zmin=0,
        xgap=3, ygap=3, showscale=False, hoverongaps=False,
        hovertemplate='%{customdata}: %{z:.0f} due<extra></extra>',
    ), row=2, col=1)

    # Month labels along the bottom axis
    tickvals, ticktext, last_month = [], [], None
    for w in range(n_weeks):
        wk_date = week_start + pd.Timedelta(weeks=w)
        if wk_date.month != last_month:
            tickvals.append(w + 0.5)
            ticktext.append(wk_date.strftime('%b'))
            last_month = wk_date.month

    layout = dict(DARK_CHART_LAYOUT)
    layout['margin'] = dict(l=44, r=16, t=36, b=22)
    layout['showlegend'] = False
    fig.update_layout(title='Upcoming Reviews', hovermode='closest', **layout)

    # Trend row
    fig.update_yaxes(title_text='Due/day', rangemode='tozero',
                     row=1, col=1, **DARK_CHART_AXIS)
    fig.update_xaxes(range=[0, n_weeks], showticklabels=False,
                     showgrid=False, zeroline=False, row=1, col=1)

    # Calendar row (Mon at top, month ticks below)
    fig.update_yaxes(
        row=2, col=1, autorange='reversed',
        tickvals=[0, 2, 4, 6], ticktext=['Mon', 'Wed', 'Fri', 'Sun'],
        showgrid=False, zeroline=False,
        tickfont=dict(color='#5a5e72', size=10),
    )
    fig.update_xaxes(
        row=2, col=1, range=[0, n_weeks],
        tickvals=tickvals, ticktext=ticktext,
        showgrid=False, zeroline=False,
        tickfont=dict(color='#5a5e72', size=10),
    )

    return fig
