export const $=id=>document.getElementById(id);
export function el(tag,text='',className='') {const node=document.createElement(tag);node.textContent=text;node.className=className;return node;}
export const money=paise=>paise==null?'Unavailable':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(paise/100);
export const date=value=>value?new Date(value).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hour12:false})+' IST':'—';
export const button=(text,action)=>{const node=el('button',text,'quiet-button');node.addEventListener('click',action);return node;};
export function table(headings,rows) {
  const node=el('table'),thead=el('thead'),header=el('tr'),body=el('tbody');
  headings.forEach(label=>{const th=el('th',label);th.scope='col';header.append(th);});thead.append(header);
  for(const values of rows){const row=el('tr');for(const value of values){const cell=el('td');if(value instanceof Node)cell.append(value);else cell.textContent=value??'—';row.append(cell);}body.append(row);}
  if(!rows.length){const row=el('tr'),cell=el('td','No records to display.','empty-copy');cell.colSpan=headings.length;row.append(cell);body.append(row);}
  node.append(thead,body);return node;
}
export function detail(label,text){const node=el('details');node.append(el('summary',label),el('p',text));return node;}
export function description(title,sub){const node=el('div');node.append(el('span',title),el('small',sub));return node;}
export function download(name,value){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}

// Each projection owns its cancellation key. Outdated reads never overwrite newer UI.
export class Reads {
  constructor(){this.pending=new Map();}
  async get(key,url){
    this.pending.get(key)?.abort();const controller=new AbortController();this.pending.set(key,controller);
    try{const response=await fetch(url,{signal:controller.signal});if(!response.ok)throw new Error('Database view unavailable. Retry the refresh.');const data=await response.json();if(this.pending.get(key)!==controller)throw new DOMException('Superseded','AbortError');return data;}
    finally{if(this.pending.get(key)===controller)this.pending.delete(key);}
  }
  cancel(key){this.pending.get(key)?.abort();this.pending.delete(key);}
}
