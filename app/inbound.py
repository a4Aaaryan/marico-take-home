"""Simulated account binding and scoped read-only inbound query tools."""
from datetime import timedelta
import re
import secrets
from uuid import uuid4

from app.catalogue import normalise,resolve_products
from app.conversation_schema import migrate_conversations
from app.database import connection
from app.orders import OrderError,_hash


ACCOUNTS={'DEMO-0063':'TEST-0063','DEMO-0059':'TEST-0059','DEMO-0083':'TEST-0083',
          'DEMO-0042':'TEST-0042','DEMO-0001':'TEST-0001'}


def migrate_inbound(database):
    migrate_conversations(database)
    with connection(database) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            row=conn.execute("SELECT value FROM metadata WHERE key='inbound_schema_version'").fetchone()
            if row:
                if row[0]!='8': raise ValueError('Unknown inbound schema; explicit migration required')
                conn.rollback(); return 'unchanged'
            conn.execute("ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'outbound' CHECK(mode IN ('outbound','inbound_assistance'))")
            conn.execute('''CREATE TABLE inbound_accounts (
                token_hash TEXT PRIMARY KEY, retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
                created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
                claimed_session_id TEXT UNIQUE REFERENCES sessions(session_id))''')
            conn.execute("INSERT INTO metadata VALUES ('inbound_schema_version','8')")
            conn.commit(); return 'created'
        except Exception:
            conn.rollback(); raise


