// Keep the call desk, recorder and audio element mounted across every view.
export class Navigation {
  constructor(onPage) {
    this.page='desk'; this.active=false; this.onPage=onPage;
    this.support=document.createElement('section');this.support.id='supporting-view';this.support.hidden=true;
    document.querySelector('main').append(this.support);
    for(const id of ['queue-page','ledger-page','system-page','receipt-dialog','diagnostics-dialog','scenarios-dialog'])this.support.append(document.getElementById(id));
    document.addEventListener('desk:inspector',event=>{
      this.inspector=event.detail;
      for(const dialog of this.support.querySelectorAll('dialog[open]'))if(dialog.id!==this.inspector)dialog.close();
      this.render();
      this.revealReview();
      document.querySelector('.overflow-menu').open=false;
    });
    this.support.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('close',()=>{if(this.inspector===dialog.id){this.inspector=null;this.render();}}));
    window.addEventListener('resize',()=>this.revealReview());
    document.querySelectorAll('.nav-item').forEach(button=>button.addEventListener('click',()=>this.open(button.dataset.page)));
    document.querySelector('.brand').addEventListener('click',event=>{event.preventDefault();this.open('desk');});
    document.querySelectorAll('[data-register]').forEach(button=>button.addEventListener('click',()=>{
      document.querySelectorAll('[data-register]').forEach(item=>{const selected=item===button;item.classList.toggle('selected',selected);item.setAttribute('aria-selected',String(selected));document.getElementById(`register-${item.dataset.register}`).hidden=!selected;});
    }));
  }
  call(active) { this.active=Boolean(active);document.body.classList.toggle('call-active',this.active);this.render(); }
  open(page) {
    this.inspector=null;this.support.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
    this.page=page;this.render();this.onPage?.(page);document.querySelector('.overflow-menu').open=false;this.revealReview();
  }
  revealReview(){
    if(!this.active||document.body.dataset.orderState!=='review')return;
    requestAnimationFrame(()=>{
      const transcript=document.getElementById('conversation'),review=transcript.lastElementChild;
      if(!review?.dataset.reviewVersion||review.classList.contains('superseded'))return;
      if(review.scrollHeight+20>transcript.clientHeight){document.body.classList.add('review-expanded');document.body.style.setProperty('--review-height',`${review.scrollHeight+20}px`);}
      transcript.scrollTop=transcript.scrollHeight;
    });
  }
  render() {
    document.body.dataset.page=this.page;
    const supporting=this.page!=='desk'||Boolean(this.inspector);
    document.body.classList.toggle('support-open',this.active&&supporting);
    const parent=this.active?document.querySelector('.side-column'):document.querySelector('main');
    if(this.support.parentElement!==parent)parent.append(this.support);
    this.support.hidden=!supporting;
    document.getElementById('desk-page').hidden=this.page!=='desk'&&!this.active;
    for(const name of ['queue','ledger','system'])document.getElementById(`${name}-page`).hidden=Boolean(this.inspector)||name!==this.page;
    document.querySelectorAll('.nav-item').forEach(button=>{const selected=button.dataset.page===this.page;button.classList.toggle('selected',selected);if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});
  }
}
