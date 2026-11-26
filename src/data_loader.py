#!/usr/bin/env python3
"""
Data Layer for AnkiDash
Consolidates all database access, FSRS calculations, and data transformations
"""

import os
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from functools import lru_cache, wraps
from datetime import datetime, time as dtime, timedelta

import numpy as np
import pandas as pd
from anki.collection import Collection

from src.config import get_db_path


def connect_db():
    """Connect to the Anki database"""
    return sqlite3.connect(get_db_path())


def per_db(f):
    """
    Cache f's result per database file and hour. Sync and upload swap in a
    new file (new inode); mtime won't do, since Anki itself writes to the file
    on first use after a download.
    """
    inner = lru_cache(maxsize=16)(lambda _token, *a, **k: f(*a, **k))

    @wraps(f)
    def cached(*a, **k):
        try:
            inode = os.stat(get_db_path()).st_ino
        except OSError:
            inode = None
        return inner((inode, int(time.time() // 3600)), *a, **k)
    return cached


# Anki's backend fails with DBError when two threads open the collection at
# once, and Dash runs callbacks concurrently
_collection_lock = threading.Lock()


@contextmanager
def open_collection():
    """Open data/anki.db with Anki's backend (never creates an empty one)."""
    path = get_db_path()
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    with _collection_lock:
        col = Collection(path)
        try:
            yield col
        finally:
            col.close()


def deck_search(deck_id: int | None) -> str:
    """Anki search matching build_deck_filter (the deck itself, no subdecks)."""
    return f'did:{int(deck_id)}' if deck_id is not None else ''


def get_deck_list() -> list[dict]:
    """All decks (full '::' names), sorted by name; [] before the first sync."""
    try:
        with open_collection() as col:
            decks = [{'id': d.id, 'name': d.name} for d in col.decks.all_names_and_ids()]
    except FileNotFoundError:
        return []
    return sorted(decks, key=lambda d: d['name'].lower())


def build_deck_filter(deck_id: int | None = None) -> str:
    """
    Build SQL filter fragment for deck filtering.

    Parameters:
        deck_id: Deck ID to filter by, or None for all decks

    Returns:
        SQL WHERE clause fragment like "AND c.did = 123" or ""
    """
    if deck_id is not None:
        return f"AND c.did = {int(deck_id)}"
    return ""


# =============================================================================
# SESSION DATA
# =============================================================================

def anki_date_sql(ms: str = 'r.id') -> str:
    """SQL for the Anki day (date before the rollover hour) of a millisecond timestamp."""
    return f"date({ms}/1000, 'unixepoch', 'localtime', '-{get_rollover_hour()} hours')"


def build_time_filter(review_days: int | None = None, *, whole_days=False) -> str:
    """SQL fragment for the last N days, optionally starting where that Anki day starts."""
    if not review_days:
        return ""
    if whole_days:
        cutoff = datetime.combine(anki_today() - timedelta(days=review_days),
                                  dtime(get_rollover_hour()))
    else:
        cutoff = datetime.now() - timedelta(days=review_days)
    return f"AND r.id/1000 >= {cutoff.timestamp()}"


@per_db
def get_session_data(review_days: int | None = None, deck_id: int | None = None) -> pd.DataFrame:
    """
    Extract comprehensive session-based statistics.

    Parameters:
        review_days: Only include reviews from the last N days (None = all)
        deck_id: Only include reviews for cards in this deck (None = all decks)

    Returns:
        DataFrame with session-level statistics
    """
    conn = connect_db()

    # Build review time filter
    review_filter = build_time_filter(review_days)
    deck_filter = build_deck_filter(deck_id)

    query = f"""
        SELECT
            date(r.id/1000, 'unixepoch', 'localtime') as session_date,
            COUNT(*) as total_cards,
            SUM(CASE WHEN r.ease >= 2 THEN 1 ELSE 0 END) as successful_cards,
            SUM(r.time)/1000.0/60.0 as total_session_minutes
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.id > 0
          AND r.type != 4
          AND c.queue != -1
          {review_filter}
          {deck_filter}
        GROUP BY session_date
        HAVING total_cards >= 5
        ORDER BY session_date
    """

    df = pd.read_sql_query(query, conn)
    conn.close()

    if df.empty:
        return df

    df['date'] = pd.to_datetime(df['session_date'])
    df['success_rate'] = (df['successful_cards'] / df['total_cards'] * 100).round(1)
    df['cards_per_minute'] = (df['total_cards'] / df['total_session_minutes']).replace([np.inf, -np.inf], 0)
    return df


@per_db
def get_hourly_stats(review_days: int | None = None, deck_id: int | None = None) -> pd.DataFrame:
    """Get aggregated statistics by hour of day"""
    conn = connect_db()

    review_filter = build_time_filter(review_days)
    deck_filter = build_deck_filter(deck_id)

    query = f"""
        SELECT
            CAST(strftime('%H', datetime(r.id/1000, 'unixepoch', 'localtime')) AS INTEGER) as hour,
            AVG(CASE WHEN r.ease >= 2 THEN 1.0 ELSE 0.0 END) * 100 as success_rate,
            COUNT(*) as review_count
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.id > 0
          AND r.type != 4
          AND c.queue != -1
          {review_filter}
          {deck_filter}
        GROUP BY hour
        HAVING review_count >= 10
        ORDER BY hour
    """

    df = pd.read_sql_query(query, conn)
    conn.close()

    return df


@per_db
def get_daily_reviews(review_days: int | None = None, deck_id: int | None = None) -> pd.DataFrame:
    """Counts/minutes per Anki day, with the history's first_review_date in attrs."""
    conn = connect_db()

    review_filter = build_time_filter(review_days, whole_days=True)
    deck_filter = build_deck_filter(deck_id)

    query = f"""
        SELECT
            {anki_date_sql()} as review_date,
            COUNT(*) as daily_reviews,
            SUM(CASE WHEN r.ease >= 2 THEN 1 ELSE 0 END) as daily_success,
            SUM(r.time) / 60000.0 as minutes
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.id > 0
          AND r.type != 4
          AND c.queue != -1
          {review_filter}
          {deck_filter}
        GROUP BY review_date
        ORDER BY review_date
    """

    df = pd.read_sql_query(query, conn)
    if not df.empty:
        df['date'] = pd.to_datetime(df['review_date'])
        df['success_rate'] = (df['daily_success'] / df['daily_reviews'] * 100).fillna(0)
        first_date = conn.execute(f"""
            SELECT {anki_date_sql('MIN(r.id)')}
            FROM revlog r JOIN cards c ON r.cid = c.id
            WHERE r.id > 0 AND r.type != 4 AND c.queue != -1 {deck_filter}
        """).fetchone()[0]
        df.attrs['first_review_date'] = pd.Timestamp(first_date)
    conn.close()

    return df


# =============================================================================
# CARD DATA
# =============================================================================

@per_db
def get_card_data(deck_id: int | None = None) -> pd.DataFrame:
    """
    Learning/review cards (suspended included, matching Anki) with FSRS
    memory state, read with Anki's own SQL functions so retrievability uses
    each preset's forgetting curve and Anki's day boundaries.
    Returns DataFrame[stability, difficulty, retrievability (%)].
    """
    with open_collection() as col:
        rows = col.db.all(f"""
            SELECT round(extract_fsrs_variable(c.data, 's'), 4),  -- undo float32 widening
                   round(extract_fsrs_variable(c.data, 'd'), 3),
                   100 * extract_fsrs_retrievability(
                       c.data, CASE WHEN c.odue != 0 THEN c.odue ELSE c.due END, c.ivl, ?, ?, ?)
            FROM cards c
            WHERE c.type IN (1, 2)
              AND extract_fsrs_variable(c.data, 's') IS NOT NULL
              {build_deck_filter(deck_id)}
        """, col.sched.today, col.sched.day_cutoff, int(time.time()))
    return pd.DataFrame(rows, columns=['stability', 'difficulty', 'retrievability'])


# =============================================================================
# SUMMARY STATISTICS
# =============================================================================

@per_db
def get_overview_stats(deck_id: int | None = None) -> dict:
    """Review cards, review count and hours studied."""
    deck_filter = build_deck_filter(deck_id)
    conn = connect_db()
    review_cards = conn.execute(
        f"SELECT COUNT(*) FROM cards c WHERE c.type = 2 {deck_filter}").fetchone()[0]
    total_reviews, total_ms = conn.execute(f"""
        SELECT COUNT(*), SUM(r.time)
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.type != 4
          {deck_filter}
    """).fetchone()
    conn.close()

    return {
        'review_cards': review_cards,
        'total_reviews': total_reviews,
        'total_hours': round((total_ms or 0) / 3_600_000, 1),
    }


def get_card_load(deck_id: int | None = None, with_intro: bool = False) -> pd.DataFrame:
    """
    Per-card scheduled review rate for review cards: 1/stored interval.

    Returns DataFrame[did, ivl, lapses, contrib] (+ intro_date if with_intro).
    """
    deck_filter = build_deck_filter(deck_id)
    if with_intro:
        query = f"""
            SELECT c.did, c.ivl, c.lapses, MIN(r.id) / 1000
            FROM cards c
            JOIN revlog r ON r.cid = c.id
            WHERE c.queue = 2 AND c.ivl > 0 AND c.odid = 0
              AND r.type IN (0, 1, 2, 3)
              {deck_filter}
            GROUP BY c.id
        """
    else:
        query = f"""
            SELECT c.did, c.ivl, c.lapses
            FROM cards c
            WHERE c.queue = 2 AND c.ivl > 0 AND c.odid = 0
              {deck_filter}
        """
    conn = connect_db()
    df = pd.read_sql_query(query, conn)
    conn.close()
    df.columns = ['did', 'ivl', 'lapses'] + (['first_ts'] if with_intro else [])

    if df.empty:
        cols = ['did', 'ivl', 'lapses', 'contrib'] + (['intro_date'] if with_intro else [])
        return pd.DataFrame(columns=cols)

    out = pd.DataFrame({
        'did': df['did'], 'ivl': df['ivl'], 'lapses': df['lapses'],
        'contrib': 1.0 / df['ivl'],
    })
    if with_intro:
        out['intro_date'] = pd.to_datetime(df['first_ts'], unit='s').dt.normalize()
    return out


@per_db
def calculate_daily_load(deck_id: int | None = None) -> float:
    """
    Scheduled review rate: Σ(1/interval) over review cards.
    """
    df = get_card_load(deck_id)
    return round(float(df['contrib'].sum()) if not df.empty else 0.0, 2)


@per_db
def get_load_timeseries(deck_id: int | None = None) -> pd.DataFrame:
    """
    Historical daily load: for each day, Σ(1/interval) over all cards in
    review state on that day, reconstructed from the revlog. Each review
    sets an interval that holds until the card's next review, so a card
    contributes 1/interval from each review until the following one (and 0
    while it sits in learning, where the logged interval is non-positive).

    Returns DataFrame[date, load].
    """
    conn = connect_db()
    deck_filter = build_deck_filter(deck_id)
    # Restrict to cards that are currently review cards so the series
    # endpoint matches the current daily-load figure (Σ 1/interval).
    # type 4 (manual/FSRS reschedules) are kept here: they change a card's
    # interval and therefore its load, even though they aren't real reviews.
    df = pd.read_sql_query(f"""
        SELECT r.cid, r.id / 1000 AS ts, r.ivl
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.type IN (0, 1, 2, 3, 4)
          AND c.queue = 2 AND c.odid = 0
          {deck_filter}
        ORDER BY r.cid, r.id
    """, conn)
    # Authoritative current contribution per card (stored interval)
    cur = pd.read_sql_query(f"""
        SELECT c.id AS cid, 1.0 / MAX(c.ivl, 1) AS contrib
        FROM cards c
        WHERE c.queue = 2 AND c.ivl > 0 AND c.odid = 0
          {deck_filter}
    """, conn)
    conn.close()

    if df.empty:
        return pd.DataFrame(columns=['date', 'load'])

    # A card's contribution while a given interval is in effect
    df['contrib'] = np.where(df['ivl'] > 0, 1.0 / df['ivl'], 0.0)
    # Load changes at each review by (new contribution − the card's previous)
    df['delta'] = df['contrib'] - df.groupby('cid')['contrib'].shift(fill_value=0.0)
    df['date'] = pd.to_datetime(df['ts'], unit='s').dt.normalize()

    # Reconcile each card's endpoint to its current stored interval, so the
    # series ends exactly at today's daily load even for interval changes
    # that were never written to the revlog.
    today = pd.Timestamp(datetime.now().date())
    last_contrib = df.groupby('cid')['contrib'].last()
    recon = cur.set_index('cid')['contrib'].subtract(last_contrib, fill_value=0.0)
    recon_df = pd.DataFrame({'date': today, 'delta': recon.to_numpy()})

    events = pd.concat([df[['date', 'delta']], recon_df], ignore_index=True)
    daily = events.groupby('date')['delta'].sum().sort_index()
    full = pd.date_range(daily.index.min(), today, freq='D')
    load = daily.reindex(full, fill_value=0.0).cumsum()
    return pd.DataFrame({'date': load.index, 'load': load.to_numpy()})


@per_db
def get_estimated_due(deck_id: int | None = None) -> pd.DataFrame:
    """Due cards and start-of-day backlog per Anki day, reconstructed from the revlog.

    A review's interval counts from its day, a reschedule's (type 4) from the
    card's last review, which is how Anki logs FSRS rescheduling and Set Due
    Date. The card is due on the resulting day and in the backlog of each later
    day through the day of its next review or reschedule. A card rescheduled
    to a day already past, or still in a learning step when its day ends, is in
    the backlog from the next day. Filtered-deck answers without a new interval
    (previews, cramming) leave the schedule alone. Current deck membership and
    suspension determine inclusion.
    """
    with closing(connect_db()) as conn:
        events = pd.read_sql_query(f"""
            SELECT r.cid, r.ivl, r.type, {anki_date_sql()} AS date
            FROM revlog r JOIN cards c ON r.cid = c.id
            WHERE r.id > 0 AND r.type IN (0, 1, 2, 3, 4) AND (r.type != 3 OR r.ivl > 0)
              AND c.queue != -1 {build_deck_filter(deck_id)}
            ORDER BY r.cid, r.id
        """, conn)
    today = pd.Timestamp(anki_today())
    events['date'] = pd.to_datetime(events['date'])
    events = events[events['date'] <= today]
    if events.empty:
        return pd.DataFrame(columns=['date', 'due_count', 'backlog_count'])

    dates = pd.date_range(events['date'].min(), today)
    day = (events['date'] - dates[0]).dt.days
    cid = events['cid']
    end = day.groupby(cid).shift(-1).fillna(len(dates) - 1).astype(int)
    answered = events['type'] != 4
    base = day.where(answered, day.where(answered).groupby(cid).ffill()).fillna(day)
    due = (base + events['ivl']).astype(int)
    scheduled = (events['ivl'] > 0) & (due > day)
    carried = (events['ivl'] != 0) & ~scheduled
    start = due.where(scheduled, day + 1)
    active = (scheduled | carried) & (start <= end)

    due_counts = np.bincount(start[active & scheduled], minlength=len(dates))
    backlog_changes = np.zeros(len(dates) + 1, dtype=int)
    np.add.at(backlog_changes, (start + scheduled)[active], 1)
    np.add.at(backlog_changes, (end + 1)[active], -1)
    return pd.DataFrame({
        'date': dates, 'due_count': due_counts,
        'backlog_count': backlog_changes[:-1].cumsum(),
    })


@per_db
def get_load_by_introduction(deck_id: int | None = None) -> pd.DataFrame:
    """
    Per-card current load contribution alongside each card's introduction date
    (its first genuine review). Bucketing by month/quarter or session range is
    done in the chart layer. Returns DataFrame[intro_date, contrib].
    """
    df = get_card_load(deck_id, with_intro=True)
    if df.empty:
        return pd.DataFrame(columns=['intro_date', 'contrib'])
    return df[['intro_date', 'contrib']]


@per_db
def get_session_dates(deck_id: int | None = None) -> pd.Series:
    """
    Sorted unique study-session days — days with at least one genuine review
    (types 0-3). Normalised to match the daily series in the load/known-cards
    charts, so a study day can be mapped to a sequential session number.
    """
    conn = connect_db()
    deck_filter = build_deck_filter(deck_id)
    df = pd.read_sql_query(f"""
        SELECT r.id / 1000 AS ts
        FROM revlog r
        JOIN cards c ON r.cid = c.id
        WHERE r.type IN (0, 1, 2, 3)
          {deck_filter}
    """, conn)
    conn.close()

    if df.empty:
        return pd.Series([], dtype='datetime64[ns]')
    return (pd.to_datetime(df['ts'], unit='s').dt.normalize()
            .drop_duplicates().sort_values().reset_index(drop=True))


@per_db
def get_lapse_load(deck_id: int | None = None) -> pd.DataFrame:
    """
    Current review load (Σ 1/interval) and card count grouped by a card's
    lapse count — how much of your daily burden comes from cards that keep
    failing. Review cards only. Returns DataFrame[lapses, cards, load].
    """
    df = get_card_load(deck_id)
    if df.empty:
        return pd.DataFrame(columns=['lapses', 'cards', 'load'])
    return (df.groupby('lapses')
            .agg(cards=('contrib', 'size'), load=('contrib', 'sum'))
            .reset_index().sort_values('lapses').reset_index(drop=True))


@per_db
def get_rollover_hour() -> int:
    """Anki's day-rollover hour (reviews before it belong to the previous day)."""
    with open_collection() as col:
        return int(col.get_config('rollover', 4))


def data_version() -> list | None:
    """
    Changes when anki.db is swapped in (sync, upload) or Anki's day rolls
    over; the page polls it to know when to refresh. None before the first sync.
    """
    try:
        inode = os.stat(get_db_path()).st_ino
        day = (datetime.now() - timedelta(hours=get_rollover_hour())).date()
    except OSError:
        return None
    return [inode, day.isoformat()]


def anki_today():
    """Anki's current day: reviews before the rollover hour belong to the previous day."""
    return (datetime.now() - timedelta(hours=get_rollover_hour())).date()


@per_db
def get_study_stats(deck_id: int | None = None) -> dict:
    """
    Days with reviews (by Anki's day, so a late-night session before the
    rollover counts toward the previous day): all time, in the last 30 days
    (today included), and the current streak, which ends today or, if
    today has no reviews yet, yesterday.
    """
    rollover = get_rollover_hour()
    conn = connect_db()
    study_dates = {
        datetime.strptime(d, '%Y-%m-%d').date() for (d,) in conn.execute(f"""
            SELECT DISTINCT date(r.id/1000, 'unixepoch', 'localtime', '-{rollover} hours')
            FROM revlog r
            JOIN cards c ON r.cid = c.id
            WHERE r.id > 0
              AND r.type != 4
              {build_deck_filter(deck_id)}
        """)
    }
    conn.close()

    today = anki_today()
    day = today if today in study_dates else today - timedelta(days=1)
    streak = 0
    while day in study_dates:
        streak += 1
        day -= timedelta(days=1)
    return {
        'days_studied': len(study_dates),
        'last_30': sum(1 for d in study_dates if (today - d).days < 30),
        'streak': streak,
    }


def _future_due(deck_id: int | None) -> dict[int, int]:
    """Anki's future-due counts: days from Anki's today -> cards (negative = overdue)."""
    with open_collection() as col:
        return dict(col._backend.graphs(search=deck_search(deck_id), days=1).future_due.future_due)


@per_db
def get_workload_summary(deck_id: int | None = None) -> dict:
    """Cards overdue, due today, and due in the next 7 days (today included)."""
    due = _future_due(deck_id)
    return {
        'due_today': due.get(0, 0),
        'due_this_week': sum(n for day, n in due.items() if 0 <= day < 7),
        'overdue_cards': sum(n for day, n in due.items() if day < 0),
    }


@per_db
def get_future_load_forecast(days_ahead: int = 60, deck_id: int | None = None) -> pd.DataFrame:
    """
    Cards due on each of the next `days_ahead` days (day 0 = Anki's today,
    learning cards included), from Anki's future-due graph.

    Returns DataFrame with columns: date, due_count, ma7 (7-day moving average)
    """
    due = _future_due(deck_id)
    today = anki_today()
    out = pd.DataFrame({
        'date': [today + timedelta(days=d) for d in range(days_ahead)],
        'due_count': [due.get(d, 0) for d in range(days_ahead)],
    })
    out['ma7'] = out['due_count'].rolling(window=7, min_periods=1).mean()
    return out
