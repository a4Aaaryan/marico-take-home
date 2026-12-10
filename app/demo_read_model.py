"""Local operator projections. Read-only SQLite snapshots, no agent capabilities."""
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3


class DemoReadModel:
    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def snapshot(self):
        conn = sqlite3.connect(Path(self.engine.database).resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            yield conn
        finally:
            conn.close()

    @staticmethod
    def rows(conn, sql, args=()):
        return [dict(row) for row in conn.execute(sql, args)]

    def summary(self):
        with self.snapshot() as conn:
            count = lambda table: conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
            orders = dict(conn.execute('SELECT COUNT(*) AS confirmed_orders,COALESCE(SUM(total_paise),0) AS captured_value_paise,AVG(total_paise) AS average_order_paise FROM orders').fetchone())
            return {**orders, 'simulated_calls': count('sessions'), 'tickets': count('escalations'),
                    'callbacks': count('callbacks'), 'retailers': count('retailers'),
                    'as_of': self.engine.clock.now().isoformat(),
                    'distributors': [r[0] for r in conn.execute('SELECT DISTINCT distributor_id FROM inventory ORDER BY distributor_id')]}

    def listing(self, kind, *, limit=50, offset=0, distributor='', retailer='', session=''):
        # SQL identifiers come exclusively from this private allowlist.
        queries = {
            'orders': ('SELECT o.order_id,o.retailer_id,r.name,o.distributor_id,o.total_paise,o.draft_version,o.status,o.confirmation_status,o.created_at FROM orders o JOIN retailers r USING(retailer_id)', 'o.distributor_id', 'o.retailer_id', 'o.rowid DESC'),
            'inventory': ('SELECT i.distributor_id,i.sku_id,p.name,p.pack_size,p.selling_unit,p.billing_price_paise,p.moq_units,i.source_units,i.available_units,i.source_units-i.available_units AS reserved_units,i.snapshot_date FROM inventory i JOIN products p USING(sku_id)', 'i.distributor_id', None, 'i.distributor_id,i.sku_id'),
            'retailers': ('SELECT r.retailer_id,r.contact_id,r.name,r.distributor_id,p.language,p.calling_window,p.frequency_days,p.do_not_call FROM retailers r JOIN preferences p USING(retailer_id)', 'r.distributor_id', 'r.retailer_id', 'r.retailer_id'),
            'events': ('SELECT a.event_id,a.retailer_id,a.kind,a.created_at,a.payload_json FROM audit_events a JOIN retailers r USING(retailer_id)', 'r.distributor_id', 'a.retailer_id', 'a.event_id DESC'),
        }
        if kind not in queries:
            raise ValueError('Unknown projection')
        sql, dist_field, retailer_field, ordering = queries[kind]
        conditions, args = [], []
        for field, value in ((dist_field, distributor), (retailer_field, retailer)):
            if field and value:
                conditions.append(field + '=?'); args.append(value)
        if session and kind in {'orders','events'}:
            conditions.append(('o' if kind=='orders' else 'a')+'.session_id=?'); args.append(session)
        sql += (' WHERE ' + ' AND '.join(conditions)) if conditions else ''
        with self.snapshot() as conn:
            total = conn.execute('SELECT COUNT(*) FROM (' + sql + ')', args).fetchone()[0]
            rows = self.rows(conn, sql + ' ORDER BY ' + ordering + ' LIMIT ? OFFSET ?', (*args, limit, offset))
            if kind == 'events':
                for row in rows:
                    payload = json.loads(row.pop('payload_json'))
                    # Never expose arbitrary model payloads, transcripts, tokens or capabilities.
                    row['evidence'] = {k: payload[k] for k in ('order_id','draft_version','sku_id','quantity','operation','code','reason','version','ticket_id','mutation_id') if k in payload and isinstance(payload[k], (str,int,float,bool,type(None)))}
            return {'rows': rows, 'total': total, 'limit': limit, 'offset': offset, 'has_more': offset + len(rows) < total}

    def order(self, order_id):
        with self.snapshot() as conn:
            order = conn.execute('SELECT * FROM orders WHERE order_id=?', (order_id,)).fetchone()
            if order is None:
                return None
            receipt = self.engine._receipt(conn, order)
            # Order receipt uses the existing structured engine contract, never a parallel renderer of financial data.
            changes = []
            for line in receipt['lines']:
                stock = conn.execute('SELECT source_units,available_units,snapshot_date FROM inventory WHERE distributor_id=? AND sku_id=?', (order['distributor_id'], line['sku_id'])).fetchone()
                history = self.rows(conn, '''SELECT o.order_id,l.quantity,a.event_id FROM orders o
                    JOIN order_lines l USING(order_id) LEFT JOIN audit_events a ON a.kind='order_reserved'
                    AND a.session_id=o.session_id AND json_extract(a.payload_json,'$.order_id')=o.order_id
                    WHERE o.distributor_id=? AND l.sku_id=? ORDER BY a.event_id''', (order['distributor_id'], line['sku_id']))
                ids = [h['order_id'] for h in history]
                complete = bool(stock and all(h['event_id'] is not None for h in history) and len(set(ids)) == len(ids)
                                and stock['source_units'] - sum(h['quantity'] for h in history) == stock['available_units'])
                prior = next((sum(h['quantity'] for h in history[:i]) for i,h in enumerate(history) if h['order_id'] == order_id), None)
                before = stock['source_units'] - prior if complete and prior is not None else None
                changes.append({'sku_id': line['sku_id'], 'product_name': line['product_name'],
                    'reserved_quantity': line['quantity'], 'previous_availability': before,
                    'remaining_after_order': before-line['quantity'] if before is not None else None,
                    'current_availability': stock['available_units'] if stock else None,
                    'balance_evidence': 'Reconstructed from source stock and complete, reconciled reservation audit history' if before is not None else 'Historical balances unavailable; reservation history does not fully reconcile'})
            audit = conn.execute("SELECT event_id FROM audit_events WHERE session_id=? AND kind='order_reserved' AND json_extract(payload_json,'$.order_id')=?", (order['session_id'], order_id)).fetchone()
            return {'receipt': receipt, 'inventory_changes': changes, 'database_evidence': {
                'order_record_inserted': True, 'order_lines_inserted': len(receipt['lines']),
                'inventory_reconciled': all(c['previous_availability'] is not None for c in changes),
                'audit_event_recorded': bool(audit), 'audit_event_id': audit['event_id'] if audit else None}}

    def retailer(self, retailer_id):
        with self.snapshot() as conn:
            profile = conn.execute('''SELECT r.retailer_id,r.contact_id,r.name,r.distributor_id,r.data_json,
                p.language,p.calling_window,p.preferred_brands,p.frequency_days,p.typical_order_value_paise,p.cross_sell_hint,p.do_not_call
                FROM retailers r JOIN preferences p USING(retailer_id) WHERE retailer_id=?''', (retailer_id,)).fetchone()
            if profile is None:
                return None
            profile = dict(profile)
            source = json.loads(profile.pop('data_json'))
            profile['location'] = {key: source.get(key) for key in ('City','State','Outlet_Type','Retailer_Segment')}
            history = self.rows(conn, '''SELECT h.sku_id,p.name,p.pack_size,p.selling_unit,h.order_date,h.last_quantity,
                h.previous_quantity,h.average_monthly_quantity FROM purchase_history h JOIN products p USING(sku_id)
                WHERE retailer_id=? ORDER BY h.order_date DESC,h.sku_id LIMIT 30''', (retailer_id,))
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            memory = self.rows(conn, "SELECT memory_id,key,value,version,created_at,expires_at FROM retailer_memory WHERE retailer_id=? AND status='active' AND expires_at>? LIMIT 20", (retailer_id, self.engine.clock.now().isoformat())) if 'retailer_memory' in tables else []
            reservations = self.rows(conn, 'SELECT order_id,total_paise,created_at,status FROM orders WHERE retailer_id=? ORDER BY rowid DESC LIMIT 20', (retailer_id,))
            return {'profile': profile, 'purchase_history': history, 'captured_reservations': reservations, 'confirmed_memory': memory,
                    'shop_stock': 'Unknown; distributor inventory is not retailer shop stock'}

    def exceptions(self, *, limit=50, offset=0):
        with self.snapshot() as conn:
            has_attempts=conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbound_attempts'").fetchone()
            callback_status="CASE WHEN c.status='cancelled' THEN 'cancelled' WHEN EXISTS (SELECT 1 FROM outbound_attempts a WHERE a.callback_id=c.callback_id) THEN 'attempted' ELSE c.status END" if has_attempts else 'c.status'
            sql = '''SELECT ticket_id AS record_id,retailer_id,'escalation' AS record_type,kind,detail,status,created_at,NULL AS due_at FROM escalations
                UNION ALL SELECT c.callback_id,c.retailer_id,'callback','consented_callback',NULL,''' + callback_status + ''',c.confirmed_at,c.due_at FROM callbacks c
                UNION ALL SELECT insight_id,retailer_id,'market_feedback','retailer_reported',detail,'recorded',created_at,NULL FROM insights'''
            total = conn.execute('SELECT COUNT(*) FROM (' + sql + ')').fetchone()[0]
            rows = self.rows(conn, 'SELECT * FROM (' + sql + ') ORDER BY created_at DESC,record_id LIMIT ? OFFSET ?', (limit, offset))
            return {'rows': rows, 'total': total, 'offset': offset, 'limit': limit, 'has_more': offset + len(rows) < total}

    def scenarios(self):
        with self.snapshot() as conn:
            return self.rows(conn, 'SELECT scenario_id,name,setup,expected_behaviour,pass_criteria FROM call_scenarios ORDER BY scenario_id LIMIT 30')
