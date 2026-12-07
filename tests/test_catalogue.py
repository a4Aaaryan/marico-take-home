import pytest
from app.catalogue import quantity_and_unit,resolve_products
from app.database import connection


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
    ('Send a few more P001',None,'sellable_unit'),
    ('Send 1.5 pieces of P001',None,'sellable_unit'),
    ('Send -2 pieces of P001',None,'sellable_unit'),
    ('Send 10 of P001 and 5 of P002',None,'sellable_unit'),
    ('Parachute 500 ml',None,'sellable_unit'),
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
