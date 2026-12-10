import {$,el,table,button,description,money,date,download} from './dom.js';

export class Receipts {
  constructor(reads){
    this.reads=reads;this.records=new Map();this.ids=new Set();this.epoch=0;
    $('print-receipt').addEventListener('click',()=>window.print());
    $('download-receipt').addEventListener('click',()=>{if(this.opened)download(`${this.opened.receipt.order_id}.json`,this.opened);});
    $('view-receipt-json').addEventListener('click',()=>{$('receipt-json').hidden=!$('receipt-json').hidden;});
    $('latest-receipt').addEventListener('click',()=>{if(this.latest)this.open(this.latest);});
  }
  begin(){this.epoch++;this.ids.clear();$('live-receipts').replaceChildren();}
  async capture(id,epoch=this.epoch){
    if(this.ids.has(id))return;
    const data=await this.reads.get('capture:'+id,`/api/demo/orders/${encodeURIComponent(id)}`);
    if(epoch!==this.epoch)return;
    this.records.set(id,data);this.ids.add(id);this.latest=id;
    const box=el('section','','receipt-link'),info=el('div');
    info.append(el('strong',`Recorded · ${money(data.receipt.total_paise)}`),el('small',id));
    box.append(info,button('View receipt ↗',()=>this.open(id)));
    const proof=el('div','','inline-proof');
    proof.append(el('p','COMMITTED INVENTORY / '+data.receipt.distributor_id,'section-index'));
    for(const change of data.inventory_changes)proof.append(el('p',`${change.sku_id}: ${change.previous_availability??'unknown'} − ${change.reserved_quantity} → ${change.remaining_after_order??'unknown'} ${change.previous_availability==null?'(historical balance unavailable)':'after this order'}`));
    proof.append(el('small','Actual committed reservation. Current balances are in the receipt.'));
    $('live-receipts').append(box,proof);this.headline(data);
  }
  headline(data){this.latest=data.receipt.order_id;$('transaction-headline').textContent=`Order recorded · ${money(data.receipt.total_paise)}`;$('transaction-detail').textContent=`${data.receipt.retailer_id} / ${data.receipt.distributor_id} · ${data.receipt.lines.length} inventory ${data.receipt.lines.length===1?'record':'records'} reserved`;$('latest-receipt').disabled=false;}
  async open(id){
    $('receipt-dialog').show();$('receipt-content').replaceChildren(el('p','Retrieving the committed record…','empty-copy'));$('receipt-json').hidden=true;this.opened=null;
    for(const key of ['print-receipt','download-receipt','view-receipt-json'])$(key).disabled=true;
    try{const data=await this.reads.get('receipt',`/api/demo/orders/${encodeURIComponent(id)}`);this.opened=data;this.records.set(id,data);this.render(data);for(const key of ['print-receipt','download-receipt','view-receipt-json'])$(key).disabled=false;}
    catch(error){if(error.name!=='AbortError')$('receipt-content').replaceChildren(el('p',error.message,'data-error'));}
  }
  render(data){
    const r=data.receipt,paper=el('article','','receipt-paper'),title=el('header','','receipt-title');
    title.append(el('p','MARICO / RETAIL DESK','eyebrow'),el('h2','Order record'),el('small','SYNTHETIC RESERVATION · NOT A TAX INVOICE'));paper.append(title);
    const meta=el('div','','receipt-meta');
    for(const text of [`REFERENCE / ${r.order_id}`,`RETAILER / ${r.retailer_id}`,`DISTRIBUTOR / ${r.distributor_id}`,`RECORDED / ${date(r.created_at)}`,`DRAFT / v${r.draft_version}`,`STATUS / ${r.confirmation_status} · ${r.status}`])meta.append(el('div',text));paper.append(meta);
    paper.append(table(['SKU / product','Unit','Qty','Billing price','Line total'],r.lines.map(line=>[description(`${line.sku_id} · ${line.product_name}`,line.pack_size),line.selling_unit,line.quantity,money(line.unit_price_paise),money(line.line_total_paise)])));
    const total=el('div','','receipt-total');total.append(el('span','Total order value'),el('strong',money(r.total_paise)));paper.append(total);
    paper.append(el('p',r.fulfilment_note+' No real OMS integration or delivery commitment.','receipt-disclaimer'));
    const proof=el('section','','inventory-proof');proof.append(el('h3','The database changed.'));
    proof.append(table(['Stock record','Before','Reserved','After this order','Current'],data.inventory_changes.map(c=>[c.sku_id,c.previous_availability??'Unavailable',`−${c.reserved_quantity}`,c.remaining_after_order??'Unavailable',c.current_availability??'Unavailable'])));
    for(const c of data.inventory_changes)proof.append(el('p',`${c.sku_id}: ${c.balance_evidence}.`,'receipt-disclaimer'));
    const evidence=data.database_evidence,checks=el('div','','proof-checks');
    for(const [ok,label] of [[evidence.order_record_inserted,'Order inserted'],[evidence.order_lines_inserted>0,`${evidence.order_lines_inserted} order lines`],[evidence.inventory_reconciled,'Inventory reconciled'],[evidence.audit_event_recorded,'Audit event recorded']])checks.append(el('span',`${ok?'✓':'?'} ${label}`));
    proof.append(checks);paper.append(proof);$('receipt-content').replaceChildren(paper);$('receipt-json').textContent=JSON.stringify(data,null,2);
  }
}
