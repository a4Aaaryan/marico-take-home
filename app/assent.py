"""Bounded, context-specific spoken assent. No sentiment or substring guessing."""
import re
import unicodedata


def canonical(text: str) -> str:
    text = unicodedata.normalize('NFKC', text).lower().strip().rstrip('.!।')
    text = text.replace(',', ' ').replace('हां', 'हाँ')
    text = text.replace('आर्डर', 'ऑर्डर').replace('अर्डर', 'ऑर्डर')
    return ' '.join(text.split())


def confirmation_assent(text: str) -> bool:
    return canonical(text) in {
        'yes','yes please','yes confirm','confirm','confirm order','haan','haan confirm',
        'हाँ','जी हाँ','confirm kar dijiye',
        'हाँ ऑर्डर पक्का कर दीजिए','जी हाँ ऑर्डर पक्का कर दीजिए',
    }


def identity_assent(text: str) -> bool:
    return confirmation_assent(text) or canonical(text) in {
        'yes this is me','yes speaking','yes this is my shop',
        'हाँ यह मेरी दुकान है','जी हाँ यह मेरी दुकान है',
        'हाँ मैं ही बोल रहा हूँ','जी हाँ मैं ही बोल रहा हूँ',
        'हाँ मैं ही बोल रही हूँ','जी हाँ मैं ही बोल रही हूँ',
    }


def preference_assent(text: str) -> bool:
    return canonical(text) in {'yes','yes please','yes remember that','yes save that preference',
                               'हाँ','जी हाँ','हाँ याद रखें','जी हाँ याद रखें','haan'}


def permission_assent(text: str) -> bool:
    value = canonical(text)
    return confirmation_assent(text) or value in {'yes we can talk','yes go ahead'} or bool(
        re.fullmatch(r'(?:जी )?हाँ आप बात कर सकत(?:े|ी) हैं?', value)
    )
