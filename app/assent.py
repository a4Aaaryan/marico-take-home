"""Bounded, context-specific spoken assent. No sentiment or substring guessing."""
import re
import unicodedata
from difflib import SequenceMatcher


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
    words=re.findall(r'[\w\u0900-\u097f]+',canonical(text),flags=re.UNICODE)
    # Observed name-only ASR variants; never used for SKUs, quantities or IDs.
    aliases={'mahalakshmi':'mahalaxmi','mahalaxmi':'mahalaxmi','malikshmi':'mahalaxmi'}
    words=[aliases.get(word,word) for word in words]
    if words and words[-1]=='market': words[-1]='mart'
    # Business suffix inflection is not a different account name.
    suffixes={'provision':'provisions','trader':'traders','store':'stores',
              'enterprise':'enterprises','agency':'agencies',
              'प्रोविजन':'provisions','प्रोविज़न':'provisions','प्रोविजन्स':'provisions',
              'स्टोर':'stores','स्टोर्स':'stores','मार्ट':'mart','मार्केट':'mart',
              'ट्रेडर्स':'traders','एजेंसी':'agencies'}
    if words: words[-1]=suffixes.get(words[-1],words[-1])
    return ' '.join(words)


def _identity_text(text: str) -> str:
    value=canonical(text).replace('’',"'")
    value=re.sub(r'^(?:hello|hi|hey|namaste|नमस्ते)[.!।]?\s+', '',value)
    for source,target in {"i'm":'i am',"we're":'we are',"you're":'you are',"that's":'that is'}.items():
        value=re.sub(r'\b'+re.escape(source)+r'\b',target,value)
    return value


def identity_claim_name(text: str) -> str | None:
    value=_identity_text(text)
    if '?' in value: return None
    affirmation=r'(?:(?:yes(?: absolutely| of course| certainly)?|yeah|yep|sure|certainly) )?'
    self_reference=r'(?:(?:i am|we are) (?:(?:speaking|calling|talking) )?(?:from|at|for)|(?:i am|we are) (?:the )?(?:owner|owners|manager|proprietor|retailer) (?:of|at|from)|this is|you are (?:speaking|talking) (?:with|to))'
    match=re.fullmatch(affirmation+self_reference+r' (.+?)(?: speaking| here)?',value)
    if not match: match=re.fullmatch(affirmation+r'(.+?) (?:speaking|here)',value)
    if not match: match=re.fullmatch(r'(?:जी )?हाँ मैं (.+) से बोल (?:रहा|रही) हूँ',value)
    return match[1] if match else None


def _shop_parts(name: str) -> tuple[str,tuple[str,...]]:
    words=_identity_name(name).split()
    business={'general','kirana','super','daily','needs','provisions','stores','traders','mart','agencies','enterprises'}
    split=next((i for i,word in enumerate(words) if word in business),len(words))
    return ''.join(words[:split]),tuple(words[split:])


def _phonetic_text(name: str) -> str:
    value=''.join(c for c in unicodedata.normalize('NFKD',name) if not unicodedata.combining(c))
    # General transliteration conventions, not retailer-specific ASR aliases.
    value=re.sub(r'^(?:shree|shri|sree)', 'sri',value)
    value=value.replace('x','ksh').replace('ph','f').replace('sh','s').replace('ch','c')
    value=re.sub(r'g(?=[eiy])','j',value)
    value=re.sub(r'([a-z])\1+',r'\1',value)
    return value


def _sound_key(name: str) -> str:
    consonants=dict(zip('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह',
                        ['k','k','g','g','n','c','c','j','j','n','t','t','d','d','n','t','t','d','d','n','p','f','b','b','m','y','r','l','v','s','s','s','h']))
    value=''.join(consonants.get(c,c) for c in name)
    value=_phonetic_text(value).replace('w','v')
    value=re.sub(r'[aeiouy\u0900-\u097f]','',value)
    return re.sub(r'(.)\1+',r'\1',value)


def identity_name_match(heard: str | None,expected: str,known_names=()) -> str:
    """Heuristic name evidence only: exact, phonetic, candidate, conflict or none.

    Weak matches require a fresh explicit confirmation. Never resolve account
    authority, SKUs or quantities from a sound key or similarity score.
    """
    if not heard: return 'none'
    normalized=_identity_name(heard); own=_identity_name(expected)
    if normalized==own: return 'exact'
    others={_identity_name(name) for name in known_names}-{own}
    if normalized in others: return 'conflict'
    core,kind=_shop_parts(heard); expected_core,expected_kind=_shop_parts(expected)
    if kind!=expected_kind or any(c.isdigit() for c in core+expected_core): return 'none'
    key=_sound_key(core)
    if len(key)<3 or key!=_sound_key(expected_core): return 'none'
    if any(_shop_parts(name)[1]==kind and _sound_key(_shop_parts(name)[0])==key for name in others):
        return 'candidate'
    # This threshold is a conservative prototype assumption, not a calibrated
    # probability. Consonant evidence and the business suffix must also agree.
    similarity=SequenceMatcher(None,_phonetic_text(core),_phonetic_text(expected_core)).ratio()
    return 'phonetic' if similarity>=.72 else 'candidate'


def identity_assent(text: str,*,retailer_name: str | None=None,known_names=()) -> bool:
    value=_identity_text(text)
    if confirmation_assent(value) or value in {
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
    return identity_name_match(identity_claim_name(text),retailer_name,known_names) in {'exact','phonetic'}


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
