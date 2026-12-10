"""只合并可证明等价的同单位表达，防止比较键引入新的电气事实。"""

import pytest

from datasheet_agent.agent.compare_key import comparison_key
from datasheet_agent.agent.review_models import Item
from datasheet_agent.agent.review_synthesis import can_merge


@pytest.mark.parametrize(
    "a,b",
    [
        ("3.3 V", "3.30V"),
        ("３．３Ｖ", "3.3 V"),
        ("0.001 A", "1e-3 A"),
        ("-40°C to +125°C", "-40 ℃ ~ 125.0 ℃"),
        ("-40--20°C", "−40°C to −20°C"),
        ("+/- 1%", "±1.0 %"),
        ("10 µA", "10.00μA"),
        ("TA = 25 ℃", "TA=25.0°C"),
    ],
)
def test_explicit_same_unit_values_have_equal_keys(a, b):
    assert comparison_key(a) == comparison_key(b)


@pytest.mark.parametrize(
    "a,b",
    [
        ("1000 mV", "1 V"),
        ("1000 mA", "1 A"),
        ("1 mHz", "1 MHz"),
        ("-40°C to125°C", "40°C to125°C"),
        ("1 2 V", "12V"),
        ("±1%", "1%"),
        ("10⁻³ A", "10-3A"),
        ("Typ 3.3V", "Max 3.3V"),
        ("VDD=Typ 3.3 V", "VDD=Max 3.3 V"),
        ("<3.3 V", "<=3.3V"),
        ("0.12345678901234567890123456781 V", "0.12345678901234567890123456782 V"),
    ],
)
def test_different_quantities_or_ambiguous_text_never_collapse(a, b):
    assert comparison_key(a) != comparison_key(b)


def test_merge_preserves_raw_display_and_qualifiers_conditions():
    a = Item(
        id="a",
        target="A",
        document_ids=["a"],
        question="典型电压",
        status="supported",
        fact="Typ 3.3 V",
        conditions=["TA=25 ℃"],
    )
    b = a.model_copy(
        update={
            "id": "b",
            "target": "B",
            "document_ids": ["b"],
            "fact": "3.30V",
            "conditions": ["TA = 25.0°C"],
        }
    )
    assert can_merge([a, b])
    assert a.fact == "Typ 3.3 V" and b.fact == "3.30V"
    assert not can_merge([a, b.model_copy(update={"fact": "Max 3.3V"})])
    assert not can_merge([a, b.model_copy(update={"conditions": []})])
