from datetime import date, datetime

import pytest

from tystio.packs.ko.date import resolve

TODAY = date(2024, 1, 31)


@pytest.mark.parametrize(
    "expression",
    [
        "3/4분기",
        "1/3 가량",
        "10/10 만점",
        "24/7",
        "점수 9/10",
        "3일 전화 주세요",
        "5월 3일 후",
        "3월 5일부터 7일까지",
        "3월 5일~7일",
        "2024-03-05 이후",
        "내일까지",
        "3일 후부터",
        "오늘날",
        "내일모레쯤",
        "어제오늘",
        "1.5일 후",
        "2,5일 전",
        "오늘이나 내일",
        "오늘과 내일",
        "어제랑 오늘",
        "내일이나 모레",
        "어제부터 3일 후",
        "내일로부터 3일 뒤",
        "내일부터 2주 뒤",
        "3일 후부터 2주 뒤",
    ],
)
def test_unmodelled_expressions_are_left_to_the_model(expression: str) -> None:
    assert resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("expression", "today", "expected"),
    [
        ("오늘", TODAY, date(2024, 1, 31)),
        ("내일", TODAY, date(2024, 2, 1)),
        ("내일은 비", TODAY, date(2024, 2, 1)),
        ("내일모레", TODAY, date(2024, 2, 2)),
        ("오늘 아침", TODAY, date(2024, 1, 31)),
        ("3일 전", TODAY, date(2024, 1, 28)),
        ("3일 전에 만났다", TODAY, date(2024, 1, 28)),
        ("3일후", TODAY, date(2024, 2, 3)),
        ("2주 뒤", TODAY, date(2024, 2, 14)),
        ("1개월 후", TODAY, date(2024, 2, 29)),
        ("1개월 후", date(2023, 1, 31), date(2023, 2, 28)),
        ("1개월 전", date(2024, 3, 31), date(2024, 2, 29)),
        ("1달 후", date(2024, 12, 31), date(2025, 1, 31)),
        ("다음 달 말", date(2024, 12, 15), date(2025, 1, 31)),
        ("지난 달 말", date(2024, 1, 15), date(2023, 12, 31)),
        ("다음 주 월요일", date(2024, 12, 30), date(2025, 1, 6)),
        ("어제", date(2024, 3, 1), date(2024, 2, 29)),
        ("2024-03-05", TODAY, date(2024, 3, 5)),
        ("2024년 3월 5일", TODAY, date(2024, 3, 5)),
        ("3월 5일", TODAY, date(2024, 3, 5)),
        ("3월 5일에", TODAY, date(2024, 3, 5)),
        ("3월 5일 오후 3시", TODAY, date(2024, 3, 5)),
        ("3월 5일 전화", TODAY, date(2024, 3, 5)),
        ("3/5", TODAY, date(2024, 3, 5)),
        ("3/5(화)", TODAY, date(2024, 3, 5)),
        ("12/25에", TODAY, date(2024, 12, 25)),
        ("1월 1일", date(2024, 12, 31), date(2024, 1, 1)),
    ],
)
def test_modelled_expressions_resolve(expression: str, today: date, expected: date) -> None:
    assert resolve(expression, today) == expected


@pytest.mark.parametrize(
    ("expression", "today"),
    [
        ("2월 30일", TODAY),
        ("2023-02-29", TODAY),
        ("다음 달 31일", TODAY),
        ("99999999999999999999일 후", TODAY),
        ("어제", date(1, 1, 1)),
        ("내일", date(9999, 12, 31)),
    ],
)
def test_impossible_dates_resolve_to_nothing(expression: str, today: date) -> None:
    assert resolve(expression, today) is None


def test_month_end_alone_is_the_last_day_of_this_month() -> None:
    assert resolve("월말", date(2026, 2, 3)) == date(2026, 2, 28)


@pytest.mark.parametrize(
    "expression",
    [
        "금요일",
        "금요일에 보자",
        "이번 금요일",
        "다음 금요일",
        "주말 아니고 토요일",
    ],
)
def test_a_weekday_without_its_week_is_left_to_the_model(expression: str) -> None:
    assert resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("이번 주 금요일", date(2024, 2, 2)),
        ("다음 주 금요일", date(2024, 2, 9)),
        ("다음주 금요일", date(2024, 2, 9)),
        ("담주 금요일", date(2024, 2, 9)),
        ("다다음 주 월요일", date(2024, 2, 12)),
        ("저번 주 금요일", date(2024, 1, 26)),
        ("지난주 월요일", date(2024, 1, 22)),
        ("다다음 달 말", date(2024, 3, 31)),
        ("저번 달 10일", date(2023, 12, 10)),
    ],
)
def test_a_weekday_in_a_named_week_resolves(expression: str, expected: date) -> None:
    assert resolve(expression, TODAY) == expected


