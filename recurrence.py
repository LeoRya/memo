"""Calendar rules for recurring tasks, expressed in local wall time."""

from datetime import datetime, time, timedelta
from uuid import uuid4


def _occurrence(rule, reference, forward):
    step = timedelta(days=1 if forward else -1)
    candidate = datetime.combine(reference.date(), time.fromisoformat(rule['time']))
    if (forward and candidate <= reference) or (not forward and candidate > reference):
        candidate += step

    frequency = rule['frequency']
    if frequency == 'daily':
        return candidate

    day = rule['day']
    if frequency == 'weekly' and day in range(7):
        days_ahead = (day - candidate.weekday()) % 7
        if not forward and days_ahead:
            days_ahead -= 7
        return candidate + timedelta(days=days_ahead)

    if frequency == 'monthly' and day in range(1, 32):
        # Looking for the actual day skips short months without shifting the rule.
        while candidate.day != day:
            candidate += step
        return candidate

    raise ValueError('Invalid recurrence frequency or day')


def next_occurrence(rule, after: datetime) -> datetime:
    """First scheduled start strictly after the given local datetime."""
    return _occurrence(rule, after, forward=True)


def latest_occurrence(rule, now: datetime) -> datetime:
    """Most recent scheduled start, including an occurrence exactly at now."""
    return _occurrence(rule, now, forward=False)


def occurrence_deadline(rule, start: datetime) -> datetime:
    if rule['mode'] == 'countdown':
        return start + timedelta(seconds=rule['seconds'])
    if rule['mode'] == 'datetime':
        due_date = start.date() + timedelta(days=rule['deadline_days'])
        return datetime.combine(due_date, time.fromisoformat(rule['deadline_time']))
    raise ValueError('Invalid deadline mode')


def task_for_occurrence(rule, start: datetime) -> dict:
    """Create an ordinary task whose timing is anchored to its scheduled start."""
    deadline = rule['seconds'] if rule['mode'] == 'countdown' else occurrence_deadline(rule, start)
    return {
        'id': uuid4().hex,
        'text': rule['text'],
        'priority': rule['priority'],
        'mode': rule['mode'],
        'deadline': deadline,
        'created_at': start,
        'status': 'in_progress',
    }
