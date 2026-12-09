"""Bind optional model hints to current input without interpreting user intent.

Unicode token alignment tolerates formatting and existing catalogue/unit aliases.
It never uses edit distance for numbers, products or permission. The actual turn
is retained separately by the controller; hints cannot select an older input.
"""
import unicodedata

from app.catalogue import NUMBER_WORDS, normalise


def tokens(text):
    value = normalise(text)
    result, current = [], ''
    for index, char in enumerate(value):
        word = unicodedata.category(char)[0] in {'L', 'M', 'N'}
        numeric_separator = char in './,⁄' and ((current and current[-1].isdigit()) or (char == '.' and current in {'', '-'})) and index + 1 < len(value) and value[index + 1].isdigit()
        negative = (char == '−' or unicodedata.category(char) == 'Pd') and not current and index + 1 < len(value) and value[index + 1].isdigit()
        if word or numeric_separator or negative:
            # ASR may omit the space in "10packs". Keep identifiers like P001.
            if current and current[-1].isdigit() and char.isalpha() and current.lstrip('-').replace('.', '').isdigit():
                result.append(current)
                current = ''
            current += char
        elif current:
            result.append(current)
            current = ''
    if current:
        result.append(current)
    return result


def aligned_excerpt(text, hint):
    """Return a uniquely aligned, canonical CURRENT-input excerpt, or None."""
    source, hint_tokens = tokens(text), tokens(hint)
    key = lambda values: [str(NUMBER_WORDS.get(token, token)) for token in values]
    compared, wanted = key(source), key(hint_tokens)
    if not wanted or len(wanted) > len(source):
        return None
    matches = [index for index in range(len(source) - len(wanted) + 1)
               if compared[index:index + len(wanted)] == wanted]
    return ' '.join(source[matches[0]:matches[0] + len(wanted)]) if len(matches) == 1 else None
