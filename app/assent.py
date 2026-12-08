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


def _identity_name(text: str) -> str:
    words=re.findall(r'[^\W_]+',canonical(text),flags=re.UNICODE)
    # Observed name-only ASR variants; never used for SKUs, quantities or IDs.
    aliases={'mahalakshmi':'mahalaxmi','mahalaxmi':'mahalaxmi','malikshmi':'mahalaxmi'}
    words=[aliases.get(word,word) for word in words]
    if words and words[-1]=='market': words[-1]='mart'
    return ' '.join(words)


def identity_assent(text: str,*,retailer_name: str | None=None) -> bool:
    value=canonical(text).replace('’',"'")
    if confirmation_assent(text) or value in {
        'yes this is me','yes speaking','yes this is my shop',
        'yes i am','yes i am speaking','yes speaking here','speaking',
        "yes that's me",'yes that is me','yes that is correct',
        'yes you are','yes you have the right number','yes this is the owner',
        'yes i am the owner','yes i am the retailer','yes i confirm my identity',
        'हाँ यह मेरी दुकान है','जी हाँ यह मेरी दुकान है',
        'हाँ मैं ही बोल रहा हूँ','जी हाँ मैं ही बोल रहा हूँ',
        'हाँ मैं ही बोल रही हूँ','जी हाँ मैं ही बोल रही हूँ',
        'हाँ बोलिए','जी बोलिए',
    }: return True
    # A named confirmation must refer to the server-bound shop. Arbitrary names,
    # extra clauses, negation and conditional requests do not verify identity.
    if not retailer_name or '?' in value: return False
    match=re.fullmatch(r"(?:yes )?(?:(?:i am|i'm) (?:speaking|calling) (?:from|at|for)|this is|you are speaking (?:with|to)) (.+)",value)
    if not match:
        match=re.fullmatch(r'(?:जी )?हाँ मैं (.+) से बोल (?:रहा|रही) हूँ',value)
    return bool(match and _identity_name(match[1])==_identity_name(retailer_name))


def preference_assent(text: str) -> bool:
    return canonical(text) in {'yes','yes please','yes remember that','yes save that preference',
                               'हाँ','जी हाँ','हाँ याद रखें','जी हाँ याद रखें','haan'}


def permission_assent(text: str) -> bool:
    value = canonical(text)
    return confirmation_assent(text) or value in {
        'yes we can talk','yes go ahead','yes you can continue','yes you can talk',
        'yes we can start',"yes let's talk",'sure go ahead','sure we can talk',
    } or bool(
        re.fullmatch(r'(?:जी )?हाँ आप बात कर सकत(?:े|ी) हैं?', value)
    )
