# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""Tests for date_parser.py: timezone handling, invalid inputs, relative dates."""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import freezegun
import pytest
from dateutil.relativedelta import relativedelta

from superset.commands.chart.exceptions import (
    TimeDeltaAmbiguousError,
    TimeRangeAmbiguousError,
    TimeRangeParseFailError,
)
from superset.utils.date_parser import (
    add_ago_to_since,
    datetime_eval,
    dttm_from_timetuple,
    get_past_or_future,
    get_relative_base,
    get_since_until,
    handle_end_of,
    handle_modifier_and_unit,
    handle_scope_and_unit,
    handle_start_of,
    normalize_time_delta,
    parse_human_datetime,
    parse_human_timedelta,
)

# ---------------------------------------------------------------------------
# Tests for timezone-aware date parsing
# ---------------------------------------------------------------------------


def test_parse_human_datetime_iso8601_with_utc_offset() -> None:
    """ISO 8601 strings with timezone offsets are parsed correctly."""
    result = parse_human_datetime("2023-06-15T10:30:00+05:00")
    assert result.year == 2023
    assert result.month == 6
    assert result.day == 15
    assert result.hour == 10
    assert result.minute == 30


def test_parse_human_datetime_iso8601_with_negative_offset() -> None:
    result = parse_human_datetime("2023-01-01T00:00:00-08:00")
    assert result.year == 2023
    assert result.month == 1
    assert result.day == 1
    assert result.hour == 0
    assert result.minute == 0


def test_parse_human_datetime_iso8601_with_z_suffix() -> None:
    """UTC indicated by 'Z' suffix."""
    result = parse_human_datetime("2023-03-15T12:00:00Z")
    assert result.year == 2023
    assert result.month == 3
    assert result.day == 15
    assert result.hour == 12


def test_get_since_until_with_timezone_offset_strings() -> None:
    """get_since_until handles ISO strings with timezone offsets."""
    result = get_since_until("2023-01-01T00:00:00+00:00 : 2023-12-31T23:59:59+00:00")
    assert result[0] is not None
    assert result[0].year == 2023
    assert result[0].month == 1
    assert result[0].day == 1
    assert result[1] is not None
    assert result[1].year == 2023
    assert result[1].month == 12
    assert result[1].day == 31
    assert result[1].hour == 23
    assert result[1].minute == 59
    assert result[1].second == 59


def test_get_since_until_with_z_suffix() -> None:
    result = get_since_until("2023-06-01T00:00:00Z : 2023-06-30T23:59:59Z")
    assert result[0] is not None
    assert result[0].year == 2023
    assert result[0].month == 6
    assert result[0].day == 1
    assert result[1] is not None
    assert result[1].year == 2023
    assert result[1].month == 6
    assert result[1].day == 30
    assert result[1].hour == 23
    assert result[1].minute == 59


# ---------------------------------------------------------------------------
# Tests for invalid/malformed date strings
# ---------------------------------------------------------------------------


def test_parse_human_datetime_completely_invalid() -> None:
    """Completely nonsensical strings raise TimeRangeParseFailError."""
    with pytest.raises(TimeRangeParseFailError):
        parse_human_datetime("not_a_date_at_all")


def test_parse_human_datetime_random_words() -> None:
    with pytest.raises(TimeRangeParseFailError):
        parse_human_datetime("foo bar baz")


def test_parse_human_datetime_empty_string_raises() -> None:
    """Empty string should raise an error."""
    with pytest.raises((TimeRangeParseFailError, TimeRangeAmbiguousError)):
        parse_human_datetime("")


def test_parse_human_datetime_special_characters() -> None:
    with pytest.raises(TimeRangeParseFailError):
        parse_human_datetime("!@#$%^&*()")


def test_parse_human_datetime_ambiguous_period_raises() -> None:
    """Ambiguous period expressions like '3 months' raise TimeRangeAmbiguousError."""
    with pytest.raises(TimeRangeAmbiguousError):
        parse_human_datetime("3 months")

    with pytest.raises(TimeRangeAmbiguousError):
        parse_human_datetime("10 hours")

    with pytest.raises(TimeRangeAmbiguousError):
        parse_human_datetime("1 quarter")

    with pytest.raises(TimeRangeAmbiguousError):
        parse_human_datetime("52 weeks")


