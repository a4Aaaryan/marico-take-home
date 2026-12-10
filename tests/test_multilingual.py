"""Offline integration only: scripted actor/verifier and mocked speech, no APIs."""
import json
import re

import httpx
import pytest

from app.clock import SimulationClock
from app.conversation import ConversationController
from app.conversation_schema import migrate_conversations
from app.contracts import SummaryPlayback
from app.database import connection,import_workbook
from app.languages import LANGUAGES,pipeline_available,readiness
from app.localization import MESSAGES,message
from app.orders import OrderEngine,OrderError
from app.providers import ProviderUnavailable
from app.settings import load_settings,SarvamSpeech
from tests.test_agent import ScriptAgent,call,say
from tests.conversation_helpers import scalar


@pytest.fixture
def multi(workbook,tmp_path):
    settings,_=load_settings()
    model=ScriptAgent()
    db=tmp_path/'multi.sqlite3'
    import_workbook(workbook,db)
    c=ConversationController(OrderEngine(db,SimulationClock(settings.simulation_time)),model,
        settings=settings,memory_enabled=True,inbound_enabled=True)
    return c,model,settings


def contact(c,language):
    with connection(c.engine.database) as conn:
        return conn.execute('''SELECT r.contact_id FROM retailers r JOIN preferences p USING(retailer_id)
            WHERE p.language=? AND p.do_not_call=0
            ORDER BY (substr(p.calling_window,1,5)<=? AND substr(p.calling_window,7,5)>?) DESC,r.contact_id LIMIT 1''',
            (language,c.engine.clock.now().strftime('%H:%M'),c.engine.clock.now().strftime('%H:%M'))).fetchone()[0]


def access(c,m,token):
    say(c,m,token,'ஆம், நான் இந்தக் கடையிலிருந்து பேசுகிறேன்.',[call('update_call_access',identity='confirmed')],'இப்போது பேசலாமா?')
    result=say(c,m,token,'ஆம் பேசலாம்.',[call('update_call_access',permission='granted')],'என்ன பொருட்கள் தேவை?')
    assert result['verified'] and result['permission']


def native_draft(c,m,token):
    return say(c,m,token,'சஃபோலா கோல்ட் ௧ லிட்டர் பத்து பேக்குகள் வேண்டும்.',
        [call('edit_cart',product='Saffola Gold 1 litre',operation='set',quantity=10,
            evidence='சஃபோலா கோல்ட் ௧ லிட்டர் பத்து பேக்குகள்',quantity_expression='பத்து')],
        'பத்து பேக்குகள் சேர்த்துள்ளேன்.')


def test_capabilities_financial_templates_and_all_twenty_sku_aliases(multi):
    from app.catalogue import resolve_products
    from app.catalogue_languages import CONCEPTS,ROWS
    from app.contracts import CartEdit
    c,m,s=multi
    s=s.model_copy(update={'tts_enabled':False})  # Exercise both modes independently of the demo default.
    token=c.start_call(contact(c,'Tamil'))['token']; access(c,m,token)
    c.engine.edit_cart(token,CartEdit(operation='set',sku_id='P006',quantity=10))
    cart=c.engine.cart(token)
    products=c.engine.catalogue(token)
    for language,spec in LANGUAGES.items():
        if language=='Assamese':
            assert spec['stt'] and not pipeline_available(language,s)
            continue
        assert pipeline_available(language,s,mode='microphone')
        assert not pipeline_available(language,s,mode='spoken')
        assert set(MESSAGES[language])==set(MESSAGES['English'])
        from app.rendering import summary_text
        text=summary_text(cart,language)
        assert all(value in text for value in ('Saffola Gold','1 litre','10','INR 168.00','INR 1680.00'))
        if language in ROWS:
            translations=dict(zip(CONCEPTS,ROWS[language].split('|')))
            for product in products:
                hint=product['name'].lower()+' '+product['pack_size']
                # Simultaneous replacement avoids interpreting inserted words.
                hint=re.sub('|'.join(re.escape(k) for k in sorted(translations,key=len,reverse=True)),lambda match:translations[match[0]],hint)
                assert [p['sku_id'] for p in resolve_products(hint,products)]==[product['sku_id']],(language,hint)
    rows=readiness(s,[('Hindi',30),('Tamil',15),('Assamese',5)])
    assert not any(row['human_verified'] or row['live_llm_verified'] for row in rows)
    s.tts_enabled=True
    assert pipeline_available('Odia',s,mode='spoken')
    s.stt_provider='local'
    assert not pipeline_available('Tamil',s,mode='microphone')


