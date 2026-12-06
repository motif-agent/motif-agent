import pytest

from motif.agent.sdk import SdkError
from motif.agent.sdk.naming import (
    VERBS,
    decode_name,
    encode_name,
    join_name,
    require_part,
    require_verb,
    split_name,
)


def test_a_canonical_name_round_trips_through_its_wire_name() -> None:
    assert encode_name("ko.number.parse") == "ko_number_parse"
    assert decode_name("ko_number_parse") == "ko.number.parse"
    assert decode_name(encode_name("iso20022.message.validate")) == "iso20022.message.validate"


def test_a_name_splits_into_its_parts_and_joins_back() -> None:
    assert split_name("pii.mask") == ("pii", "mask")
    assert join_name("finance", "npv", "calculate") == "finance.npv.calculate"


@pytest.mark.parametrize(
    "name", ["ko.parse_number", "Ko.number", "ko..parse", "2fa.check", "ko.number.", ""]
)
def test_names_outside_the_grammar_are_refused(name: str) -> None:
    with pytest.raises(SdkError, match=r"^sdk/naming.py: name: "):
        split_name(name)


def test_a_wire_name_with_a_double_separator_is_refused() -> None:
    with pytest.raises(SdkError, match=r"^sdk/naming.py: name: ''"):
        decode_name("ko__number")


def test_a_part_names_what_it_was_given_for() -> None:
    with pytest.raises(SdkError, match=r"^sdk/naming.py: pack: 'my_pack'"):
        require_part("my_pack", "pack")


def test_only_approved_verbs_are_actions() -> None:
    assert require_verb("parse") == "parse"
    assert {"validate", "verify", "retrieve", "search", "fetch"} <= VERBS
    with pytest.raises(SdkError, match=r"^sdk/naming.py: action: 'calc' is not an approved verb"):
        require_verb("calc")


def test_empty_names_are_refused() -> None:
    with pytest.raises(SdkError, match=r"^sdk/naming.py: name: give at least one part"):
        join_name()
    with pytest.raises(SdkError, match=r"^sdk/naming.py: wire name: '' must be non-empty"):
        decode_name("")
    with pytest.raises(SdkError, match=r"^sdk/naming.py: name: None must be non-empty"):
        split_name(None)
