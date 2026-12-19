from decimal import Decimal

import pytest

from tystio.packs.zh import number


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("三亿五千万", "350000000"),
        ("叁亿伍仟万", "350000000"),
        ("參億伍仟萬", "350000000"),
        ("3.5亿", "350000000"),
        ("3亿5千万", "350000000"),
        ("1,500万", "15000000"),
        ("１２３", "123"),
        ("一千零五", "1005"),
        ("一千零十", "1010"),
        ("一千零一十", "1010"),
        ("一千零五十", "1050"),
        ("五千零八十万", "50800000"),
        ("一万零五", "10005"),
        ("三万五", "35000"),
        ("一千五", "1500"),
        ("一百五", "150"),
        ("一百十", "110"),
        ("十", "10"),
        ("十五", "15"),
        ("二十五", "25"),
        ("两千", "2000"),
        ("三万25", "30025"),
        ("壹佰万", "1000000"),
        ("萬", "10000"),
        ("三万亿", "3000000000000"),
        ("一亿五千万", "150000000"),
        ("零", "0"),
        ("负五", "-5"),
        ("-12", "-12"),
        ("三点一四", "3.14"),
        ("零点五", "0.5"),
        ("三點五", "3.5"),
        ("三点五亿", "350000000"),
        ("1.5万亿", "1500000000000"),
        ("两点零五万", "20500"),
        ("负零点五", "-0.5"),
        ("二〇二四", "2024"),
        ("一〇〇", "100"),
    ],
)
def test_a_chinese_number_is_read_exactly(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (reading.value, str(reading.value), reading.exact) == (Decimal(value), value, True)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("约3亿", "300000000"),
        ("大约三百", "300"),
        ("3亿多", "300000000"),
        ("三十余", "30"),
        ("100万左右", "1000000"),
        ("1000多万", "10000000"),
        ("三百多万", "3000000"),
        ("三百余万", "3000000"),
        ("五十餘億", "5000000000"),
        ("近300", "300"),
        ("约有3000", "3000"),
        ("约为3000", "3000"),
        ("约合700亿", "70000000000"),
    ],
)
def test_words_of_approximation_make_a_reading_inexact(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (str(reading.value), reading.exact) == (value, False)


@pytest.mark.parametrize("text", ["约3亿", "大约三百", "3亿多", "三十余", "100万左右"])
def test_approximation_words_also_mark_an_inexact_reading(text: str) -> None:
    assert number.parse(text).exact is False


def test_the_reading_keeps_its_span() -> None:
    reading = number.parse(" 三亿 ")
    assert (reading.text, reading.start, reading.end) == ("三亿", 1, 3)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("一一", "has two numbers in a row"),
        ("五零", "has two numbers in a row"),
        ("千百", "misplaces 百"),
        ("零十", "misplaces 十"),
        ("百千", "misplaces 千"),
        ("三月", "is not a Chinese number"),
        ("三亿 五", "is not a Chinese number"),
        ("", "is not a Chinese number"),
        ("三点", "is not a Chinese number"),
        ("三点十", "is not a Chinese number"),
        ("点五", "is not a Chinese number"),
        ("三万点五万", "misplaces 万"),
        ("三点五亿万", "misplaces 万"),
        ("一二三", "has two numbers in a row"),
        ("二〇二四万", "two numbers in a row"),
        ("多万", "is not a Chinese number"),
        ("三多多万", "is not a Chinese number"),
    ],
)
def test_text_that_is_not_one_number_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/number.py: text: .*{message}"):
        number.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.parse(3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.extract(None)  # type: ignore[arg-type]


def found(text: str) -> list[tuple[str, str, bool]]:
    return [(item.text, str(item.value), item.exact) for item in number.extract(text)]


def test_numbers_are_found_in_running_text_with_their_positions() -> None:
    text = "保证金3亿5千万元，月租150万元"
    readings = number.extract(text)
    assert [(item.text, str(item.value)) for item in readings] == [
        ("3亿5千万", "350000000"),
        ("150万", "1500000"),
    ]
    assert all(text[item.start : item.end] == item.text for item in readings)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("一个人", [("一", "1", True)]),
        ("三个月", [("三", "3", True)]),
        ("三百元", [("三百", "300", True)]),
        ("约100万左右", [("100万", "1000000", False)]),
        ("１２３元", [("１２３", "123", True)]),
        ("房价3亿一", [("3亿", "300000000", True)]),
    ],
)
def test_numbers_before_measure_words_are_found(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text", ["我们一起去", "统一", "万一下雨", "千万不要", "一一对应", "千百个"]
)
def test_words_that_only_look_like_numbers_are_not_found(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("三千元左右", [("三千", "3000", False)]),
        ("3000 元左右", [("3000", "3000", False)]),
        ("3000美元上下", [("3000", "3000", False)]),
        ("5年多", [("5", "5", False)]),
        ("这3个多少钱", [("3", "3", True)]),
        ("三千元", [("三千", "3000", True)]),
        ("三千元，左右两边", [("三千", "3000", True)]),
    ],
)
def test_an_approximation_word_after_the_measure_word_makes_it_inexact(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("五万三万", "repeats 万"),
        ("五万三亿", "misplaces 亿"),
        ("一万亿五千万三亿", "misplaces 亿"),
    ],
)
def test_a_big_unit_repeated_or_out_of_order_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        number.parse(text)


