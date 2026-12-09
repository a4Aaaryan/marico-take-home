"""Central candidate pipeline registry; adding a code does not verify quality."""
from typing import Literal

ActiveLanguage = Literal['English','Hindi','Tamil','Telugu','Marathi','Gujarati','Kannada','Malayalam','Bengali','Odia']
LANGUAGES = {
    'English': {'code':'en-IN','speaker_setting':'english_speaker','financial_readback':True,'verified':False},
    'Hindi': {'code':'hi-IN','speaker_setting':'hindi_speaker','financial_readback':True,'verified':False},
}
# Published Bulbul v4 persona IDs (Sarvam docs / official sarvam-mcp roster).
# Malayalam/Odia have accepted codes but no dedicated personas: audition first.
_SPEAKERS={'Tamil':'gokul_ta_narration','Telugu':'kavitha_te_conversation',
    'Marathi':'ishita_mr_conversational','Gujarati':'pooja_gu_customer',
    'Kannada':'chaitra_kn_conversation','Bengali':'roopa_bn_conversational'}
FACT_LABELS = {
    'English': {'units':'packs','stock':'distributor packs available','estimate':'packs estimated from purchase history; shop stock unknown','per_unit':'per pack','line_total':'line total','order':'Order total','cart':'Draft total','reference':'Order reference','callback':'Callback time'},
    'Hindi': {'units':'पैक','stock':'वितरक के पास उपलब्ध पैक','estimate':'पिछली खरीद से अनुमानित पैक; दुकान का स्टॉक अज्ञात','per_unit':'प्रति पैक','line_total':'पंक्ति का कुल','order':'ऑर्डर का कुल','cart':'ड्राफ्ट का कुल','reference':'ऑर्डर संदर्भ','callback':'कॉलबैक समय'},
}


_REGIONAL = [('Tamil','தமிழ்','ta-IN'),('Telugu','తెలుగు','te-IN'),('Marathi','मराठी','mr-IN'),('Gujarati','ગુજરાતી','gu-IN'),('Kannada','ಕನ್ನಡ','kn-IN'),('Malayalam','മലയാളം','ml-IN'),('Bengali','বাংলা','bn-IN'),('Odia','ଓଡ଼ିଆ','od-IN'),('Assamese','অসমীয়া','as-IN')]
for name,native,code in [('English','English','en-IN'),('Hindi','हिन्दी / Hinglish','hi-IN'),*_REGIONAL]:
    LANGUAGES.setdefault(name,{'code':code,'financial_readback':name!='Assamese','verified':False})
    LANGUAGES[name].update(native_name=native,stt=True,tts=name!='Assamese',implemented=name!='Assamese',
        essential_messages=name!='Assamese',local=name in {'English','Hindi'},
        speaker='simran_enhi_customer' if name=='Hindi' else 'simran_en_customer',pronunciation_review_required=True)
LANGUAGE_CODES = {name:spec['code'] for name,spec in LANGUAGES.items()}
for name,speaker in _SPEAKERS.items(): LANGUAGES[name]['speaker']=speaker


def canonical_language(value):
    if not isinstance(value,str): return None
    value=value.strip().lower()
    if value in {'or-in','or','od'}: return 'Odia'
    for name,spec in LANGUAGES.items():
        if value in {name.lower(),spec['code'].lower(),spec['code'][:2].lower(),spec['native_name'].lower()}:
            return name
    return None


def pipeline_available(language,settings=None,*,mode='text'):
    spec=LANGUAGES.get(language,{})
    if not (spec.get('implemented') and spec.get('financial_readback') and spec.get('essential_messages')): return False
    if settings is None: return mode=='text' or spec.get('local',False)
    if language not in settings.language_candidates: return False
    if settings.llm_provider=='local' and not spec['local']: return False
    if mode in {'microphone','spoken'} and not (spec['stt'] if settings.stt_provider=='sarvam' else spec['local']): return False
    if mode=='spoken': return settings.tts_enabled and (spec['tts'] if settings.tts_provider=='sarvam' else spec['local'])
    return True


def readiness(settings,counts):
    counts=dict(counts)
    return [{'language':name,'native_name':spec['native_name'],'retailers':counts.get(name,0),
        'status':'candidate' if pipeline_available(name,settings,mode='microphone') else 'unavailable',
        'implemented':spec['implemented'],'text_available':pipeline_available(name,settings),
        'microphone_available':pipeline_available(name,settings,mode='microphone'),
        'spoken_configured':spec['tts'] and settings.tts_provider=='sarvam',
        'spoken_available':pipeline_available(name,settings,mode='spoken'),
        'human_verified':name in settings.verified_languages,'live_llm_verified':False,
        'provider_stt':spec['stt'],'provider_tts':spec['tts'],'pronunciation_review_required':True}
        for name,spec in LANGUAGES.items()]


