import {$,el,table,button,description,money,date} from './dom.js';

const notes={orders:'Confirmed synthetic orders. Stock is reserved, not delivered.',inventory:'Distributor inventory, not retailer shop stock. Reserved = source stock − current availability.',retailers:'Supplied profiles and preferences. Open a record for purchase summaries and confirmed memory.',exceptions:'Simulated tickets, consented callbacks and retailer-reported market feedback. No actual handoff.',events:'Sanitized database audit evidence. Rejected and proposed operations are not committed transactions.'};
export class Ledger {
  constructor(reads,receipts,selectRetailer){
    this.reads=reads;this.receipts=receipts;this.selectRetailer=selectRetailer;this.kind='orders';this.offset=0;this.rows=[];
    document.querySelectorAll('[data-ledger]').forEach(b=>b.addEventListener('click',()=>{this.kind=b.dataset.ledger;this.offset=0;document.querySelectorAll('[data-ledger]').forEach(item=>{const chosen=item===b;item.classList.toggle('selected',chosen);item.setAttribute('aria-selected',String(chosen));});this.refresh();}));
    $('refresh-ledger').addEventListener('click',()=>this.refresh());$('ledger-search').addEventListener('input',()=>this.render());
    $('ledger-distributor').addEventListener('change',()=>{this.offset=0;this.refresh();});
    $('ledger-prev').addEventListener('click',()=>{this.offset=Math.max(0,this.offset-50);this.refresh();});
    $('ledger-next').addEventListener('click',()=>{this.offset+=50;this.refresh();});
  }
  async refresh(){
    const kind=this.kind;const params=new URLSearchParams({limit:50,offset:this.offset,distributor:$('ledger-distributor').value});
    $('ledger-note').textContent=notes[kind];$('ledger-distributor').disabled=kind==='exceptions';
    $('ledger-content').replaceChildren(el('p','Reading SQLite…','empty-copy'));
    try{const data=await this.reads.get('ledger',`/api/demo/${kind}?${params}`);if(this.kind!==kind)return;this.rows=data.rows;this.data=data;this.render();}
    catch(error){if(error.name!=='AbortError')$('ledger-content').replaceChildren(el('p',error.message,'data-error'));}
  }
  render(){
    if(!this.data)return;
    const search=$('ledger-search').value.toLowerCase(),rows=this.rows.filter(r=>JSON.stringify(r).toLowerCase().includes(search));
    const specs={
      orders:[['Order / recorded','Retailer','Distributor','Value','Status','Record'],r=>[description(r.order_id,date(r.created_at)),description(r.name,r.retailer_id),r.distributor_id,money(r.total_paise),`${r.confirmation_status} / ${r.status}`,button('Receipt ↗',()=>this.receipts.open(r.order_id))]],
      inventory:[['Distributor','SKU / product','Unit / MOQ','Source','Reserved','Available','Snapshot'],r=>[r.distributor_id,description(`${r.sku_id} · ${r.name}`,r.pack_size),`${r.selling_unit} / ${r.moq_units}`,r.source_units,r.reserved_units,r.available_units,r.snapshot_date]],
      retailers:[['Retailer','Distributor','Language','Window','Cadence','Contact','Profile'],r=>[description(r.name,r.retailer_id),r.distributor_id,r.language,r.calling_window+' IST',r.frequency_days+' days',r.do_not_call?'Do not call':r.contact_id,button('Open profile ↗',()=>this.profile(r.retailer_id))]],
      exceptions:[['Record','Retailer','Type / status','Detail','Due / recorded'],r=>[r.record_id,r.retailer_id,description(r.record_type,r.status),r.detail||'Consent recorded',description(r.due_at?date(r.due_at):'—',date(r.created_at))]],
      events:[['Event','Retailer','Operation','Evidence','Recorded'],r=>[r.event_id,r.retailer_id,r.kind,el('span',JSON.stringify(r.evidence),'mono'),date(r.created_at)]]
    };
    const [headings,values]=specs[this.kind];$('ledger-content').replaceChildren(table(headings,rows.map(values)));
    $('ledger-count').textContent=`${rows.length} shown / ${this.data.total} records${search?' · search applies to this page':''}`;
    $('ledger-page-label').textContent=`Page ${Math.floor(this.data.offset/50)+1}`;$('ledger-prev').disabled=this.data.offset===0;$('ledger-next').disabled=!this.data.has_more;
  }
  async profile(id){
    // Profile inspection uses the context register, keeping voice controls intact.
    await this.selectRetailer(null,id,true);
  }
}
