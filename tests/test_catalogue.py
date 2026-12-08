import pytest
from app.catalogue import quantity_and_unit,resolve_products
from app.database import connection
from tests.conversation_helpers import verified_call


@pytest.mark.parametrize('text,quantity,unit',[
    ('Send 15 pieces of Parachute 500 ml',15,'sellable_unit'),
    ('Change 10 to 15 pieces of P001',15,'sellable_unit'),
    ('Send fifteen pieces of P001',15,'sellable_unit'),
    ('Send a dozen pieces of P001',12,'sellable_unit'),
    ('Send two dozen sachets of P011',24,'sellable_unit'),
    ('Parachute 500 ml के 10 पीस भेज दो',10,'sellable_unit'),
    ('P001 के दो पीस दे दो',2,'sellable_unit'),
    ('Send 2 boxes of P001',2,'boxes'),
    ('Send 2 cartons of P001',2,'boxes'),
    ('Send 2 cases of P001',2,'boxes'),
    ('Send 10 litres of Saffola Gold',10,'litre'),
    ('Send 2 packs of Saffola Gold 5 litre',2,'sellable_unit'),
    ('Send twelve bottles of Saffola Gold 1L.',12,'sellable_unit'),
    ('सफोला गोल्ड एक लीटर की दो बोतलें चाहिए',2,'sellable_unit'),
    ('Send a few more P001',None,'sellable_unit'),
    ('Send 1.5 pieces of P001',None,'sellable_unit'),
    ('Send -2 pieces of P001',None,'sellable_unit'),
    ('Send 10 of P001 and 5 of P002',None,'sellable_unit'),
    ('Parachute 500 ml',None,'sellable_unit'),
    ('Parachute 500 ml ki pandrah botalen bhej do',15,'sellable_unit'),
    ('P001 ke do packets de do',2,'sellable_unit'),
    ('P001 के पच्चीस पैक चाहिए',25,'sellable_unit'),
    ('P001 ki tees botalen chahiye',30,'sellable_unit'),
    ('Do you have Parachute 500 ml?',None,'sellable_unit'),
    ('P001 ke kuch packs bhej do',None,'sellable_unit'),
])
def test_critical_quantity_normalization_does_not_use_pack_numbers(text,quantity,unit):
    q,u,_=quantity_and_unit(text)
    assert (q,u)==(quantity,unit)


def test_product_resolution_keeps_real_ambiguity(controller):
    with connection(controller.engine.database) as conn:
        products=[dict(r) for r in conn.execute('SELECT sku_id,brand,name,pack_size FROM products')]
    assert [p['sku_id'] for p in resolve_products('Parachute 500 ml',products)]==['P001']
    assert len(resolve_products('Parachute 200 ml',products))==3
    assert [p['sku_id'] for p in resolve_products('Parachute coconut oil 200 ml',products)]==['P002']
    assert resolve_products('P001 P002',products)==[]
    assert resolve_products('unknown toothpaste',products)==[]
    assert [p['sku_id'] for p in resolve_products('Saffola Gold 1L',products)]==['P006']


@pytest.mark.parametrize('text,quantity',[
    ('पैराशूट 500 मिलीलीटर की 12 बोतलें भेज़्दो',12),
    ('पैराशूट, 500, मिलीलीटर, की 14 बोतलें बेज़्दू',14),
    ('पैराशूट 500 मिलीलीटर की दो बोतलें भेज़्दो',2),
    ('पैराशूट 500 मिलीलीटर की मात्रा दस।',10),
    ('पैराशूट 500 मिलीलीटर की मात्रा बारह॥',12),
])
def test_observed_hindi_transcripts_preserve_pack_and_quantity(controller,text,quantity):
    q,unit,hint=quantity_and_unit(text)
    assert (q,unit)==(quantity,'sellable_unit')
    products=controller.engine.catalogue(verified_call(controller))
    assert [p['sku_id'] for p in resolve_products(hint,products)]==['P001']


@pytest.mark.parametrize('text', ['Send 1,000 pieces of P001','Send 1.5 pieces of P001','पैराशूट पाथ सो मिलीलीटर की दस बोतलें भेज्दो'])
def test_punctuation_fixes_do_not_invent_a_missing_number_or_pack(controller,text):
    if 'पाथ' in text:
        token=verified_call(controller)
        response=controller.turn(token,text)
        assert response['code']=='CLARIFY_PRODUCT'
        assert not response['cart']['lines']
    else:
        assert quantity_and_unit(text)[0] is None
