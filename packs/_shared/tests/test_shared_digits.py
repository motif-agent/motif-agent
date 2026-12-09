import importlib
from pathlib import Path

PACK = Path(__file__).parents[2].name
digits = importlib.import_module(f"motif.packs.{PACK}._shared.digits")


def test_full_width_digits_fold_to_ascii_and_others_stay() -> None:
    assert digits.ascii_digits("３억 ０１０-１２３４") == "3억 010-1234"
    assert digits.ascii_digits("٣ ३ ① ㅋ") == "٣ ३ ① ㅋ"
    assert len(digits.ascii_digits("１２３")) == len("１２３")
