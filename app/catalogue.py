"""Bounded product/quantity normalization. Ambiguity is preserved for clarification."""
import re
import unicodedata
from app.catalogue_languages import ALIASES as REGIONAL_ALIASES

ALIASES = {
    'पैराशूट':'parachute','पैराशुट':'parachute','सफोला':'saffola','सैफोला':'saffola',
    'पेरा शुट':'parachute','पेरा शूट':'parachute','पैरा शूट':'parachute','पेराशुट':'parachute',
    'लिवोन':'livon','निहार':'nihar','सेट वेट':'set wet',
    'नारियल तेल':'coconut oil','गोल्ड':'gold','ओट्स':'oats',
    'मिलीलीटर':'ml','मिली लिटर':'ml','मिली लीटर':'ml','मि.ली.':'ml','लीटर':'litre','किलो':'kg','ग्राम':'g',
}
NUMBER_WORDS = {
    'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,
    'ten':10,'eleven':11,'twelve':12,'thirteen':13,'fourteen':14,'fifteen':15,
    'sixteen':16,'seventeen':17,'eighteen':18,'nineteen':19,'twenty':20,
    'एक':1,'दो':2,'तीन':3,'चार':4,'पांच':5,'पाँच':5,'छह':6,'सात':7,'आठ':8,'नौ':9,
    'दस':10,'ग्यारह':11,'बारह':12,'तेरह':13,'चौदह':14,'पंद्रह':15,'पन्द्रह':15,
    'सोलह':16,'सत्रह':17,'अठारह':18,'उन्नीस':19,'बीस':20,
    'चौबीस':24,'पच्चीस':25,'तीस':30,'चालीस':40,'पचास':50,'साठ':60,'सत्तर':70,'अस्सी':80,'नब्बे':90,
    'ek':1,'teen':3,'char':4,'chaar':4,'panch':5,'paanch':5,'chhe':6,'saat':7,'aath':8,'nau':9,
    'das':10,'gyarah':11,'barah':12,'terah':13,'chaudah':14,'pandrah':15,'pandra':15,
    'solah':16,'satrah':17,'atharah':18,'unnis':19,'bees':20,'pachis':25,'pachchis':25,
    'tees':30,'chalis':40,'chaalis':40,'pachas':50,'pachaas':50,
}


def normalise(text: str) -> str:
    text=unicodedata.normalize('NFKC',text).lower()
    text=''.join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    for source,target in sorted({**ALIASES,**REGIONAL_ALIASES}.items(),key=lambda item:-len(item[0])):
        text=text.replace(unicodedata.normalize('NFKC',source),' '+target+' ')
    text=re.sub(r'\b(?:millilitres?|milliliters?)\b','ml',text)
    text=re.sub(r'\b(?:liters?|litres?)\b','litre',text)
    text=re.sub(r'\b(?:grams?)\b','g',text)
    text=re.sub(r'\b(?:kilograms?)\b','kg',text)
    text=re.sub(r'(\d)\s*l\b',r'\1 litre',text)
    # ASR may punctuate a pack as "500, मिलीलीटर". Do not erase
    # numeric grouping commas ("1,000") or reinterpret decimal quantities.
    text=re.sub(r'(\d)\s*,\s*(ml|kg|litre|g)\b',r'\1 \2',text)
    text=re.sub(r'(\d)\s*[-]?\s*(ml|kg|litre|g)\b',r'\1 \2',text)
    return ' '.join(text.split())


def packs(text: str) -> list[tuple[int,str]]:
    return [(int(n)*1000,'g') if u=='kg' else (int(n),u) for n,u in re.findall(r'\b(\d+)\s*(ml|litre|kg|g)\b',normalise(text))]


def resolve_products(hint: str, products: list[dict]) -> list[dict]:
    hint=normalise(hint)
    ids=re.findall(r'\bp\d{3}\b',hint)
    if ids:
        return [p for p in products if p['sku_id'].lower() in ids] if len(set(ids))==1 else []
    candidates=products
    known_brands=['parachute','saffola','livon','nihar','set wet']
    brands=[b for b in known_brands if b in hint]
    if len(brands)>1:
        return []
    if brands:
        candidates=[p for p in candidates if normalise(p['brand'])==brands[0]]
    variants=['coconut','jasmine','aloe','hair cream','gold','active','masala','oats','serum','hair gel','deodorant','honey','peanut butter']
    mentioned=[v for v in variants if v in hint]
    for variant in mentioned:
        candidates=[p for p in candidates if variant in normalise(p['name'])]
    if 'oats' in mentioned and 'masala' not in mentioned:
        candidates=[p for p in candidates if 'masala' not in normalise(p['name'])]
    requested=packs(hint)
    if requested:
        if len(set(requested))!=1:
            return []
        candidates=[p for p in candidates if packs(p['pack_size'])==requested]
    if not brands and not mentioned and not requested:
        return []
    return candidates


