"""Clock actions, locations, times of day, and the rule for random offsets.
Times are kept as minutes since midnight."""
import re

ACTIONS = ("start_day", "lunch_break", "after_lunch", "stop_day")
LOCATIONS = ("home", "office")

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_time(value):
    """Return minutes since midnight for 'H:MM'/'HH:MM', else None."""
    m = _TIME_RE.match(value) if isinstance(value, str) else None
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def format_minutes(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def jitter_problems(before, after, window_minutes):
    """Why a random offset of `before` minutes early to `after` minutes late
    isn't allowed with this window (empty when it is). Each person sets their
    own; the window is the instance's safety rule: an action never runs
    outside it, and above all never late."""
    problems = []
    for label, value in (("before", before), ("after", after)):
        if not isinstance(value, int) or value < 0:
            problems.append(f"the random offset {label} must be 0 or more minutes")
        elif value > window_minutes:
            problems.append(f"the random offset {label} ({value} min) must not be larger than "
                            f"the {window_minutes}-minute window")
    return problems

