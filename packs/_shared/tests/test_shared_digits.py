from tystio.packs._shared import digits


def test_full_width_digits_fold_to_ascii_and_others_stay() -> None:
    assert digits.ascii_digits("３억 ０１０-１２３４") == "3억 010-1234"
    assert digits.ascii_digits("٣ ३ ① ㅋ") == "٣ ३ ① ㅋ"
    assert len(digits.ascii_digits("１２３")) == len("１２３")