def test_tamil_order_ack_idempotency_and_post_order_switch(multi):
    c,m,s=multi
    opened=c.start_call(contact(c,'Tamil')); token=opened['token']
    assert opened['language']==opened['preferred_language']=='Tamil' and 'வணக்கம்' in opened['reply']
    access(c,m,token); result=native_draft(c,m,token)
    assert result['cart']['lines'][0]['quantity']==10
    review=say(c,m,token,'முழு ஆர்டரையும் சொல்லுங்கள்.',[call('prepare_order_summary')])
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(review['summary']))
    result=say(c,m,token,'இந்த ஆர்டரைப் பதிவு செய்யுங்கள்.',[call('confirm_order',assent='affirmative')],
        ProviderUnavailable('GEMINI_HTTP_503'),input_id='tamil-order')
    assert result['code']=='ORDER_CAPTURED' and result['dialogue']['authoritative_acknowledgement']
    assert 'பதிவு செய்யப்பட்டது' in result['reply']
    receipt=result['outcome']['receipt']
    assert receipt['order_id'] in result['reply']
    assert c.turn(token,'இந்த ஆர்டரைப் பதிவு செய்யுங்கள்.',input_id='tamil-order')==result
    switched=say(c,m,token,'Please continue in English.',[call('set_language',language='English')],'I will continue in English.')
    assert switched['language']=='English' and switched['preferred_language']=='Tamil'
    final=say(c,m,token,'What is my order reference?', [call('get_order_receipt')],f"Your reference is {receipt['order_id']}.")
    assert final['outcome']['receipt']==receipt and scalar(c,'SELECT COUNT(*) FROM orders')==1


def test_switch_with_correction_replaces_financial_capability(multi):
    from app.agent_confirmation import approval_context
    c,m,s=multi
    token=c.start_call(contact(c,'Hindi'))['token']; access(c,m,token)
    native_draft(c,m,token)
    old=say(c,m,token,'पूरा ऑर्डर बताओ।',[call('prepare_order_summary')])
    old_event=SummaryPlayback.model_validate(old['summary']); assert c.engine.review_displayed(token,old_event)
    result=say(c,m,token,'Switch to English and make Saffola Gold 1 litre twelve packs.',
        [call('set_language',language='English'),call('edit_cart',product='Saffola Gold 1 litre',operation='set',quantity=12,
            evidence='Saffola Gold 1 litre twelve packs',quantity_expression='twelve')])
    assert result['language']=='English' and result['code']=='CORRECTED_SUMMARY'
    assert result['cart']['lines'][0]['quantity']==12
    assert result['summary']!=old['summary'] and not c.engine.review_displayed(token,old_event)
    new_event=SummaryPlayback.model_validate(result['summary'])
    assert c.engine.review_displayed(token,new_event)
    assert approval_context(c,token,'current_order')['prompt']==result['reply']
    assert c._settings(token)['language']=='English' and result['preferred_language']=='Hindi'


def test_proposals_represented_in_new_language_with_fresh_approval(multi):
    from app.agent_confirmation import approval_context
    c,m,s=multi
    for scope in ('callback','preference'):
        token=c.start_call(contact(c,'Tamil'))['token']; access(c,m,token)
        proposal=call('propose_callback',at='2026-11-21T18:00:00+05:30') if scope=='callback' else call('propose_preference',style='short')
        say(c,m,token,'நாளை அழைக்கவும்.' if scope=='callback' else 'சுருக்கமாக பதில் சொல்லுங்கள்.',[proposal],'இதை உறுதிப்படுத்தலாமா?')
        before=approval_context(c,token,scope)
        switched=say(c,m,token,'Please use Hindi.',[call('set_language',language='Hindi')],'अब हिंदी में बात करेंगे।')
        after=approval_context(c,token,scope)
        assert after['prompt']!=before['prompt'] and after['key']!=before['key'] and not after['intervened']
        assert after['review']==before['review'] and switched['reply'].endswith(after['prompt'])
        assert switched['language']=='Hindi'
        result=say(c,m,token,'हाँ, वही प्रस्ताव सेव कर दीजिए।',[call('confirm_proposal',assent='affirmative',scope=scope)],ProviderUnavailable('GEMINI_HTTP_503'))
        assert result['dialogue']['authoritative_acknowledgement']


def test_regional_units_and_numeric_conflicts_leave_cart_unchanged(multi):
    from app.agent_tools import Edit
    c,m,s=multi
    token=c.start_call(contact(c,'Tamil'))['token']; access(c,m,token)
    for evidence,expression,quantity in [('சஃபோலா கோல்ட் 1 லிட்டர் பத்து பெட்டிகள்','பத்து',10),
            ('சஃபோலா கோல்ட் பத்து லிட்டர்','பத்து',10),('சஃபோலா கோல்ட் 1 லிட்டர் ௧௨ பேக்குகள்','௧௨',10)]:
        args=Edit(operation='set',product='Saffola Gold 1 litre',quantity=quantity,evidence=evidence,
            quantity_expression=expression,quantity_status='explicit',request_status='requested')
        with pytest.raises(OrderError): c._agent_edit(token,args,evidence)
        assert not c.engine.cart(token).lines


