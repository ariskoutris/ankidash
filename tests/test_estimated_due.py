import sqlite3
import unittest
from unittest.mock import patch

import pandas as pd

from src import data_loader
from src.charts_session import create_daily_reviews_chart


class EstimatedDueTest(unittest.TestCase):
    def test_late_early_learning_rescheduled_and_late_night_cards(self):
        today = pd.Timestamp.now().normalize()
        conn = sqlite3.connect(':memory:')
        conn.executescript('''
            CREATE TABLE cards (id INTEGER, queue INTEGER, did INTEGER);
            CREATE TABLE revlog (id INTEGER, cid INTEGER, ivl INTEGER, type INTEGER);
            INSERT INTO cards VALUES (1, 2, 42), (2, 2, 42), (3, 1, 42), (4, 2, 42),
                                     (5, -1, 42), (6, 2, 43), (7, 2, 42), (8, 2, 42),
                                     (9, 0, 42);
        ''')
        # (card, day offset, hour, interval, revlog type)
        events = [(1, -8, 12, 2, 1), (1, -3, 12, 10, 1),     # due -6, reviewed late
                  (2, -8, 12, 3, 1), (2, -6, 12, 3, 1),      # reviewed early, due -3
                  (3, -8, 12, 1, 0), (3, -7, 12, -600, 2),   # left in relearning
                  (4, -8, 12, 2, 1), (4, -7, 12, 4, 4),      # rescheduled: 4 days from -8
                  (5, -8, 12, 1, 1), (6, -8, 12, 1, 1),      # suspended, other deck
                  (7, -5, 2, 2, 1),                          # before rollover: Anki day -6
                  (8, -8, 12, 1, 1), (8, -5, 12, 1, 4),      # rescheduled into the past
                  (9, -2, 12, -600, 3)]                      # filtered-deck preview
        for cid, offset, hour, interval, kind in events:
            when = (today + pd.Timedelta(days=offset, hours=hour)).to_pydatetime()
            conn.execute('INSERT INTO revlog VALUES (?, ?, ?, ?)',
                         (int(when.timestamp() * 1000) + cid, cid, interval, kind))
        with patch('src.data_loader.connect_db', return_value=conn), patch(
            'src.data_loader.get_rollover_hour', return_value=4
        ), patch('src.data_loader.anki_today', return_value=today.date()):
            data = data_loader.get_estimated_due.__wrapped__(deck_id=42).set_index('date')
        def counts(offset):
            row = data.loc[today + pd.Timedelta(days=offset)]
            return int(row['due_count']), int(row['backlog_count'])
        self.assertEqual(counts(-7), (2, 0))
        self.assertEqual(counts(-6), (1, 2))
        self.assertEqual(counts(-5), (0, 3))
        self.assertEqual(counts(-4), (2, 3))
        self.assertEqual(counts(-3), (1, 5))
        self.assertEqual(counts(-2), (0, 5))
        self.assertEqual(counts(0), (0, 5))

    def test_chart_toggles_backlog_and_preserves_source_data(self):
        today = pd.Timestamp.now().normalize()
        reviews = pd.DataFrame({'date': [today], 'daily_reviews': [3], 'minutes': [1]})
        due = pd.DataFrame({'date': [today], 'due_count': [2], 'backlog_count': [20]})
        original = due.copy(deep=True)
        fig = create_daily_reviews_chart(reviews, today, due_df=due)
        self.assertEqual(fig.data[-1].name, 'Estimated due')
        self.assertEqual(list(fig.data[-1].y), [2])
        fig = create_daily_reviews_chart(reviews, today, due_df=due, include_backlog=True)
        self.assertEqual(fig.data[-1].name, 'Estimated due + backlog')
        self.assertEqual(list(fig.data[-1].y), [22])
        self.assertGreater(fig.layout.yaxis.range[1], 22)
        pd.testing.assert_frame_equal(due, original)

    def test_dates_with_due_cards_show_zero_bars_when_no_reviews(self):
        today = pd.Timestamp.now().normalize()
        due = pd.DataFrame({'date': [today], 'due_count': [2], 'backlog_count': [5]})
        fig = create_daily_reviews_chart(pd.DataFrame(), today, due_df=due, display_start=today)
        self.assertEqual(list(fig.data[0].y), [0])
        self.assertEqual(list(fig.data[-1].y), [2])

    def test_sessions_align_due_counts_to_study_dates(self):
        today = pd.Timestamp.now().normalize()
        dates = pd.date_range(today - pd.Timedelta(days=2), today)
        reviews = pd.DataFrame({'date': dates[[0, 2]], 'daily_reviews': [3, 4], 'minutes': [1, 2]})
        due = pd.DataFrame({'date': dates, 'due_count': [1, 9, 2], 'backlog_count': [0, 1, 3]})
        fig = create_daily_reviews_chart(reviews, today, due_df=due, include_backlog=True,
                                         use_sessions=True)
        self.assertEqual(list(fig.data[-1].x), [0, 1])
        self.assertEqual(list(fig.data[-1].y), [1, 5])

    def test_panel_callback_applies_toggle_and_hides_it_for_speed(self):
        from src.callbacks import _view_figure, update_daily_reviews_panel

        today = pd.Timestamp.now().normalize()
        reviews = pd.DataFrame({'date': [today], 'daily_reviews': [3], 'minutes': [1]})
        due = pd.DataFrame({'date': [today], 'due_count': [2], 'backlog_count': [20]})
        with patch('src.callbacks.get_daily_reviews', return_value=reviews), patch(
            'src.callbacks.get_estimated_due', return_value=due
        ), patch('src.callbacks._view_figure', side_effect=_view_figure.__wrapped__), patch(
            'src.callbacks.anki_today', return_value=today.date()
        ):
            off, style = update_daily_reviews_panel('daily-reviews', '7', 'dates', 0, '42', [])
            on, _ = update_daily_reviews_panel('daily-reviews', '7', 'dates', 0, '42', ['backlog'])
        self.assertEqual(style, {})
        self.assertEqual(list(off.data[-1].y), [2])
        self.assertEqual(list(on.data[-1].y), [22])
        with patch('src.callbacks._view_figure', return_value=off):
            _, style = update_daily_reviews_panel('review-speed', '7', 'dates', 0, '42', ['backlog'])
        self.assertEqual(style, {'display': 'none'})

    def test_layout_persists_backlog_choice_defaulting_to_off(self):
        from src.layout import _grid_panel

        pending = [_grid_panel('chart-daily-reviews', 2)]
        while pending:
            item = pending.pop()
            if item is None:
                continue
            if getattr(item, 'id', None) == 'daily-reviews-backlog':
                self.assertEqual(item.value, [])
                self.assertTrue(item.persistence)
                self.assertEqual(item.persistence_type, 'local')
                return
            children = getattr(item, 'children', None)
            pending.extend(children if isinstance(children, list) else [children])
        self.fail('Backlog checkbox missing')


if __name__ == '__main__':
    unittest.main()
