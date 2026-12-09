"""Central candidate pipeline registry; adding a code does not verify quality."""
from typing import Literal

ActiveLanguage = Literal['English','Hindi']
LANGUAGES = {
    'English': {'code':'en-IN','speaker_setting':'english_speaker','financial_readback':True,'verified':False},
    'Hindi': {'code':'hi-IN','speaker_setting':'hindi_speaker','financial_readback':True,'verified':False},
}
LANGUAGE_CODES = {name:spec['code'] for name,spec in LANGUAGES.items()}
FACT_LABELS = {
    'English': {'units':'units','stock':'distributor units available','estimate':'units estimated from purchase history; shop stock unknown','per_unit':'per sellable unit','line_total':'line total','order':'Order total','cart':'Draft total','reference':'Order reference','callback':'Callback time'},
    'Hindi': {'units':'इकाइयाँ','stock':'इकाइयाँ वितरक के पास उपलब्ध','estimate':'इकाइयाँ, पिछली खरीद से अनुमान; दुकान का स्टॉक अज्ञात','per_unit':'प्रति बिक्री इकाई','line_total':'पंक्ति का कुल','order':'ऑर्डर का कुल','cart':'ड्राफ्ट का कुल','reference':'ऑर्डर संदर्भ','callback':'कॉलबैक समय'},
}


def pipeline_available(language):
    return bool(LANGUAGES.get(language,{}).get('financial_readback'))
