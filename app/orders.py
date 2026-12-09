"""Scoped, persistent order core. No model, network, speech or arbitrary SQL tools.

The browser's eventual playback event is a demo-client signal, not production
attestation. Diagnostic phrase assent and source-bound live semantic approval
share the same independent transaction, readback and stock validation gate.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import secrets
from pathlib import Path
from uuid import uuid4

from app.clock import SimulationClock
from app.assent import confirmation_assent
from app.contracts import Cart, CartEdit, CartLine, ConfirmationEvidence, OrderSummary, State, SummaryPlayback
from app.database import connection
from app.order_schema import migrate_orders
from app.rendering import summary_text
from app.workbook import json_text
from app.languages import pipeline_available
from app.turn_execution import transaction_admission


class OrderError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _rupees(paise: int) -> str:
    return f"INR {paise // 100}.{paise % 100:02d}"


class OrderEngine:
    def __init__(self, database: str | Path, clock: SimulationClock):
        self.database = Path(database)
        self.clock = clock
        migrate_orders(self.database)
        with connection(self.database) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS displayed_order_reviews (session_id TEXT PRIMARY KEY REFERENCES sessions(session_id), playback_json TEXT NOT NULL, acknowledged_at TEXT NOT NULL)')

    @contextmanager
    def _transaction(self):
        with transaction_admission(), connection(self.database) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def _session(self, conn, token: str, *, private: bool = True):
        if not isinstance(token,str) or len(token)>200:
            raise OrderError("INVALID_SESSION", "Unknown session")
        row = conn.execute("SELECT s.*, r.distributor_id AS mapped_distributor FROM sessions s JOIN retailers r USING(retailer_id) WHERE token_hash=?", (_hash(token),)).fetchone()
        if row is None:
            raise OrderError("INVALID_SESSION", "Unknown session")
        if row["distributor_id"] != row["mapped_distributor"]:
            raise OrderError("MAPPING_CHANGED", "Retailer mapping changed; start a new verified session")
        if private and not row["verified"]:
            raise OrderError("IDENTITY_REQUIRED", "Verify the answering retailer before accessing private tools")
        return row

    def _active(self, session):
        if not session["permission"]:
            raise OrderError("PERMISSION_REQUIRED", "Ask permission to continue before building an order")
        if session["state"] == State.CLOSED:
            raise OrderError("SESSION_CLOSED", "This session is closed")

    def _audit(self, conn, session, kind: str, payload: dict | None = None):
        conn.execute("INSERT INTO audit_events(session_id,retailer_id,kind,payload_json,created_at) VALUES (?,?,?,?,?)", (session["session_id"],session["retailer_id"],kind,json_text(payload or {}),self.clock.now().isoformat()))

    @staticmethod
    def _outbound(session):
        if 'mode' in session.keys() and session['mode']!='outbound':
            raise OrderError('INBOUND_READ_ONLY','Inbound assistance cannot change orders, stock, callbacks or preferences')

    def _invalidate(self, conn, session, reason: str):
        conn.execute('DELETE FROM displayed_order_reviews WHERE session_id=?', (session['session_id'],))
        if session["state"] != State.CLOSED:
            conn.execute("UPDATE sessions SET state=?, generation=generation+1, summary_json=NULL, summary_completed_at=NULL WHERE session_id=?", (State.DISCOVERY,session["session_id"]))
            self._audit(conn, session, "summary_invalidated", {"reason":reason})

    def open_session(self, contact_id: str, *, admission=None) -> dict:
        """Trusted simulator selects a contact; spoken IDs cannot change ownership."""
        with self._transaction() as conn:
            retailer = conn.execute("SELECT r.*,p.calling_window,p.do_not_call FROM retailers r JOIN preferences p USING(retailer_id) WHERE contact_id=?", (contact_id,)).fetchone()
            if retailer is None:
                raise OrderError("UNKNOWN_CONTACT", "Unknown simulated contact")
            if retailer["do_not_call"]:
                raise OrderError("DO_NOT_CALL", "Outbound calling is disabled for this retailer")
            outside_allowed=admission.check(conn,retailer) if admission is not None else False
            now = self.clock.now()
            start, end = retailer["calling_window"].split("-")
            if not start <= now.strftime("%H:%M") < end and not outside_allowed:
                raise OrderError("OUTSIDE_WINDOW", "Outside the preferred calling window")
            sid, token = uuid4().hex, secrets.token_urlsafe(32)
            conn.execute("INSERT INTO sessions(session_id,token_hash,retailer_id,distributor_id,state,created_at) VALUES (?,?,?,?,?,?)", (sid,_hash(token),retailer["retailer_id"],retailer["distributor_id"],State.IDENTITY,now.isoformat()))
            conn.execute("INSERT INTO drafts(session_id) VALUES (?)", (sid,))
            if admission is not None:
                admission.record(conn,retailer,sid)
            return {"session_id":sid,"token":token,"state":State.IDENTITY,"retailer_name":retailer["name"]}

    def verify_identity(self, token: str, *, matches: bool) -> State:
        if type(matches) is not bool:
            raise OrderError("INVALID_IDENTITY_RESULT", "An explicit identity result is required")
        with self._transaction() as conn:
            s = self._session(conn, token, private=False)
            if s["state"] != State.IDENTITY:
                raise OrderError("INVALID_STATE", "Identity can be resolved only once at the start")
            state = State.PERMISSION if matches else State.CLOSED
            conn.execute("UPDATE sessions SET verified=?,state=?,closed_reason=? WHERE session_id=?", (int(matches),state,None if matches else "wrong_retailer",s["session_id"]))
            self._audit(conn, s, "identity_verified" if matches else "wrong_retailer")
            return state

    def grant_permission(self, token: str, *, agrees: bool) -> State:
        if type(agrees) is not bool:
            raise OrderError("INVALID_PERMISSION_RESULT", "An explicit permission result is required")
        with self._transaction() as conn:
            s = self._session(conn, token)
            if s["state"] != State.PERMISSION:
                raise OrderError("INVALID_STATE", "Permission follows identity verification")
            state = State.DISCOVERY if agrees else State.CLOSED
            conn.execute("UPDATE sessions SET permission=?,state=?,closed_reason=? WHERE session_id=?", (int(agrees),state,None if agrees else "permission_declined",s["session_id"]))
            self._audit(conn, s, "permission_granted" if agrees else "permission_declined")
            return state

    def catalogue(self, token: str) -> list[dict]:
        with connection(self.database) as conn:
            s = self._session(conn, token)
            self._active(s)
            rows=[dict(r) for r in conn.execute("SELECT p.sku_id,p.brand,p.name,p.pack_size,p.selling_unit,p.billing_price_paise,p.moq_units,p.data_json,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE i.distributor_id=? ORDER BY p.sku_id", (s["distributor_id"],))]
            for row in rows: row['category']=json.loads(row.pop('data_json')).get('Category','')
            return rows

    def _cart(self, conn, session_id: str) -> Cart:
        version = conn.execute("SELECT version FROM drafts WHERE session_id=?", (session_id,)).fetchone()[0]
        lines = [CartLine(sku_id=r["sku_id"],product_name=r["name"],pack_size=r["pack_size"],selling_unit=r["selling_unit"],quantity=r["quantity"],unit_price_paise=r["unit_price_paise"],line_total_paise=r["quantity"]*r["unit_price_paise"]) for r in conn.execute("SELECT l.*,p.name,p.pack_size,p.selling_unit FROM draft_lines l JOIN products p USING(sku_id) WHERE session_id=? ORDER BY sku_id", (session_id,))]
        return Cart(version=version,lines=lines,total_paise=sum(l.line_total_paise for l in lines))

    def cart(self, token: str) -> Cart:
        with connection(self.database) as conn:
            conn.execute("BEGIN")
            return self._cart(conn, self._session(conn, token)["session_id"])

    def edit_cart(self, token: str, edit: CartEdit, *, source_input_id=None) -> Cart:
        if not isinstance(edit, CartEdit):
            raise TypeError("Use a validated CartEdit")
        error = None
        with self._transaction() as conn:
            s = self._session(conn, token)
            self._outbound(s)
            self._active(s)
            # Even a rejected correction invalidates previous assent/readback.
            self._invalidate(conn, s, "cart_edit")
            try:
                product = conn.execute("SELECT p.*,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE p.sku_id=? AND i.distributor_id=?", (edit.sku_id,s["distributor_id"])).fetchone()
                if product is None:
                    raise OrderError("UNKNOWN_SKU", "Resolve an exact catalogue SKU first")
                if edit.unit not in {"sellable_unit",product["selling_unit"]}:
                    raise OrderError("UNIT_CLARIFICATION_REQUIRED", "Confirm quantity in the selected SKU's sellable units; box/litre conversions are not inferred")
                old = conn.execute("SELECT quantity FROM draft_lines WHERE session_id=? AND sku_id=?", (s["session_id"],edit.sku_id)).fetchone()
                before_version=self._cart(conn,s['session_id']).version
                if edit.operation == "remove":
                    if not old:
                        raise OrderError("ITEM_NOT_IN_CART", "This SKU is not in the draft")
                    conn.execute("DELETE FROM draft_lines WHERE session_id=? AND sku_id=?", (s["session_id"],edit.sku_id))
                else:
                    quantity = edit.quantity + (old["quantity"] if old and edit.operation == "add" else 0)
                    if quantity < product["moq_units"]:
                        raise OrderError("BELOW_MOQ", "Quantity is below the catalogue minimum")
                    if quantity > product["available_units"]:
                        raise OrderError("INSUFFICIENT_STOCK", f"Only {product['available_units']} sellable units are available")
                    conn.execute("INSERT INTO draft_lines VALUES (?,?,?,?) ON CONFLICT(session_id,sku_id) DO UPDATE SET quantity=excluded.quantity,unit_price_paise=excluded.unit_price_paise", (s["session_id"],edit.sku_id,quantity,product["billing_price_paise"]))
                conn.execute("UPDATE drafts SET version=version+1 WHERE session_id=?", (s["session_id"],))
                updated=self._cart(conn,s['session_id'])
                self._audit(conn,s,'cart_edited',{
                    'mutation_id':uuid4().hex,'event':'CART_UPDATED','source_input_id':source_input_id,
                    **edit.model_dump(),'product_name':product['name'],'pack_size':product['pack_size'],
                    'previous_quantity':old['quantity'] if old else 0,'requested_quantity':edit.quantity,
                    'new_quantity':0 if edit.operation=='remove' else quantity,
                    'unit_price_paise':product['billing_price_paise'],
                    'cart_version_before':before_version,'cart_version':updated.version,
                    'cart_total_paise':updated.total_paise,'order_committed':False})
            except OrderError as exc:
                error = exc
                self._audit(conn, s, "cart_edit_rejected", {"code":exc.code})
            cart = self._cart(conn, s["session_id"])
        if error:
            raise error
        return cart

    def prepare_summary(self, token: str, *, language: str = 'English') -> OrderSummary:
        if not pipeline_available(language):
            raise OrderError('UNSUPPORTED_LANGUAGE','No verified summary template for this language')
        error = None
        summary = None
        with self._transaction() as conn:
            s = self._session(conn, token)
            self._outbound(s)
            self._active(s)
            self._invalidate(conn, s, "new_summary")
            try:
                cart = self._cart(conn,s["session_id"])
                if not cart.lines:
                    raise OrderError("EMPTY_CART", "There is no order to confirm")
                changed = False
                for line in cart.lines:
                    p = conn.execute("SELECT p.*,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE sku_id=? AND distributor_id=?", (line.sku_id,s["distributor_id"])).fetchone()
                    if line.quantity > p["available_units"]:
                        raise OrderError("INSUFFICIENT_STOCK", "Available stock changed; revise the draft before readback")
                    if line.quantity < p["moq_units"]:
                        raise OrderError("BELOW_MOQ", "Minimum quantity changed; revise the draft")
                    changed = changed or line.unit_price_paise != p["billing_price_paise"]
                if changed:
                    conn.execute("UPDATE draft_lines SET unit_price_paise=(SELECT billing_price_paise FROM products p WHERE p.sku_id=draft_lines.sku_id) WHERE session_id=?", (s["session_id"],))
                    conn.execute("UPDATE drafts SET version=version+1 WHERE session_id=?", (s["session_id"],))
                    cart = self._cart(conn,s["session_id"])
                generation = conn.execute("SELECT generation FROM sessions WHERE session_id=?", (s["session_id"],)).fetchone()[0]
                playback = SummaryPlayback(version=cart.version,utterance_id=uuid4().hex,generation=generation)
                text = summary_text(cart,language)
                summary = OrderSummary(playback=playback,cart=cart,text=text)
                conn.execute("UPDATE sessions SET state=?,summary_json=?,summary_completed_at=NULL WHERE session_id=?", (State.SUMMARY_PLAYING,summary.model_dump_json(),s["session_id"]))
                self._audit(conn,s,"summary_prepared",playback.model_dump())
            except OrderError as exc:
                error = exc
        if error:
            raise error
        return summary

    def playback_finished(self, token: str, event: SummaryPlayback) -> bool:
        with self._transaction() as conn:
            s = self._session(conn,token)
            summary = OrderSummary.model_validate_json(s["summary_json"]) if s["summary_json"] else None
            displayed = conn.execute('SELECT 1 FROM displayed_order_reviews WHERE session_id=? AND playback_json=?', (s['session_id'], event.model_dump_json())).fetchone()
            if s["state"] not in ({State.SUMMARY_PLAYING, State.AWAITING_CONFIRMATION} if displayed else {State.SUMMARY_PLAYING}) or not summary or summary.playback != event or summary.cart.version != self._cart(conn,s["session_id"]).version:
                self._audit(conn,s,"playback_event_rejected")
                return False
            conn.execute("UPDATE sessions SET state=?,summary_completed_at=? WHERE session_id=?", (State.AWAITING_CONFIRMATION,self.clock.now().isoformat(),s["session_id"]))
            self._audit(conn,s,"summary_playback_completed",event.model_dump())
            return True

    def review_displayed(self, token: str, event: SummaryPlayback) -> bool:
        """Demo-client acknowledgement of the COMPLETE displayed financial review.

        This is a separate review channel, not evidence that audio was heard.
        Approval still needs a later input bound to this exact cart/version.
        """
        with self._transaction() as conn:
            s = self._session(conn, token)
            self._active(s)
            summary = OrderSummary.model_validate_json(s['summary_json']) if s['summary_json'] else None
            if s['state'] not in {State.SUMMARY_PLAYING, State.AWAITING_CONFIRMATION} or not summary or summary.playback != event or summary.cart != self._cart(conn, s['session_id']):
                return False
            now = self.clock.now().isoformat()
            conn.execute('INSERT OR REPLACE INTO displayed_order_reviews VALUES (?,?,?)', (s['session_id'], event.model_dump_json(), now))
            conn.execute('UPDATE sessions SET state=?,summary_completed_at=? WHERE session_id=?', (State.AWAITING_CONFIRMATION, now, s['session_id']))
            self._audit(conn, s, 'complete_order_review_displayed', event.model_dump())
            return True

    def cancel_playback(self, token: str, *, reason: str = "interrupted") -> None:
        if reason not in {"interrupted","stopped","disconnected","unclear_speech"}:
            raise OrderError("INVALID_CANCEL_REASON", "Unknown playback cancellation reason")
        with self._transaction() as conn:
            s = self._session(conn,token)
            self._active(s)
            if reason == 'stopped' and s['state'] == State.AWAITING_CONFIRMATION and conn.execute('SELECT 1 FROM displayed_order_reviews WHERE session_id=?', (s['session_id'],)).fetchone():
                self._audit(conn, s, 'audio_stopped_display_review_preserved')
                return
            self._invalidate(conn,s,reason)

    def confirm(self, token: str, evidence: ConfirmationEvidence) -> dict:
        if not isinstance(evidence,ConfirmationEvidence):
            raise TypeError("Use validated ConfirmationEvidence")
        # Diagnostic assent remains available. Live natural assent additionally
        # needs a controller-recorded decision bound to this input and readback.
        explicit = confirmation_assent(evidence.transcript)
        error = None
        result = None
        with self._transaction() as conn:
            s = self._session(conn,token)
            self._outbound(s)
            if evidence.semantic_decision_id:
                from app.semantic import validated_decision
                explicit=validated_decision(conn,s,evidence.semantic_decision_id,evidence.transcript,
                    scope='order',input_id=evidence.input_id.removeprefix('turn-'),playback=evidence.playback.model_dump())
            existing = conn.execute("SELECT * FROM orders WHERE session_id=? AND draft_version=?", (s["session_id"],evidence.playback.version)).fetchone()
            if existing and explicit:
                original = OrderSummary.model_validate_json(existing["summary_json"])
                if original.playback == evidence.playback:
                    return self._receipt(conn,existing)
            self._active(s)
            try:
                seen = conn.execute("SELECT 1 FROM confirmation_inputs WHERE session_id=? AND input_id=?", (s["session_id"],evidence.input_id)).fetchone()
                if seen:
                    raise OrderError("REPLAYED_INPUT", "A previous utterance cannot provide fresh confirmation for a new summary")
                conn.execute("INSERT INTO confirmation_inputs VALUES (?,?,?,?)", (s["session_id"],evidence.input_id,evidence.playback.model_dump_json(),self.clock.now().isoformat()))
                summary = OrderSummary.model_validate_json(s["summary_json"]) if s["summary_json"] else None
                cart = self._cart(conn,s["session_id"])
                if not explicit:
                    raise OrderError("EXPLICIT_CONFIRMATION_REQUIRED", "Clarify or correct the draft, then read the complete summary again")
                if s["state"] != State.AWAITING_CONFIRMATION or not s["summary_completed_at"] or not summary:
                    raise OrderError("SUMMARY_NOT_COMPLETED", "The complete current summary must finish playing before fresh confirmation")
                if evidence.playback != summary.playback or cart.version != summary.cart.version or cart != summary.cart:
                    raise OrderError("STALE_CONFIRMATION", "Confirmation does not match the current cart and playback")
                if not cart.lines:
                    raise OrderError("EMPTY_CART", "No order to capture")
                for line in cart.lines:
                    p = conn.execute("SELECT p.*,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE sku_id=? AND distributor_id=?", (line.sku_id,s["distributor_id"])).fetchone()
                    if p is None or line.quantity > p["available_units"]:
                        raise OrderError("STOCK_CHANGED", "Stock changed; revise and reconfirm the order")
                    if (line.unit_price_paise,line.product_name,line.pack_size,line.selling_unit) != (p["billing_price_paise"],p["name"],p["pack_size"],p["selling_unit"]) or line.quantity < p["moq_units"]:
                        raise OrderError("CATALOGUE_CHANGED", "Price or SKU details changed; read a fresh summary and reconfirm")
                # Everything below succeeds together or rolls back together.
                for line in cart.lines:
                    updated = conn.execute("UPDATE inventory SET available_units=available_units-? WHERE distributor_id=? AND sku_id=? AND available_units>=?", (line.quantity,s["distributor_id"],line.sku_id,line.quantity))
                    if updated.rowcount != 1:
                        raise RuntimeError("Conditional reservation failed inside locked transaction")
                order_id = "ORD-" + uuid4().hex
                review_channel = 'display' if conn.execute('SELECT 1 FROM displayed_order_reviews WHERE session_id=? AND playback_json=?',(s['session_id'],summary.playback.model_dump_json())).fetchone() else 'audio'
                conn.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?)", (order_id,s["session_id"],cart.version,s["retailer_id"],s["distributor_id"],cart.total_paise,"reserved","confirmed",summary.model_dump_json(),json_text({**evidence.model_dump(),"summary_completed_at":s["summary_completed_at"],"review_channel":review_channel,"received_at":self.clock.now().isoformat()}),self.clock.now().isoformat()))
                for line in cart.lines:
                    conn.execute("INSERT INTO order_lines VALUES (?,?,?,?,?,?,?,?)", (order_id,line.sku_id,line.product_name,line.pack_size,line.selling_unit,line.quantity,line.unit_price_paise,line.line_total_paise))
                conn.execute("UPDATE sessions SET state=?,closed_reason='order_reserved' WHERE session_id=?", (State.CLOSED,s["session_id"]))
                self._audit(conn,s,"order_reserved",{"order_id":order_id,"draft_version":cart.version})
                result = self._receipt(conn,conn.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone())
            except OrderError as exc:
                error = exc
                self._invalidate(conn,s,exc.code)
                self._audit(conn,s,"confirmation_rejected",{"code":exc.code})
        if error:
            raise error
        return result

    def _receipt(self, conn, order) -> dict:
        return {
            "order_id":order["order_id"],"retailer_id":order["retailer_id"],"distributor_id":order["distributor_id"],
            "status":order["status"],"confirmation_status":order["confirmation_status"],
            "total_paise":order["total_paise"],"currency":"INR","created_at":order["created_at"],
            "draft_version":order["draft_version"],
            "lines":[dict(row) for row in conn.execute("SELECT sku_id,product_name,pack_size,selling_unit,quantity,unit_price_paise,line_total_paise FROM order_lines WHERE order_id=? ORDER BY sku_id", (order["order_id"],))],
            "fulfilment_note":"Synthetic order captured and distributor stock reserved; not shipped or delivered.",
        }

    def receipt(self, token: str, order_id: str) -> dict:
        result = None
        with self._transaction() as conn:
            s = self._session(conn,token)
            order = conn.execute("SELECT * FROM orders WHERE order_id=? AND retailer_id=?", (order_id,s["retailer_id"])).fetchone()
            if order:
                result = self._receipt(conn,order)
            else:
                self._audit(conn,s,"order_access_denied",{"code":"ORDER_NOT_FOUND"})
        if result is None:
            raise OrderError("ORDER_NOT_FOUND", "No accessible order with that identifier")
        return result

    def session_state(self, token: str) -> dict:
        with connection(self.database) as conn:
            s = self._session(conn,token,private=False)
            return {"session_id":s["session_id"],"state":s["state"],"verified":bool(s["verified"]),"permission":bool(s["permission"]),'closed_reason':s['closed_reason'],'mode':s['mode'] if 'mode' in s.keys() else 'outbound'}

    def mutation_receipts(self,token,*,source_input_id=None):
        """Durable own-session receipts, committed atomically with each edit."""
        with connection(self.database) as conn:
            s=self._session(conn,token)
            values=[json.loads(row[0]) for row in conn.execute(
                "SELECT payload_json FROM audit_events WHERE session_id=? AND kind='cart_edited' ORDER BY event_id",(s['session_id'],))]
        return [value for value in values if value.get('mutation_id') and (source_input_id is None or value.get('source_input_id')==source_input_id)]

    def recovered_mutations(self,token):
        with connection(self.database) as conn:
            s=self._session(conn,token)
            recovered,resolved=set(),set()
            for row in conn.execute("SELECT kind,payload_json FROM audit_events WHERE session_id=? AND kind IN ('mutation_ack_recovered','increment_reconciled')",(s['session_id'],)):
                payload=json.loads(row['payload_json'])
                (recovered if row['kind']=='mutation_ack_recovered' else resolved).update(payload['mutation_ids'])
        latest={value['sku_id']:value for value in self.mutation_receipts(token)}
        return [value for value in latest.values() if value['mutation_id'] in recovered-resolved]

    def record_mutation_status(self,token,kind,receipts):
        if kind not in {'mutation_ack_recovered','increment_reconciled'}: raise ValueError('Unknown mutation status')
        with self._transaction() as conn:
            s=self._session(conn,token)
            self._audit(conn,s,kind,{'mutation_ids':[value['mutation_id'] for value in receipts]})