def test_only_a_string_and_a_date_are_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/date.py: expression: must be a string"):
        resolve(None, TODAY)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/ko/date.py: today: must be a date"):
        resolve("내일", None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/ko/date.py: today: must be a date"):
        resolve("x", "2024-01-31")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/ko/date.py: today: must be a date"):
        resolve("3주 후", datetime(2024, 1, 31, 9))


@pytest.mark.parametrize(
    ("expression", "today", "expected"),
    [
        ("1년 후", TODAY, date(2025, 1, 31)),
        ("2년 전", TODAY, date(2022, 1, 31)),
        ("1년 후", date(2024, 2, 29), date(2025, 2, 28)),
        ("일 년 후", TODAY, date(2025, 1, 31)),
        ("한 달 후", TODAY, date(2024, 2, 29)),
        ("두 달 전", TODAY, date(2023, 11, 30)),
        ("한 해 뒤", TODAY, date(2025, 1, 31)),
        ("일주일 후", TODAY, date(2024, 2, 7)),
        ("2주일 뒤", TODAY, date(2024, 2, 14)),
        ("한 주 뒤", TODAY, date(2024, 2, 7)),
        ("이틀 후", TODAY, date(2024, 2, 2)),
        ("사흘 후", TODAY, date(2024, 2, 3)),
        ("보름 후", TODAY, date(2024, 2, 15)),
        ("하루 전", TODAY, date(2024, 1, 30)),
        ("삼일 후", TODAY, date(2024, 2, 3)),
        ("십일일 뒤", TODAY, date(2024, 2, 11)),
        ("반년 후", TODAY, date(2024, 7, 31)),
        ("이틀 후에 만나", TODAY, date(2024, 2, 2)),
        ("2026. 12. 25.", TODAY, date(2026, 12, 25)),
        ("2026. 12. 25", TODAY, date(2026, 12, 25)),
        ("2026.12.25.", TODAY, date(2026, 12, 25)),
    ],
)
def test_counted_words_years_and_spaced_dots_resolve(
    expression: str, today: date, expected: date
) -> None:
    assert resolve(expression, today) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "이 일 후에",
        "어제부터 이틀 후",
        "한 달 후부터",
        "이틀 후 사흘 뒤",
        "2026. 12.25",
        "하루 전날",
        "보름달",
        "0일 후 이틀 뒤",
    ],
)
def test_counted_words_that_are_ambiguous_are_left_to_the_model(expression: str) -> None:
    assert resolve(expression, TODAY) is None


def test_date_tables_are_read_only() -> None:
    from tystio.packs.ko import date as dates

    with pytest.raises(TypeError):
        dates.DAY_OFFSETS["오늘"] = 1  # type: ignore[index]


@pytest.mark.parametrize(
    "expression",
    [
        "약 3주 후",
        "대략 3주 후",
        "약3주 후",
        "3주쯤 후",
        "3주 정도 후",
        "3주 후 정도",
        "3주 후 쯤",
        "약 삼주 후",
        "대략 한 달 후",
        "얼추 보름 뒤",
        "내일 정도에",
    ],
)
def test_an_approximate_count_is_left_to_the_model(expression: str) -> None:
    assert resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("계약 3주 후", date(2024, 2, 21)),
        ("내일 약 3시", date(2024, 2, 1)),
    ],
)
def test_an_approximation_word_elsewhere_keeps_the_date(expression: str, expected: date) -> None:
    assert resolve(expression, TODAY) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "1년 2개월 후",
        "2년 3개월 10일 후",
        "1년 6개월 전",
        "2주 3일 뒤",
        "일 년 이 개월 후",
        "한 달 보름 후",
        "다음 다음 주 금요일",
        "다음 다음 달 5일",
        "12월 25일 전후",
    ],
)
def test_a_longer_expression_is_not_read_by_its_last_part(expression: str) -> None:
    assert resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2개월 후", date(2024, 3, 31)),
        ("계약 3주 후", date(2024, 2, 21)),
        ("다다음 주 금요일", date(2024, 2, 16)),
        ("다음 주 금요일", date(2024, 2, 9)),
        ("그 다음 달 5일", date(2024, 2, 5)),
    ],
)
def test_a_single_count_or_period_word_still_resolves(expression: str, expected: date) -> None:
    assert resolve(expression, TODAY) == expected


AUDIT_DAY = date(2026, 12, 11)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("지난해 3월 1일", date(2025, 3, 1)),
        ("지난 해의 3월 1일", date(2025, 3, 1)),
        ("작년에 3월 1일", date(2025, 3, 1)),
        ("작년 3월 1일", date(2025, 3, 1)),
        ("작년3월1일", date(2025, 3, 1)),
        ("작년엔  3월 1일", date(2025, 3, 1)),
        ("재작년 2월 29일", date(2024, 2, 29)),
        ("지지난해 12월 31일", date(2024, 12, 31)),
        ("올해 3월 1일", date(2026, 3, 1)),
        ("금년 3월 1일", date(2026, 3, 1)),
        ("올해부터 3월 1일", date(2026, 3, 1)),
        ("내년 3월 1일", date(2027, 3, 1)),
        ("명년의 3월 1일", date(2027, 3, 1)),
        ("다음 해 3월 1일", date(2027, 3, 1)),
        ("다음해에는 3월 1일", date(2027, 3, 1)),
        ("후년 3월 1일", date(2028, 3, 1)),
        ("내후년 3월 1일", date(2028, 3, 1)),
        ("다다음 해 3월 1일", date(2028, 3, 1)),
        ("작년 3월 1일 대비", date(2025, 3, 1)),
        ("작년 대비 올해 3월 1일", date(2026, 3, 1)),
    ],
)
def test_a_year_word_before_a_month_and_day_moves_the_year(expression: str, expected: date) -> None:
    assert resolve(expression, AUDIT_DAY) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "내년 2월 29일",
        "작년부터 3월 1일",
        "작년쯤 3월 1일",
        "작년 3월 1일쯤",
        "작년 3월 1일부터",
        "약 작년 3월 1일",
        "작년 3월 1일과 올해 3월 1일",
        "작년 3월 1일 오늘",
        "작년 3/5",
    ],
)
def test_a_year_word_that_does_not_name_one_date_is_left_to_the_model(expression: str) -> None:
    assert resolve(expression, AUDIT_DAY) is None


def test_a_lone_slashed_month_and_day_is_this_year() -> None:
    assert resolve("3/5", AUDIT_DAY) == date(2026, 3, 5)