def search_products(queries,products):
    """Read-only unions; exact mutation resolution above remains restrictive."""
    found,unresolved={},[]
    for query in queries or ['']:
        n=normalise(query)
        sizes=set(packs(query))
        # Remove only read-query pack constraints; reapply them as a union.
        base=re.sub(r'\b\d+\s*(?:ml|litre|kg|g)\b','',n)
        brands=[brand for brand in ('parachute','saffola','livon','nihar','set wet') if brand in n]
        ids=re.findall(r'\bp\d{3}\b',n)
        if ids:
            matches=[p for p in products if p['sku_id'].lower() in ids]
        elif len(brands)>1:
            matches=[p for p in products if normalise(p['brand']) in brands]
            if sizes: matches=[p for p in matches if any(size in sizes for size in packs(p['pack_size']))]
        else:
            matches=resolve_products(base,products) if base.strip() else products
            if not matches and not n: matches=products
            if not matches and not brands and not sizes:
                words=set(re.findall(r'\w+',n))
                matches=[p for p in products if words & set(re.findall(r'\w+',normalise(p.get('category',''))))]
            base_matches=matches
            if sizes: matches=[p for p in matches if any(size in sizes for size in packs(p['pack_size']))]
        candidates=matches
        if not matches:
            candidates=(base_matches if len(brands)<=1 and not ids else []) or [p for p in products if normalise(p['brand']) in brands][:6]
            unresolved.append({'query':query,'reason':'no_catalogue_match','catalogue_candidates':candidates})
        found.update((p['sku_id'],p) for p in matches)
    return list(found.values()),unresolved


def quantity_and_unit(text: str) -> tuple[int | None,str,str]:
    """Return quantity, unit, and product hint with quantity-volume removed.

    Two quantities, fractions, vague amounts and unsupported forms require a
    clarification. Pack-size numbers are never mistaken for piece quantities.
    """
    text=normalise(text)
    # In these Hindi imperative phrases, 'दो' means 'please give', not 2.
    text=text.replace('भेज दो','भेज').replace('दे दो','दे').replace('कर दो','कर')
    text=re.sub(r'\b(?:bhej|de|kar)\s+do\b',lambda m:m[0].rsplit(' ',1)[0],text)
    text=re.sub(r'\b(?:botal(?:en|ein|on)?|botlein)\b','bottles',text)
    text=re.sub(r'\bpackets?\b','packs',text)
    # Roman "do" can be English or Hindi. Only a following count unit makes it 2.
    text=re.sub(r'\bdo\s+(?=packs?\b|bottles?\b|pieces?\b|units?\b|पीस|पैक|बोतल)', '2 ', text)
    if re.search(r'\b(few|some|several|couple|more than last|thoda|kuch)\b|कुछ|थोड़ा|पिछली बार से',text):
        return None,'sellable_unit',text
    if re.search(r'(?<!\w)-\s*\d|\d+\s*[./]\s*\d+',text):
        return None,'sellable_unit',text
    tens={'twenty':20,'thirty':30,'forty':40,'fifty':50,'sixty':60,'seventy':70,'eighty':80,'ninety':90}
    ones={word:NUMBER_WORDS[word] for word in ('one','two','three','four','five','six','seven','eight','nine')}
    text=re.sub(r'\b('+'|'.join(tens)+r')(?:[- ]+('+'|'.join(ones)+r'))?\b',
                lambda m:str(tens[m[1]]+ones.get(m[2],0)),text)
    for word,n in NUMBER_WORDS.items():
        # Include Devanagari combining marks, but allow sentence punctuation.
        # The end of "भेज़्दो" cannot become quantity 2; "दस।" still means 10.
        word_char = r'[\w\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963]'
        text=re.sub(r'(?<!'+word_char+r')'+re.escape(word)+r'(?!'+word_char+r')',str(n),text)
    text=re.sub(r'\b(\d+)\s+(?:hundred|सौ)(?!\w)',lambda m:str(int(m[1])*100),text)
    text=re.sub(r'\bhalf a dozen\b','6',text)
    text=re.sub(r'\b(\d+)\s+dozen\b',lambda m:str(int(m[1])*12),text)
    text=re.sub(r'\ba dozen\b|\bdozen\b','12',text)
    unit='boxes' if re.search(r'\b(box(?:es)?|cartons?|cases?|crates?|peti)\b|कार्टन|डिब्बे|बॉक्स|पेटी',text) else 'sellable_unit'
    count_unit=bool(re.search(r'\b(pieces?|units?|packs?|bottles?|sachets?|boxes|cartons?|cases?|crates?)\b|पीस|पैक|बोतल|इकाई|इकाइ|सैशे',text))
    volumes=list(re.finditer(r'\b(\d+)\s*litre\b',text))
    if len(volumes)==1 and not count_unit:
        m=volumes[0]
        return int(m[1]),'litre',(text[:m.start()]+text[m.end():]).strip()
    stripped=re.sub(r'\bp\d{3}\b','',text)
    stripped=re.sub(r'\b\d+\s*(?:ml|litre|kg|g)\b','',stripped)
    # Explicit correction 'change 10 to 15' is distinct from two requested lines.
    correction=re.search(r'\b(?:change|make|set|update)\b.*?\bto\s+(\d+)\b',stripped)
    numbers=re.findall(r'\b\d+\b',stripped)
    quantity=int(correction[1]) if correction else int(numbers[0]) if len(numbers)==1 else None
    return quantity if quantity and quantity>0 else None,unit,text