def test_wan_yi_multiplies_only_right_after_the_first_unit() -> None:
    assert number.parse("五万亿").value == Decimal("5000000000000")
    assert number.parse("一万亿五千万").value == Decimal("1000050000000")


@pytest.mark.parametrize(
    ("text", "exact"), [("预约三个", True), ("合约5个", True), ("约三个", False)]
)
def test_agreements_ending_in_yue_are_not_approximation(text: str, exact: bool) -> None:
    [found] = number.extract(text)
    assert found.exact is exact


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("一千多万元", [("一千多万", "10000000", False)]),
        ("300多万人", [("300多万", "3000000", False)]),
        ("两百多万人", [("两百多万", "2000000", False)]),
        ("三十多岁", [("三十", "30", False)]),
        ("五十余人", [("五十", "50", False)]),
        ("一百多个", [("一百", "100", False)]),
        ("三百餘人", [("三百", "300", False)]),
        ("零点五个百分点", [("零点五", "0.5", True)]),
        ("增长三点五个百分点", [("三点五", "3.5", True)]),
        ("下午三点钟", []),
        ("三点五十分", []),
        ("二〇二四年", [("二〇二四", "2024", True)]),
        ("一九九八年", [("一九九八", "1998", True)]),
        ("一九九八", []),
        ("一二三个", []),
        ("近300人", [("300", "300", False)]),
        ("最近3天", [("3", "3", True)]),
        ("约有3000人", [("3000", "3000", False)]),
        ("约为3000人", [("3000", "3000", False)]),
        ("约合人民币700亿元", [("700亿", "70000000000", False)]),
        ("下降-5%", [("-5", "-5", True)]),
        ("-5%", [("-5", "-5", True)]),
        ("负5个", [("负5", "-5", True)]),
        ("1-5个", [("1", "1", True), ("5", "5", True)]),
    ],
)
def test_more_numbers_are_found_in_running_text(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("第3条规定罚款5万元", [("5万", "50000")]),
        ("第 3条", []),
        ("第三条", []),
        ("第  3条和2个", [("3", "3"), ("2", "2")]),
    ],
)
def test_a_number_right_after_di_is_an_ordinal_and_not_found(
    text: str, expected: list[tuple[str, str]]
) -> None:
    assert [(item.text, str(item.value)) for item in number.extract(text)] == expected


def test_full_width_digits_are_read_and_other_scripts_are_refused() -> None:
    assert number.parse("３亿").value == Decimal("300000000")
    with pytest.raises(
        ValueError, match=r"^packs/zh/number.py: text: '٣亿' is not a Chinese number$"
    ):
        number.parse("٣亿")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0万", "0"),
        ("零万", "0"),
        ("〇亿", "0"),
        ("一亿零万", "100000000"),
        ("万", "10000"),
        ("万亿", "1000000000000"),
    ],
)
def test_a_zero_count_before_a_unit_is_zero_and_a_bare_unit_is_one(
    text: str, expected: str
) -> None:
    assert str(number.parse(text).value) == expected
    assert [str(item.value) for item in number.extract(f"{text}元")] == [expected]