def test_normalize_time_delta_invalid_format() -> None:
    """normalize_time_delta raises TimeDeltaAmbiguousError for invalid inputs."""
    with pytest.raises(TimeDeltaAmbiguousError):
        normalize_time_delta("not a delta")

    with pytest.raises(TimeDeltaAmbiguousError):
        normalize_time_delta("")

    with pytest.raises(TimeDeltaAmbiguousError):
        normalize_time_delta("yesterday")


def test_normalize_time_delta_valid_inputs() -> None:
    assert normalize_time_delta("5 days ago") == {"days": -5}
    assert normalize_time_delta("3 weeks later") == {"weeks": 3}
    assert normalize_time_delta("1 year ago") == {"years": -1}
    assert normalize_time_delta("2 months later") == {"months": 2}
    assert normalize_time_delta("10 hours ago") == {"hours": -10}
    assert normalize_time_delta("30 minutes later") == {"minutes": 30}
    assert normalize_time_delta("45 seconds ago") == {"seconds": -45}


def test_get_since_until_invalid_range_raises() -> None:
    """A time range where since > until raises ValueError."""
    with pytest.raises(ValueError, match="cannot be larger"):  # noqa: PT011
        get_since_until("2023-12-31T00:00:00 : 2023-01-01T00:00:00")


def test_datetime_eval_invalid_expression_raises() -> None:
    """Invalid expressions in datetime_eval raise ValueError."""
    with pytest.raises(ValueError):  # noqa: PT011
        datetime_eval("INVALID_FUNC('today')")


def test_datetime_eval_none_returns_none() -> None:
    assert datetime_eval(None) is None
    assert datetime_eval("") is None


# ---------------------------------------------------------------------------
# Tests for relative dates: "last week", "last month", "yesterday", etc.
# ---------------------------------------------------------------------------


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_parse_human_datetime_yesterday() -> None:
    result = parse_human_datetime("yesterday")
    assert result.date() == datetime(2023, 6, 14).date()


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_parse_human_datetime_tomorrow() -> None:
    result = parse_human_datetime("tomorrow")
    assert result.date() == datetime(2023, 6, 16).date()


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_parse_human_datetime_last_week() -> None:
    """'last week' should resolve to approximately 7 days ago."""
    result = parse_human_datetime("last week")
    expected_date = datetime(2023, 6, 8).date()
    assert result.date() == expected_date


@freezegun.freeze_time("2023-03-15 10:30:00")
def test_parse_human_datetime_last_month() -> None:
    """'last month' via parsedatetime resolves to a date in the previous month."""
    result = parse_human_datetime("last month")
    assert result.month == 2
    assert result.year == 2023


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_parse_human_datetime_one_year_ago() -> None:
    result = parse_human_datetime("one year ago")
    expected_date = (datetime(2023, 6, 15) - relativedelta(years=1)).date()
    assert result.date() == expected_date


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_parse_human_datetime_two_years_after() -> None:
    result = parse_human_datetime("2 years after")
    expected_date = (datetime(2023, 6, 15) + relativedelta(years=2)).date()
    assert result.date() == expected_date


