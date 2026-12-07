import unittest
from datetime import datetime, timedelta

from recurrence import latest_occurrence, next_occurrence, task_for_occurrence


class RecurrenceTests(unittest.TestCase):
    def test_daily_boundaries(self):
        rule = {'frequency': 'daily', 'time': '09:15'}
        start = datetime(2026, 12, 31, 9, 15)
        self.assertEqual(next_occurrence(rule, start - timedelta(seconds=1)), start)
        self.assertEqual(latest_occurrence(rule, start), start)
        self.assertEqual(next_occurrence(rule, start), datetime(2027, 1, 1, 9, 15))

    def test_weekly_crosses_year_boundary(self):
        rule = {'frequency': 'weekly', 'day': 0, 'time': '08:30'}
        start = datetime(2027, 1, 4, 8, 30)  # Monday
        earlier = start - timedelta(microseconds=1)
        self.assertEqual(latest_occurrence(rule, earlier), datetime(2026, 12, 28, 8, 30))
        self.assertEqual(next_occurrence(rule, earlier), start)
        self.assertEqual(latest_occurrence(rule, start), start)
        self.assertEqual(next_occurrence(rule, start), datetime(2027, 1, 11, 8, 30))

    def test_monthly_skips_missing_day_in_both_directions(self):
        rule = {'frequency': 'monthly', 'day': 31, 'time': '00:00'}
        february = datetime(2026, 2, 28, 23, 59)
        self.assertEqual(latest_occurrence(rule, february), datetime(2026, 1, 31))
        self.assertEqual(next_occurrence(rule, february), datetime(2026, 3, 31))
        self.assertEqual(next_occurrence(rule, datetime(2026, 3, 31)), datetime(2026, 5, 31))

    def test_monthly_leap_day(self):
        rule = {'frequency': 'monthly', 'day': 29, 'time': '06:00'}
        start = datetime(2028, 2, 29, 6)
        self.assertEqual(next_occurrence(rule, datetime(2028, 2, 1)), start)
        self.assertEqual(latest_occurrence(rule, start), start)
        self.assertEqual(next_occurrence(rule, start), datetime(2028, 3, 29, 6))

    def test_concrete_deadline_across_midnight(self):
        start = datetime(2026, 12, 31, 23)
        task = task_for_occurrence({
            'text': '核对账单', 'priority': 2, 'mode': 'datetime',
            'deadline_days': 1, 'deadline_time': '01:30',
        }, start)
        self.assertEqual(task['created_at'], start)
        self.assertEqual(task['deadline'], datetime(2027, 1, 1, 1, 30))
        self.assertEqual(task['status'], 'in_progress')

    def test_countdown_tasks_keep_scheduled_start_and_independent_ids(self):
        rule = {'text': '喝水', 'priority': 3, 'mode': 'countdown', 'seconds': 30}
        start = datetime(2026, 12, 7, 9, 15)
        first = task_for_occurrence(rule, start)
        second = task_for_occurrence(rule, start + timedelta(days=1))
        self.assertEqual((first['created_at'], first['deadline']), (start, 30))
        self.assertEqual((first['text'], first['priority']), ('喝水', 3))
        self.assertNotEqual(first['id'], second['id'])


if __name__ == '__main__':
    unittest.main()