@pytest.mark.parametrize(
    ("text", "message"),
    [("亿万", "misplaces 万"), ("一亿万", "misplaces 万"), ("一万亿亿", "misplaces 亿")],
)
def test_a_smaller_unit_without_a_count_after_a_larger_one_is_refused(
    text: str, message: str
) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/number.py: text: .*{message}"):
        number.parse(text)
    assert number.extract(f"{text}元") == ()


@pytest.mark.parametrize(
    "text",
    [
        "缔约3个国家",
        "締約3個國家",
        "相约3人",
        "签约3名",
        "预约3位",
        "违约3次",
        "履约3次",
        "解约3名",
        "公约3条",
        "条约3条",
        "契约3份",
        "节约3元",
        "制约3个",
        "隐约3个",
        "纽约3名",
        "约定3天",
        "约束3人",
    ],
)
def test_words_with_yue_that_do_not_mean_about_keep_a_number_exact(text: str) -> None:
    [reading] = number.extract(text)
    assert (reading.text, reading.exact) == ("3", True)


@pytest.mark.parametrize("text", ["约3人", "大约3人", "持续约3小时", "相约约3人"])
def test_yue_meaning_about_still_makes_a_number_inexact(text: str) -> None:
    [reading] = number.extract(text)
    assert (reading.text, reading.exact) == ("3", False)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1万5000", "15000"),
        ("1万9999", "19999"),
        ("3亿2000万", "320000000"),
        ("1千500", "1500"),
        ("2万3千", "23000"),
        ("1万零500", "10500"),
        ("1.5万500", "15500"),
        ("1.5万亿", "1500000000000"),
        ("3万亿5000亿", "3500000000000"),
    ],
)
def test_digits_after_a_unit_fill_the_places_below_it(text: str, value: str) -> None:
    assert str(number.parse(text).value) == value


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("1千1500", "has 1500 where only a number below 1000 fits"),
        ("1万20000", "has 20000 where only a number below 10000 fits"),
        ("1万零20000", "has 20000 where only a number below 10000 fits"),
        ("十12", "has 12 where only a number below 10 fits"),
        ("1万15千", "has 15000 where only a number below 10000 fits"),
        ("1亿20000万", "has 200000000 where only a number below 100000000 fits"),
        ("1.5万5千", "has 5000 where only a number below 1000 fits"),
        ("1.5千五", "has 500 where only a number below 100 fits"),
        ("12.5亿3000万", "has 30000000 where only a number below 10000000 fits"),
    ],
)
def test_digits_too_large_for_the_place_after_a_unit_are_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/number.py: text: .*{message}$"):
        number.parse(text)


@pytest.mark.parametrize("text", ["1万20000元", "价格1千1500元", "1.5万5千元", "十12个"])
def test_extract_skips_a_number_too_large_for_its_place(text: str) -> None:
    assert number.extract(text) == ()


def test_extract_keeps_a_number_that_fits_after_its_unit() -> None:
    assert found("价格1万5000元") == [("1万5000", "15000", True)]


@pytest.mark.parametrize(
    "text",
    ["几百人参加", "几千万元的损失", "数十万元", "上百人", "上万人", "数百人", "几万人", "十几人"],
)
def test_a_vague_count_such_as_jibai_is_not_read_as_a_number(text: str) -> None:
    assert number.extract(text) == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [("数据显示三百人", [("三百", "300", True)]), ("加上十个", [("十", "10", True)])],
)
def test_a_count_near_the_hanzi_for_several_is_still_read(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("加上百元", "100"),
        ("马上千人报名", "1000"),
        ("总数百个", "100"),
        ("以上千元", "1000"),
        ("函数十个", "10"),
    ],
)
def test_extract_reads_a_count_after_a_word_ending_in_shu_or_shang(text: str, value: str) -> None:
    assert [(str(item.value), item.exact) for item in number.extract(text)] == [(value, True)]


@pytest.mark.parametrize("text", ["有上百人", "成千上万人", "约数百人"])
def test_extract_skips_a_vague_count_after_a_hedge(text: str) -> None:
    assert [item for item in number.extract(text) if item.value >= 100] == []
