from copy import deepcopy
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from app.workbook import WorkbookError, integer, paise, read_workbook, validate_workbook


def test_actual_source_manifest(source):
    _, report = source
    assert report['row_counts'] == {'README':9, 'Retailer_Master':100, 'Product_Master':20, 'Purchase_History':1000, 'Distributor_Inventory':200, 'Retailer_Preferences':100, 'Call_Scenarios':19}
    assert report['snapshot_date'] == '2026-11-20'
    assert report['do_not_call_retailers'] == ['R001','R025','R082']
    assert report['inventory_status'] == {'Available':141,'Low stock':43,'Out of stock':16}
    assert len(report['languages']) == 10
    assert all(value == 'passed' for value in report['checks'].values())


@pytest.mark.parametrize('value,expected', [('168',16800),('820',82000),('1.01',101),('0',0)])
def test_money_is_exact(value, expected):
    assert paise(value) == expected


@pytest.mark.parametrize('value', ['-1','NaN','Infinity','0.001'])
def test_invalid_money_rejected(value):
    with pytest.raises(WorkbookError):
        paise(value)


@pytest.mark.parametrize('value', ['-1','1.5','NaN','Infinity',''])
def test_invalid_stock_integer_rejected(value):
    with pytest.raises(WorkbookError):
        integer(value,'stock')


@pytest.mark.parametrize('case', ['duplicate_retailer','duplicate_contact','duplicate_summary','unknown_retailer','unknown_sku','negative_stock','fractional_quantity','missing_cell','missing_inventory_pair','conflicting_dnc','bad_window','bad_status','bad_snapshot','missing_preference'])
def test_corrupt_workbook_cannot_pass_validation(source, case):
    data=deepcopy(source[0])
    if case=='duplicate_retailer': data['Retailer_Master'].append(data['Retailer_Master'][0].copy())
    elif case=='duplicate_contact': data['Retailer_Master'][1]['Synthetic_Contact_ID']=data['Retailer_Master'][0]['Synthetic_Contact_ID']
    elif case=='duplicate_summary':
        row=data['Purchase_History'][0].copy(); row['Transaction_ID']='TNEW'; data['Purchase_History'].append(row)
    elif case=='unknown_retailer': data['Purchase_History'][0]['Retailer_ID']='R999'
    elif case=='unknown_sku': data['Distributor_Inventory'][0]['SKU_ID']='P999'
    elif case=='negative_stock': data['Distributor_Inventory'][0]['Available_Stock_Units']='-1'
    elif case=='fractional_quantity': data['Purchase_History'][0]['Last_Order_Quantity_Units']='1.5'
    elif case=='missing_cell': data['Product_Master'][0]['Brand']=''
    elif case=='missing_inventory_pair': data['Distributor_Inventory'].pop()
    elif case=='conflicting_dnc': data['Retailer_Preferences'][0]['Do_Not_Call_Flag']='Maybe'
    elif case=='bad_window': data['Retailer_Preferences'][0]['Preferred_Calling_Window']='19:00-17:00'
    elif case=='bad_status': data['Distributor_Inventory'][0]['Stock_Status']='Out of stock'
    elif case=='bad_snapshot': data['Purchase_History'][0]['Days_Since_Last_Order']='999'
    elif case=='missing_preference': data['Retailer_Preferences'].pop()
    with pytest.raises((WorkbookError,ValueError)):
        validate_workbook(data)


def altered_zip(workbook, destination, member, transform):
    with ZipFile(workbook) as src, ZipFile(destination,'w',ZIP_DEFLATED) as dst:
        for name in src.namelist():
            raw=src.read(name)
            dst.writestr(name,transform(raw) if name==member else raw)


def test_formula_not_imported_as_cached_fact(workbook,tmp_path):
    path=tmp_path/'formula.xlsx'
    altered_zip(workbook,path,'xl/worksheets/sheet3.xml',lambda b:b.replace(b'<v>220</v>',b'<f>100+120</f><v>220</v>',1))
    with pytest.raises(WorkbookError,match='Formula'):
        read_workbook(path)


def test_sparse_cells_keep_their_column_positions(workbook,tmp_path):
    import re
    path=tmp_path/'sparse.xlsx'
    altered_zip(workbook,path,'xl/worksheets/sheet3.xml',lambda b:re.sub(rb'<c\b[^>]*\br="B2"[^>]*>.*?</c>',b'',b,count=1))
    data=read_workbook(path)
    first=data['Product_Master'][0]
    assert first['Brand']==''
    assert first['Product_Name']=='Parachute Coconut Oil'
    with pytest.raises(WorkbookError,match='Missing required cell'):
        validate_workbook(data)


def test_inline_strings_supported_without_shifting(workbook,tmp_path):
    import re
    path=tmp_path/'inline.xlsx'
    replacement=b'<c r="B2" t="inlineStr"><is><t>Parachute</t></is></c>'
    altered_zip(workbook,path,'xl/worksheets/sheet3.xml',lambda b:re.sub(rb'<c\b[^>]*\br="B2"[^>]*>.*?</c>',replacement,b,count=1))
    assert read_workbook(path)['Product_Master'][0]['Brand']=='Parachute'