class InboundAccess:
    def __init__(self,engine,*,account_minutes=10):
        self.engine,self.account_minutes=engine,account_minutes
        migrate_inbound(engine.database)

    def accounts(self):
        with connection(self.engine.database) as conn:
            return [{'account_id':row['contact_id'].replace('TEST-','DEMO-',1),
                **{key:row[key] for key in ('name','language','distributor_id','do_not_call')}}
                for row in conn.execute('''SELECT r.contact_id,r.name,p.language,r.distributor_id,p.do_not_call
                FROM retailers r JOIN preferences p USING(retailer_id) ORDER BY r.contact_id''')]

    def issue(self,account_id):
        if account_id not in {row['account_id'] for row in self.accounts()}:
            raise OrderError('UNKNOWN_ACCOUNT','Choose a server-provided simulated account')
        token=secrets.token_urlsafe(32); now=self.engine.clock.now()
        with self.engine._transaction() as conn:
            rid=conn.execute('SELECT retailer_id FROM retailers WHERE contact_id=?',(account_id.replace('DEMO-','TEST-',1),)).fetchone()[0]
            conn.execute('INSERT INTO inbound_accounts VALUES (?,?,?,?,NULL)',(_hash(token),rid,now.isoformat(),(now+timedelta(minutes=self.account_minutes)).isoformat()))
        return {'account_token':token,'expires_at':(now+timedelta(minutes=self.account_minutes)).isoformat(),
                'authentication':'simulated_account_selection; not production authentication'}

    def open(self,account_token,language=None,*,validate_language=None):
        if not isinstance(account_token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',account_token):
            raise OrderError('INVALID_ACCOUNT_SESSION','Start with a fresh simulated account sign-in')
        with self.engine._transaction() as conn:
            now=self.engine.clock.now()
            account=conn.execute('SELECT * FROM inbound_accounts WHERE token_hash=?',(_hash(account_token),)).fetchone()
            if not account or account['claimed_session_id'] or not account['created_at']<=now.isoformat()<account['expires_at']:
                raise OrderError('INVALID_ACCOUNT_SESSION','Account session is missing, expired or already used; sign in again')
            retailer=conn.execute('SELECT * FROM retailers WHERE retailer_id=?',(account['retailer_id'],)).fetchone()
            preferred=conn.execute('SELECT language FROM preferences WHERE retailer_id=?',(account['retailer_id'],)).fetchone()[0]
            language=language or preferred
            if validate_language: validate_language(language)
            sid,token=uuid4().hex,secrets.token_urlsafe(32)
            conn.execute("INSERT INTO sessions(session_id,token_hash,retailer_id,distributor_id,state,created_at,mode) VALUES (?,?,?,?,'IDENTITY',?,'inbound_assistance')",(sid,_hash(token),retailer['retailer_id'],retailer['distributor_id'],now.isoformat()))
            # Empty structural draft keeps legacy readers compatible; writes are
            # forbidden by immutable session mode in the order engine itself.
            conn.execute('INSERT INTO drafts(session_id) VALUES (?)',(sid,))
            conn.execute('INSERT INTO conversation_sessions(session_id,language,initial_language) VALUES (?,?,?)',(sid,language,language))
            conn.execute('UPDATE inbound_accounts SET claimed_session_id=? WHERE token_hash=?',(sid,_hash(account_token)))
            session=self.engine._session(conn,token,private=False)
            self.engine._audit(conn,session,'inbound_call_started')
            return {'session_id':sid,'token':token,'retailer_name':retailer['name']}


def query_kind(text):
    n=normalise(text)
    # "Set Wet" is a catalogue brand; "purchase record" is a read noun.
    if re.search(r'\b(?:send|reorder|repeat|add|remove|update|change|save|remember|book|callback)\b|\bset (?:my |the )?(?:stock|inventory|quantity|price|it|p\d{3})\b|\brecord (?:my )?(?:stock|inventory|preference)\b|\bi have\s+\d|\bmy stock\b.*(?:\bis\b|=)\s*\d|भेज|मंगाओ|स्टॉक.*(?:बढ़ा|घटा|बदल)|याद रख',n): return 'write'
    if re.search(r'\b(?:my|shop|retailer)\s+(?:own\s+)?(?:stock|inventory)\b|\bdo i have\b|\bmy (?:shop|store) stock\b|मेरे (?:पास|स्टॉक)|मेरी दुकान',n): return 'retailer_stock'
    if re.search(r'\bhistory\b|last (?:purchase|order)|previous purchase|my purchases|my (?:purchase|order) records?|what did i buy|पिछल[ाीे].*(?:खरीद|ऑर्डर)|खरीद इतिहास',n): return 'history'
    if re.search(r'\b(?:price|mrp|cost|available|availability|stock|catalogue)\b|कीमत|दाम|उपलब्ध',n): return 'catalogue'
    return None


class InboundQueries:
    def __init__(self,engine): self.engine=engine

    def answer(self,token,text,kind,*,hint=None):
        products=self.engine.catalogue(token)
        raw=hint+' '+text if hint else text
        found=resolve_products(raw,products)
        has_product=bool(re.search(r'\bp\d{3}\b|parachute|saffola|livon|nihar|set wet',normalise(raw))) or bool(found)
        if kind=='catalogue' or has_product:
            if len(found)!=1:
                options='; '.join(f"{p['name']} {p['pack_size']} ({p['sku_id']})" for p in found[:4])
                return {'code':'CLARIFY_INBOUND_PRODUCT','en':'Which exact product and pack? '+options,
                        'hi':'कौन सा उत्पाद और सही पैक? '+options,'pending':{'kind':'inbound_product','hint':raw[:120],'query_kind':kind},'inquiry':None}
        product=found[0] if len(found)==1 else None
        if kind=='retailer_stock':
            return {'code':'RETAILER_STOCK_UNKNOWN','en':'Your shop stock is unknown: no retailer stock was supplied or recorded. Distributor availability is a separate figure. Stock updates are not enabled.',
                    'hi':'आपकी दुकान का स्टॉक अज्ञात है: उसका रिकॉर्ड उपलब्ध नहीं है। वितरक का स्टॉक अलग है। स्टॉक बदलने की सुविधा चालू नहीं है।',
                    'inquiry':{'kind':'retailer_stock','status':'unknown','sku_id':product['sku_id'] if product else None,'quantity':None,'reported_at':None}}
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token); self.engine._active(s)
            now=self.engine.clock.now()
            if kind=='catalogue':
                snapshot=conn.execute('SELECT snapshot_date FROM inventory WHERE distributor_id=? AND sku_id=?',(s['distributor_id'],product['sku_id'])).fetchone()[0]
                en=f"{product['name']} {product['pack_size']}: billing price INR {product['billing_price_paise']/100:.2f} per {product['selling_unit']}. Mapped distributor availability: {product['available_units']} sellable units. Source snapshot {snapshot}. This is not your shop stock or a delivery promise."
                hi=f"{product['name']} {product['pack_size']}: बिलिंग कीमत INR {product['billing_price_paise']/100:.2f} प्रति बिक्री पैक। आपके वितरक के पास {product['available_units']} बिक्री पैक उपलब्ध हैं। मूल स्टॉक तारीख {snapshot} है। यह दुकान का स्टॉक या डिलीवरी का वादा नहीं है।"
                return {'code':'INBOUND_CATALOGUE','en':en,'hi':hi,'inquiry':{'kind':'catalogue','product':product,'source_snapshot_date':snapshot,'as_of':now.isoformat(),'stock_scope':'mapped_distributor'}}
            if kind!='history': raise ValueError('Unsupported inbound read tool')
            sku=product['sku_id'] if product else None
            rows=[{**dict(r),'record_type':'purchase_summary','_sequence':0} for r in conn.execute('''SELECT h.sku_id,p.name,p.pack_size,h.order_date,h.last_quantity AS quantity
                FROM purchase_history h JOIN products p USING(sku_id) WHERE h.retailer_id=? AND h.order_date<=? AND (? IS NULL OR h.sku_id=?)''',(s['retailer_id'],now.date().isoformat(),sku,sku))]
            rows.extend({**dict(r),'record_type':'captured_reservation'} for r in conn.execute('''SELECT l.sku_id,l.product_name AS name,l.pack_size,o.created_at AS order_date,l.quantity,o.rowid AS _sequence
                FROM orders o JOIN order_lines l USING(order_id) WHERE o.retailer_id=? AND o.created_at<=? AND (? IS NULL OR l.sku_id=?)''',(s['retailer_id'],now.isoformat(),sku,sku)))
        rows.sort(key=lambda r:(r['order_date'],r['_sequence'],r['sku_id']),reverse=True)
        selected=[{key:value for key,value in r.items() if key!='_sequence'} for r in rows[:3]]
        if not selected:
            en='No accessible purchase record for this product as of the simulation date. Missing history does not mean zero purchases.'
            hi='सिमुलेशन की तारीख तक इस उत्पाद का खरीद रिकॉर्ड उपलब्ध नहीं है। इसका मतलब शून्य खरीद नहीं है।'
        else:
            en='Your own records: '+'; '.join(f"{r['name']} {r['pack_size']}, {r['quantity']} units, {r['order_date']}, {'captured reservation, not delivery' if r['record_type']=='captured_reservation' else 'supplied purchase summary'}" for r in selected)
            hi='आपके अपने रिकॉर्ड: '+'; '.join(f"{r['name']} {r['pack_size']}, {r['quantity']} बिक्री पैक, {r['order_date']}, {'दर्ज आरक्षण, डिलीवरी नहीं' if r['record_type']=='captured_reservation' else 'दिया गया खरीद सारांश'}" for r in selected)
        return {'code':'INBOUND_HISTORY','en':en,'hi':hi,'inquiry':{'kind':'history','records':selected,'has_more':len(rows)>3,'as_of':now.isoformat(),'status':'recorded' if selected else 'unknown'}}
