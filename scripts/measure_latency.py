"""Reproducible payload/request comparison; scripted models, no live timings."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.latency import request_shape
from app.chat_transport import chat_messages,json_schema
from app.settings import load_settings
from tests.conversation_helpers import make_controller
from tests.test_agent import ScriptAgent,call,ready,say,draft
from tests.test_latency_optimizations import edit,batch,ITEMS,TEXT


class MeasuredAgent(ScriptAgent):
    def generate(self,contents,tools,system):
        body={'model':'openai/gpt-6-luna','messages':chat_messages(contents,system),
              'tools':[{'type':'function','function':{'name':tool['name'],'description':tool['description'],
                        'parameters':json_schema(tool['parameters'])}} for tool in tools],
              'tool_choice':'required','parallel_tool_calls':False,'stream':False,
              'max_completion_tokens':self.settings.max_output_tokens,'reasoning_effort':'low'}
        content,metrics=super().generate(contents,tools,system)
        for part in content.get('parts',[]):
            if 'functionCall' in part:
                part['functionCall']['id']='offline_'+str(getattr(self,'call_index',0)); self.call_index=getattr(self,'call_index',0)+1
        return content,{**metrics,**request_shape(body,system,contents,tools)}


def main():
    settings,root=load_settings()
    profiles={'baseline':(), 'compact_only':('compact_context',),'tools_only':('tool_subsets',),
              'batch_only':('cart_batch',),'ack_only':('cart_ack',),
              'all':('compact_context','tool_subsets','cart_batch','cart_ack')}
    report={'scope':'Offline scripted request paths and serialized AIRouter-compatible Luna payload sizes. Not live token counts, costs, latency or semantic quality.',
            'paid_api_requests':0,'profiles':{}}
    with TemporaryDirectory(dir=root/'runtime') as folder:
        for profile,flags in profiles.items():
            scenarios={}
            for scenario in ('conversation','language_switch','simple_edit','multi_edit','price_enquiry','readback','approval'):
                m=MeasuredAgent(); c=make_controller(root/settings.workbook,Path(folder)/(profile+'_'+scenario+'.sqlite3'),m)
                c.settings=settings.model_copy(deep=True)
                for flag in ('compact_context','tool_subsets','cart_batch','cart_ack'): setattr(c.settings.latency,flag,flag in flags)
                t=c.start_call('TEST-0063',language='English')['token']; ready(c,m,t)
                if scenario in {'readback','approval'}:
                    review=draft(c,m,t)
                    c.playback_finished(t,c._summary(t).playback)
                if scenario=='conversation': r=say(c,m,t,'Business has been slow.','I understand. What would you like to restock?')
                elif scenario=='language_switch': r=say(c,m,t,'Hindi please.',[call('respond',text='ज़रूर, हिंदी में बात करते हैं।',claims=[],reply_language='Hindi',language_basis='explicit_request',language_only=True)])
                elif scenario=='simple_edit':
                    args=edit(*ITEMS[0]); args.update(response_mode='backend_acknowledgement',request_complete=True,has_additional_request=False)
                    r=say(c,m,t,ITEMS[0][2],[call('edit_cart',**args)],'The draft is updated.')
                elif scenario=='multi_edit':
                    steps=[batch([edit(*item) for item in ITEMS],'cart_ack' in flags)] if 'cart_batch' in flags else [[call('edit_cart',**edit(*item))] for item in ITEMS]
                    r=say(c,m,t,TEXT,*steps,'Both products are in your draft.')
                elif scenario=='price_enquiry':
                    price=next(p['billing_price_paise'] for p in c.engine.catalogue(t) if p['sku_id']=='P001')
                    r=say(c,m,t,'What is the price of Parachute 500 ml?',[call('get_products',query='Parachute 500 ml')],f'Parachute Coconut Oil 500 ml costs INR {price/100:.2f} per bottle.')
                elif scenario=='readback': r=say(c,m,t,'Show my complete order review.',[call('prepare_order_summary')])
                else: r=say(c,m,t,'Approve this exact reviewed order.',[call('confirm_order',assent='affirmative')])
                requests=r['dialogue']['requests']
                scenarios[scenario]={'requests':sum(x.get('status')!='locally_blocked' for x in requests),
                    **{key:sum(x.get(key,0) for x in requests) for key in ('serialized_request_bytes','system_bytes','context_bytes','schema_bytes','tool_result_bytes')},
                    'code':r['code']}
            report['profiles'][profile]=scenarios
    baseline=report['profiles']['baseline']; optimized=report['profiles']['all']
    before=sum(x['serialized_request_bytes'] for x in baseline.values()); after=sum(x['serialized_request_bytes'] for x in optimized.values())
    report['aggregate']={'baseline_bytes':before,'optimized_bytes':after,'payload_reduction_percent':round(100*(before-after)/before,2),
        'baseline_requests':sum(x['requests'] for x in baseline.values()),'optimized_requests':sum(x['requests'] for x in optimized.values()),
        'reported_tokens':None,'live_p50_seconds':None,'live_p95_seconds':None}
    (root/'results/latency_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'aggregate':report['aggregate'],'all':optimized}))


if __name__=='__main__': main()