@patch("superset.utils.date_parser.datetime")
def test_parse_human_timedelta_relative_periods(mock_datetime: Mock) -> None:
    """parse_human_timedelta returns correct timedeltas for relative expressions."""
    mock_datetime.now.return_value = datetime(2023, 6, 15)
    mock_datetime.side_effect = lambda *args, **kw: datetime(*args, **kw)

    assert parse_human_timedelta("1 day") == timedelta(days=1)
    assert parse_human_timedelta("-1 day") == timedelta(days=-1)
    assert parse_human_timedelta("1 week") == timedelta(weeks=1)
    assert parse_human_timedelta("-1 week") == timedelta(weeks=-1)


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_last_week() -> None:
    """'Last week' time range resolves to ~7 days before today."""
    result = get_since_until("Last week")
    since, until = result
    assert since is not None
    assert until is not None
    assert since < until
    assert (until - since).days == 7


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_last_month() -> None:
    result = get_since_until("Last month")
    since, until = result
    assert since is not None
    assert until is not None
    assert since < until
    assert 28 <= (until - since).days <= 31


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_last_year() -> None:
    result = get_since_until("Last year")
    since, until = result
    assert since is not None
    assert until is not None
    assert since < until
    assert 365 <= (until - since).days <= 366


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_last_quarter() -> None:
    result = get_since_until("Last quarter")
    since, until = result
    assert since is not None
    assert until is not None
    assert since < until
    assert 89 <= (until - since).days <= 92


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_next_5_days() -> None:
    result = get_since_until("Next 5 days")
    since, until = result
    assert since is not None
    assert until is not None
    assert since < until
    assert (until - since).days == 5


# ---------------------------------------------------------------------------
# Tests for helper functions
# ---------------------------------------------------------------------------


def test_get_relative_base_granular_units() -> None:
    assert get_relative_base("second") == "now"
    assert get_relative_base("minute") == "now"
    assert get_relative_base("hour") == "now"


def test_get_relative_base_broad_units() -> None:
    assert get_relative_base("day") == "today"
    assert get_relative_base("week") == "today"
    assert get_relative_base("month") == "today"
    assert get_relative_base("quarter") == "today"
    assert get_relative_base("year") == "today"


def test_get_relative_base_unknown_unit_raises() -> None:
    with pytest.raises(ValueError, match="Unknown unit"):
        get_relative_base("decade")


def test_get_relative_base_with_relative_start() -> None:
    assert get_relative_base("day", "now") == "now"
    assert get_relative_base("hour", "today") == "today"


def test_handle_start_of_valid_units() -> None:
    assert handle_start_of("DATETIME('today')", "year") == (
        "DATETRUNC(DATETIME('today'), year)"
    )
    assert handle_start_of("DATETIME('today')", "month") == (
        "DATETRUNC(DATETIME('today'), month)"
    )
    assert handle_start_of("DATETIME('today')", "week") == (
        "DATETRUNC(DATETIME('today'), week)"
    )
    assert handle_start_of("DATETIME('today')", "day") == (
        "DATETRUNC(DATETIME('today'), day)"
    )
    assert handle_start_of("DATETIME('today')", "quarter") == (
        "DATETRUNC(DATETIME('today'), quarter)"
    )


def test_handle_start_of_invalid_unit_raises() -> None:
    with pytest.raises(ValueError, match="Invalid unit"):
        handle_start_of("DATETIME('today')", "hour")


def test_handle_end_of_valid_units() -> None:
    assert handle_end_of("DATETIME('today')", "year") == (
        "LASTDAY(DATETIME('today'), year)"
    )
    assert handle_end_of("DATETIME('today')", "month") == (
        "LASTDAY(DATETIME('today'), month)"
    )
    assert handle_end_of("DATETIME('today')", "week") == (
        "LASTDAY(DATETIME('today'), week)"
    )


def test_handle_end_of_invalid_unit_raises() -> None:
    with pytest.raises(ValueError, match="Invalid unit"):
        handle_end_of("DATETIME('today')", "second")


def test_handle_scope_and_unit_this() -> None:
    result = handle_scope_and_unit("this", "", "day", "today")
    assert result == "DATETIME('today')"


def test_handle_scope_and_unit_last() -> None:
    result = handle_scope_and_unit("last", "2", "week", "today")
    assert result == "DATEADD(DATETIME('today'), -2, week)"


def test_handle_scope_and_unit_next() -> None:
    result = handle_scope_and_unit("next", "3", "month", "today")
    assert result == "DATEADD(DATETIME('today'), 3, month)"


def test_handle_scope_and_unit_prior() -> None:
    result = handle_scope_and_unit("prior", "1", "year", "today")
    assert result == "DATEADD(DATETIME('today'), -1, year)"


def test_handle_scope_and_unit_invalid_scope_raises() -> None:
    with pytest.raises(ValueError, match="Invalid scope"):
        handle_scope_and_unit("invalid", "1", "day", "today")


