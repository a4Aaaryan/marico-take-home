import pytest

from app.speech_numbers import hindi_numbers
from app.voice import tts_text


@pytest.mark.parametrize('source,expected',[
    ('INR 176.00','एक सौ छिहत्तर रुपये'),
    ('INR 2640.50','दो हज़ार छः सौ चालीस रुपये और पचास पैसे'),
    ('₹0.05','शून्य रुपये और पाँच पैसे'),
    ('INR 1.5','एक रुपये और पचास पैसे'),
    ('रुपये 0.01','शून्य रुपये और एक पैसे'),
    ('500 मिलीलीटर','पाँच सौ मिलीलीटर'),
    ('1.05 लीटर','एक दशमलव शून्य पाँच लीटर'),
    ('P001','P001'),
    ('INR 1,000.00','INR 1,000.00'),
])
def test_exact_hindi_numbers_and_paise_are_never_rounded_or_truncated(source,expected):
    assert hindi_numbers(source)==expected


def test_hindi_tts_renders_complete_pack_quantity_unit_price_and_total():
    text=tts_text('Parachute Coconut Oil 500ml के 15 पैक, प्रति पैक INR 176.00, कुल INR 2640.00।','Hindi')
    for fact in ['पैराशूट नारियल तेल','पाँच सौ मिलीलीटर','पंद्रह पैक','एक सौ छिहत्तर रुपये','दो हज़ार छः सौ चालीस रुपये']:
        assert fact in text


def test_large_numeric_values_fail_instead_of_being_silently_truncated():
    with pytest.raises(ValueError):
        hindi_numbers('9999999999999 मिलीलीटर')
