"""Deterministic Hindi pronunciation of exact numbers; never float arithmetic."""
import re

from indic_numtowords import num2words


def words(value: str) -> str:
    if len(value) > 12:
        raise ValueError('Spoken numeric value exceeds the supported range')
    return num2words(int(value), lang='hi')


def hindi_numbers(text: str) -> str:
    def money(match):
        whole, fraction = match.group(1), match.group(2)
        result = words(whole)+' रुपये'
        paise = int((fraction or '0').ljust(2, '0'))
        if paise:
            result += ' और '+words(str(paise))+' पैसे'
        return result

    # Do not partially consume a grouped or over-precision amount.
    text = re.sub(r'(?:\bINR\s+|₹\s*|रुपये\s+)(\d+)(?:\.(\d{1,2}))?(?!\w|[.,]\d)', money, text)

    def number(match):
        whole, fraction = match.group(1), match.group(2)
        result = words(whole)
        if fraction:
            result += ' दशमलव '+' '.join(words(digit) for digit in fraction)
        return result

    # Leave source IDs and grouped numbers intact; avoid truncating decimals.
    return re.sub(r'(?<![\w.,])(\d+)(?:\.(\d+))?(?!\w|[.,]\d)', number, text)
