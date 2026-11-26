import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd

from src.charts_session import create_daily_reviews_chart
from src.data_loader import get_daily_reviews


def reviews(dates, counts):
    return pd.DataFrame({
        'date': pd.to_datetime(dates), 'daily_reviews': counts,
        'minutes': [count / 10 for count in counts],
    })


class DailyReviewsChartTest(unittest.TestCase):
    def setUp(self):
        self.today = pd.Timestamp.now().normalize()

    def test_calendar_average_includes_internal_and_trailing_zero_days(self):
        start = self.today - pd.Timedelta(days=13)
        data = reviews([start, start + pd.Timedelta(days=7)], [70, 70])
        original = data.copy(deep=True)
        fig = create_daily_reviews_chart(data, self.today)
        bars, average = fig.data
        self.assertEqual(bars.type, 'bar')
        self.assertEqual(list(bars.y), [70] + [0] * 6 + [70] + [0] * 6)
        self.assertEqual(average.name, '7-day average')
        self.assertEqual(average.y[6], 10)
        self.assertEqual(average.y[-1], 10)
        self.assertEqual(pd.Timestamp(bars.x[-1]), self.today)
        self.assertEqual(float(bars.customdata[1][0]), 0)
        self.assertIn('customdata[1]', bars.hovertemplate)
        pd.testing.assert_frame_equal(data, original)

    def test_cutoff_keeps_lookback_in_average_and_bounds_due_line(self):
        start = self.today - pd.Timedelta(days=6)
        data = reviews([start, self.today], [70, 7])
        due = pd.DataFrame({'date': pd.date_range(start, self.today),
                            'due_count': [20] * 7, 'backlog_count': [0] * 7})
        fig = create_daily_reviews_chart(data, self.today, due, display_start=self.today)
        bars, average, estimated_due = fig.data
        self.assertEqual(list(bars.y), [7])
        self.assertEqual(list(average.y), [11])
        self.assertEqual(list(pd.to_datetime(estimated_due.x)), [self.today])
        self.assertEqual(fig.layout.yaxis.range[0], 0)
        self.assertGreater(fig.layout.yaxis.range[1], 20)
        self.assertLess(pd.Timestamp(fig.layout.xaxis.range[0]), self.today)
        self.assertGreater(pd.Timestamp(fig.layout.xaxis.range[1]), self.today)

    def test_leading_zero_days_and_partial_average_at_start_of_history(self):
        start = self.today - pd.Timedelta(days=3)
        fig = create_daily_reviews_chart(reviews([self.today], [70]), self.today, display_start=start)
        self.assertEqual(list(fig.data[0].y), [0, 0, 0, 70])
        self.assertEqual(list(fig.data[1].y), [0, 0, 0, 70])

    def test_initial_average_counts_inactive_lookback_for_existing_deck(self):
        data = reviews([self.today], [70])
        data.attrs['first_review_date'] = self.today - pd.Timedelta(days=100)
        fig = create_daily_reviews_chart(data, self.today, display_start=self.today)
        self.assertEqual(list(fig.data[1].y), [10])

    def test_sessions_keep_study_days_and_seven_study_day_average(self):
        dates = pd.date_range(self.today - pd.Timedelta(days=27), periods=8, freq='3D')
        fig = create_daily_reviews_chart(reviews(dates, [70] + [7] * 7), self.today, use_sessions=True)
        self.assertEqual(list(fig.data[0].x), list(range(8)))
        self.assertEqual(fig.data[1].name, '7-study-day average')
        self.assertEqual(fig.data[1].y[-1], 7)
        self.assertEqual(fig.layout.xaxis.title.text, 'Session Number')

    def test_empty_range_even_with_lookback_data(self):
        self.assertEqual(len(create_daily_reviews_chart(pd.DataFrame(), self.today).data), 0)
        data = reviews([self.today - pd.Timedelta(days=1)], [70])
        self.assertEqual(len(create_daily_reviews_chart(data, self.today, display_start=self.today).data), 0)

    def test_spikes_are_visible_and_first_average_uses_available_days(self):
        dates = pd.date_range(self.today - pd.Timedelta(days=9), self.today)
        fig = create_daily_reviews_chart(reviews(dates, [1000] + [1] * 9), self.today)
        self.assertEqual(fig.data[1].y[0], 1000)
        self.assertEqual(fig.layout.yaxis.range[0], 0)
        self.assertGreater(fig.layout.yaxis.range[1], 1000)