def test_speech_metadata_and_native_text_are_preserved(multi,monkeypatch):
    from app.sarvam import SarvamVoice
    from tests.test_sarvam import PCM
    c,m,s=multi
    monkeypatch.setenv('SARVAM_API_KEY','offline-test-only')
    seen=[]
    def handler(request):
        seen.append(request.content.decode('utf-8',errors='replace'))
        return httpx.Response(200,json={'transcript':'சஃபோலா பத்து பேக்குகள்','language_code':'ta-IN','language_probability':0.94})
    voice=SarvamVoice(SarvamSpeech(),client=httpx.Client(transport=httpx.MockTransport(handler)))
    transcript=voice.transcribe(PCM,16000,'Tamil',keyterms=['சஃபோலா'])
    assert 'codemix' in seen[0] and 'சஃபோலா' in seen[0] and transcript['confidence_available'] is False
    assert voice._text(transcript['text'],'Tamil')==transcript['text']
    for language in MESSAGES:
        payload=voice._payload(message(language,'unclear'),language,'wav')
        assert payload['language_code']==LANGUAGES[language]['code'] and payload['speaker']
    token=c.start_call(contact(c,'Tamil'))['token']; m.queue=['வணக்கம்.']
    result=c.turn(token,transcript['text'],detected_language=transcript['language'],language_probability=transcript['language_probability'])
    assert result['detected_language']=='Tamil' and result['language_probability']==0.94
    m.queue=['சரி.']; result=c.turn(token,'OK',detected_language='en-IN')
    assert result['active_language']=='Tamil' and result['detected_language']=='English' and result['language_probability'] is None


def test_v3_migration_preserves_existing_business_records(multi):
    c,m,s=multi
    token=c.start_call(contact(c,'Tamil'),language='English')['token']; access(c,m,token); native_draft(c,m,token)
    review=say(c,m,token,'Review this order.',[call('prepare_order_summary')])
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(review['summary']))
    say(c,m,token,'Record this exact order.',[call('confirm_order',assent='affirmative')],'Your order is recorded.')
    token=c.start_call(contact(c,'Hindi'),language='English')['token']; access(c,m,token)
    say(c,m,token,'Save brief replies.',[call('propose_preference',style='short')],'Save this preference?')
    with connection(c.engine.database) as conn:
        tables=[row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('conversation_sessions','metadata')")]
        before={table:[tuple(row) for row in conn.execute('SELECT * FROM "'+table+'"')] for table in tables}
        session_before=tuple(conn.execute('SELECT session_id,language,pending_json,clarification_failures,offered_sku FROM conversation_sessions').fetchone())
        conn.execute('''CREATE TABLE old_sessions(session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
            language TEXT NOT NULL CHECK(language IN ('English','Hindi')),pending_json TEXT,
            clarification_failures INTEGER NOT NULL DEFAULT 0,offered_sku TEXT REFERENCES products(sku_id))''')
        conn.execute('INSERT INTO old_sessions SELECT session_id,language,pending_json,clarification_failures,offered_sku FROM conversation_sessions')
        conn.execute('DROP TABLE conversation_sessions'); conn.execute('ALTER TABLE old_sessions RENAME TO conversation_sessions')
        conn.execute("UPDATE metadata SET value='3' WHERE key='conversation_schema_version'"); conn.commit()
    assert migrate_conversations(c.engine.database)=='migrated'
    assert migrate_conversations(c.engine.database)=='unchanged'
    with connection(c.engine.database) as conn:
        assert not conn.execute('PRAGMA foreign_key_check').fetchall()
        assert tuple(conn.execute('SELECT session_id,language,pending_json,clarification_failures,offered_sku FROM conversation_sessions').fetchone())==session_before
        assert before=={table:[tuple(row) for row in conn.execute('SELECT * FROM "'+table+'"')] for table in tables}
    assert c._settings(token)['initial_language']=='English'


def test_inbound_and_manual_candidate_admission_remain_scoped(multi):
    from app.scheduling import Scheduler
    c,m,s=multi
    chosen=contact(c,'Tamil')
    account=c.inbound.issue(chosen.replace('TEST-','DEMO-'))
    opened=c.start_inbound(account['account_token']); token=opened['token']
    assert opened['language']=='Tamil' and opened['mode']=='inbound_assistance'
    access(c,m,token)
    with pytest.raises(OrderError) as error: c._agent_private(token,write=True)
    assert error.value.code=='INBOUND_READ_ONLY'
    scheduler=Scheduler(c.engine,s.contact_policy,settings=s,candidate_demo=True)
    candidates=scheduler.queue(candidate_demo=True)
    assert len(candidates)==100 and not any(row['eligible'] for row in scheduler.queue())
    assert all('LANGUAGE_NOT_VERIFIED' in row['reason_codes'] for row in candidates if row['preferred_language']=='Assamese')
    assert not scheduler.evaluate(chosen,candidate_demo=True)['reason_codes']
    with pytest.raises(OrderError): c.start_call(contact(c,'Assamese'))