_LABELS={
'Tamil':'பேக்குகள்|விநியோகஸ்தரிடம் உள்ள பேக்குகள்|கொள்முதல் வரலாற்றின் மதிப்பீடு; கடை இருப்பு தெரியாது|ஒரு பேக்கிற்கு|பொருள் மொத்தம்|ஆர்டர் மொத்தம்|வரைவு மொத்தம்|ஆர்டர் எண்|மீண்டும் அழைக்கும் நேரம்',
'Telugu':'ప్యాకెట్లు|పంపిణీదారు వద్ద ఉన్న ప్యాకెట్లు|కొనుగోలు చరిత్ర అంచనా; దుకాణం నిల్వ తెలియదు|ఒక్కో ప్యాకెట్‌కు|వస్తువు మొత్తం|ఆర్డర్ మొత్తం|ముసాయిదా మొత్తం|ఆర్డర్ సూచన|తిరిగి కాల్ సమయం',
'Marathi':'पॅक|वितरकाकडे उपलब्ध पॅक|खरेदी इतिहासावरून अंदाज; दुकानातील साठा अज्ञात|प्रति पॅक|वस्तूची एकूण रक्कम|ऑर्डरची एकूण रक्कम|मसुद्याची एकूण रक्कम|ऑर्डर संदर्भ|पुन्हा कॉलची वेळ',
'Gujarati':'પેક|વિતરક પાસે ઉપલબ્ધ પેક|ખરીદીના ઇતિહાસ પરથી અંદાજ; દુકાનનો સ્ટોક અજ્ઞાત|પ્રતિ પેક|વસ્તુનું કુલ|ઓર્ડરનું કુલ|ડ્રાફ્ટનું કુલ|ઓર્ડર સંદર્ભ|ફરી કૉલનો સમય',
'Kannada':'ಪ್ಯಾಕ್‌ಗಳು|ವಿತರಕರ ಬಳಿ ಲಭ್ಯ ಪ್ಯಾಕ್‌ಗಳು|ಖರೀದಿ ಇತಿಹಾಸದ ಅಂದಾಜು; ಅಂಗಡಿಯ ದಾಸ್ತಾನು ತಿಳಿದಿಲ್ಲ|ಪ್ರತಿ ಪ್ಯಾಕ್‌ಗೆ|ವಸ್ತುವಿನ ಮೊತ್ತ|ಆರ್ಡರ್ ಮೊತ್ತ|ಕರಡು ಮೊತ್ತ|ಆರ್ಡರ್ ಉಲ್ಲೇಖ|ಮರುಕರೆ ಸಮಯ',
'Malayalam':'പാക്കുകൾ|വിതരണക്കാരന്റെ ലഭ്യമായ പാക്കുകൾ|വാങ്ങൽ ചരിത്രത്തിൽ നിന്നുള്ള കണക്ക്; കടയിലെ സ്റ്റോക്ക് അറിയില്ല|ഒരു പാക്കിന്|ഇനത്തിന്റെ ആകെ തുക|ഓർഡർ ആകെ തുക|ഡ്രാഫ്റ്റ് ആകെ തുക|ഓർഡർ റഫറൻസ്|തിരികെ വിളിക്കുന്ന സമയം',
'Bengali':'প্যাক|পরিবেশকের কাছে উপলব্ধ প্যাক|ক্রয়ের ইতিহাস থেকে অনুমান; দোকানের মজুত অজানা|প্রতি প্যাক|পণ্যের মোট|অর্ডারের মোট|খসড়ার মোট|অর্ডার রেফারেন্স|ফিরতি কলের সময়',
'Odia':'ପ୍ୟାକ୍|ବିତରକଙ୍କ ପାଖରେ ଉପଲବ୍ଧ ପ୍ୟାକ୍|କ୍ରୟ ଇତିହାସରୁ ଅନୁମାନ; ଦୋକାନର ଷ୍ଟକ୍ ଅଜଣା|ପ୍ରତି ପ୍ୟାକ୍|ସାମଗ୍ରୀର ମୋଟ|ଅର୍ଡର ମୋଟ|ଡ୍ରାଫ୍ଟ ମୋଟ|ଅର୍ଡର ସନ୍ଦର୍ଭ|ପୁଣି କଲ୍ ସମୟ'}
FACT_LABELS.update({name:dict(zip(('units','stock','estimate','per_unit','line_total','order','cart','reference','callback'),words.split('|'))) for name,words in _LABELS.items()})