class DailyReviewsDataTest(unittest.TestCase):
    def test_daily_query_counts_whole_anki_days_from_the_boundary_day(self):
        today = datetime.now().date()
        boundary = datetime.combine(today - timedelta(days=7), datetime.min.time()).replace(hour=4)
        conn = sqlite3.connect(':memory:')
        conn.executescript('''
            CREATE TABLE cards (id INTEGER, queue INTEGER, did INTEGER);
            CREATE TABLE revlog (id INTEGER, cid INTEGER, ease INTEGER, time INTEGER, type INTEGER);
            INSERT INTO cards VALUES (1, 2, 42), (2, -1, 42), (3, 2, 43);
        ''')
        for when, cid, kind in [(boundary - timedelta(seconds=1), 1, 1),
                                (boundary + timedelta(hours=1), 1, 1),
                                (boundary + timedelta(hours=2), 2, 1),
                                (boundary + timedelta(hours=3), 3, 1),
                                (boundary + timedelta(hours=4), 1, 4),
                                (boundary + timedelta(hours=22), 1, 1)]:
            conn.execute('INSERT INTO revlog VALUES (?, ?, 3, 6000, ?)',
                         (int(when.timestamp() * 1000), cid, kind))
        with patch('src.data_loader.connect_db', return_value=conn), patch(
            'src.data_loader.get_rollover_hour', return_value=4
        ), patch('src.data_loader.anki_today', return_value=today):
            data = get_daily_reviews.__wrapped__(7, deck_id=42)
        self.assertEqual(list(data['daily_reviews']), [2])
        self.assertEqual(data['date'].iloc[0], pd.Timestamp(boundary.date()))
        self.assertEqual(data.attrs['first_review_date'], pd.Timestamp(boundary.date()) - pd.Timedelta(days=1))

    def test_callback_fetches_lookback_and_preserves_empty_state(self):
        from src.callbacks import _VIEWS

        build = _VIEWS['daily-reviews'][1]
        today = pd.Timestamp.now().normalize()
        data = reviews([today - pd.Timedelta(days=7)], [70])
        with patch('src.callbacks.get_daily_reviews', return_value=data) as fetch, patch(
            'src.callbacks.get_estimated_due', return_value=pd.DataFrame()
        ), patch('src.callbacks.anki_today', return_value=today.date()):
            fig = build(42, 1, today - pd.Timedelta(days=1), False)
        fetch.assert_called_once_with(7, deck_id=42)
        self.assertEqual(len(fig.data), 0)

    def test_callback_serializes_date_bars_and_average(self):
        from src.callbacks import _view_figure

        today = pd.Timestamp.now().normalize()
        data = reviews([today], [70])
        data.attrs['first_review_date'] = today - pd.Timedelta(days=100)
        with patch('src.callbacks.get_daily_reviews', return_value=data), patch(
            'src.callbacks.get_estimated_due', return_value=pd.DataFrame()
        ), patch('src.callbacks.anki_today', return_value=today.date()):
            fig = _view_figure.__wrapped__('daily-reviews', '42', '1', 'dates')
        self.assertEqual(fig.layout.xaxis.type, 'date')
        self.assertEqual(list(fig.data[0].y), [0, 70])
        self.assertEqual(list(fig.data[1].y), [0, 10])
        self.assertEqual(fig.data[0].x[-1], today.value / 1_000_000)
        self.assertIn('7-day average', fig.to_json())


if __name__ == '__main__':
    unittest.main()
