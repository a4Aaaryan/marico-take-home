import json
import httpx
import pytest
from pydantic import ValidationError

from app.interpreters import LocalLLMInterpreter


def test_local_llm_adapter_schema_and_output_contract_without_live_model():
    requests=[]
    def handler(request):
        payload=json.loads(request.content)
        requests.append(payload)
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'action':'set_quantity','sku_hint':'P001','quantity':10})}}]})
    provider=LocalLLMInterpreter('http://127.0.0.1:8081/v1/chat/completions','test-model',httpx.Client(transport=httpx.MockTransport(handler)))
    action=provider.interpret('Send 10 P001',{'state':'DISCOVERY'})
    assert action.quantity==10
    assert requests[0]['response_format']['schema']['additionalProperties'] is False
    assert requests[0]['temperature']==0


@pytest.mark.parametrize('url',['https://remote.example/v1/chat/completions','http://192.168.1.2:8081/v1/chat/completions'])
def test_local_adapter_cannot_silently_use_remote_api(url):
    with pytest.raises(ValueError,match='loopback'):
        LocalLLMInterpreter(url,'test')


def test_llm_cannot_add_unscoped_retailer_field():
    def handler(request):
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"action":"history","retailer_id":"R059"}'}}]})
    provider=LocalLLMInterpreter('http://localhost:8081/v1/chat/completions','test',httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ValidationError):
        provider.interpret('history',{})
