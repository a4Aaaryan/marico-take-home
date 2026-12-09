"""Apply the normal model turn's language decision before any business action.

No language classifier, number-word rules or extra provider requests. Older
diagnostic fixtures without metadata retain the active language.
"""
from pydantic import ValidationError

from app.agent_tools import TurnArguments,TURN_LANGUAGE_FIELDS
from app.providers import ProviderUnavailable
from app.agent_confirmation import confirmation_target,PROPOSALS


def turn_language(c,token,calls,previous=None):
    decisions=[]
    for call in calls:
        raw=call.get('args') or {}
        try:
            value=TurnArguments.model_validate({key:raw[key] for key in TURN_LANGUAGE_FIELDS if key in raw})
        except ValidationError:
            raise ProviderUnavailable('INVALID_TURN_LANGUAGE') from None
        language=value.reply_language
        basis=value.language_basis
        if call.get('name')=='set_language':
            legacy=raw.get('language')
            if language and language!=legacy:
                raise ProviderUnavailable('CONFLICTING_TURN_LANGUAGE')
            language=language or legacy
            basis='explicit_request'
        if language:
            decisions.append({'language':language,'basis':basis,'language_only':value.language_only})
    if not decisions:
        return previous,None
    if len({item['language'] for item in decisions})!=1 or len({item['language_only'] for item in decisions})!=1:
        raise ProviderUnavailable('CONFLICTING_TURN_LANGUAGE')
    chosen=next((item for item in decisions if item['basis']=='explicit_request'),decisions[0])
    if previous and previous['language']!=chosen['language']:
        raise ProviderUnavailable('CONFLICTING_TURN_LANGUAGE')
    if previous:
        chosen={**previous,'language_only':previous['language_only'] or chosen['language_only']}
    active=c._settings(token)['language']
    if chosen['language']!=active and chosen['basis']=='retain':
        raise ProviderUnavailable('CONFLICTING_TURN_LANGUAGE')
    presentation=c._switch_language(token,chosen['language'])
    return chosen,presentation


def language_ack(c,token,presentation=None):
    if presentation:
        if presentation['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'}:
            return presentation
        target=confirmation_target(c,token,PROPOSALS[presentation['code']])
        return {**presentation,'reply':c._msg(token,'language_ack')+'\n'+target['prompt']}
    return c._response(token,c._msg(token,'language_ack'),'LANGUAGE_CHANGED')