def test_handle_modifier_and_unit_start_of() -> None:
    result = handle_modifier_and_unit("start of", "this", "", "month", "today")
    assert result == "DATETRUNC(DATETIME('today'), month)"


def test_handle_modifier_and_unit_end_of() -> None:
    result = handle_modifier_and_unit("end of", "this", "", "year", "today")
    assert result == "LASTDAY(DATETIME('today'), year)"


def test_handle_modifier_and_unit_beginning_of() -> None:
    result = handle_modifier_and_unit("beginning of", "last", "1", "year", "today")
    assert result == "DATETRUNC(DATEADD(DATETIME('today'), -1, year), year)"


def test_handle_modifier_and_unit_invalid_modifier_raises() -> None:
    with pytest.raises(ValueError, match="Unknown modifier"):
        handle_modifier_and_unit("middle of", "this", "", "month", "today")


def test_add_ago_to_since_appends_ago() -> None:
    assert add_ago_to_since("7 days") == "7 days ago"
    assert add_ago_to_since("1 year") == "1 year ago"
    assert add_ago_to_since("3 weeks") == "3 weeks ago"


def test_add_ago_to_since_does_not_append_for_non_grains() -> None:
    assert add_ago_to_since("yesterday") == "yesterday"
    assert add_ago_to_since("7 days ago") == "7 days ago"
    assert add_ago_to_since("2023-01-01") == "2023-01-01"


def test_dttm_from_timetuple() -> None:
    dt = datetime(2023, 6, 15, 10, 30, 45)
    result = dttm_from_timetuple(dt.timetuple())
    assert result == datetime(2023, 6, 15, 10, 30, 45)


# ---------------------------------------------------------------------------
# Tests for get_past_or_future with relative dates
# ---------------------------------------------------------------------------


def test_get_past_or_future_relative_days() -> None:
    source = datetime(2023, 6, 15)
    result = get_past_or_future("3 days", source)
    assert result == datetime(2023, 6, 18)


def test_get_past_or_future_negative_days() -> None:
    source = datetime(2023, 6, 15)
    result = get_past_or_future("-3 days", source)
    assert result == datetime(2023, 6, 12)


def test_get_past_or_future_months() -> None:
    source = datetime(2023, 1, 31)
    result = get_past_or_future("1 month", source)
    assert result == datetime(2023, 2, 28)


def test_get_past_or_future_year_leap() -> None:
    source = datetime(2024, 2, 29)
    result = get_past_or_future("1 year", source)
    assert result == datetime(2025, 2, 28)


def test_get_past_or_future_none_input() -> None:
    """None or empty string should return approximately the source time."""
    source = datetime(2023, 6, 15, 10, 0, 0)
    result = get_past_or_future(None, source)
    assert result == source

    result = get_past_or_future("", source)
    assert result == source


# ---------------------------------------------------------------------------
# Tests for edge cases in get_since_until
# ---------------------------------------------------------------------------


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_no_time_range() -> None:
    """'No filter' returns (None, None)."""
    result = get_since_until("No filter")
    assert result == (None, None)


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_none_input() -> None:
    result = get_since_until(None)
    assert result[0] is None
    assert result[1] is not None


@freezegun.freeze_time("2023-01-01 00:00:00")
def test_get_since_until_previous_calendar_month() -> None:
    result = get_since_until("previous calendar month")
    assert result == (datetime(2022, 12, 1), datetime(2023, 1, 1))


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_current_day() -> None:
    result = get_since_until("Current day")
    assert result == (datetime(2023, 6, 15), datetime(2023, 6, 16))


@freezegun.freeze_time("2023-06-15 10:30:00")
def test_get_since_until_current_month() -> None:
    result = get_since_until("Current month")
    assert result == (datetime(2023, 6, 1), datetime(2023, 7, 1))


@freezegun.freeze_time("2023-01-15 00:00:00")
def test_get_since_until_current_year() -> None:
    result = get_since_until("Current year")
    assert result == (datetime(2023, 1, 1), datetime(2024, 1, 1))
