// Keep the call desk, recorder and audio element mounted across every view.
export class Navigation {
  constructor(onPage) {
    this.page='desk'; this.active=false; this.onPage=onPage;
    document.querySelectorAll('.nav-item').forEach(button=>button.addEventListener('click',()=>this.open(button.dataset.page)));
    document.querySelector('.brand').addEventListener('click',event=>{event.preventDefault();this.open('desk');});
    document.querySelectorAll('[data-register]').forEach(button=>button.addEventListener('click',()=>{
      document.querySelectorAll('[data-register]').forEach(item=>{const selected=item===button;item.classList.toggle('selected',selected);item.setAttribute('aria-selected',String(selected));document.getElementById(`register-${item.dataset.register}`).hidden=!selected;});
    }));
  }
  call(active) { this.active=Boolean(active);document.body.classList.toggle('call-active',this.active);this.render(); }
  open(page) { this.page=page;this.render();this.onPage?.(page); }
  render() {
    document.body.dataset.page=this.page;
    for(const name of ['desk','queue','ledger','system']) document.getElementById(`${name}-page`).hidden=name!==this.page && !(name==='desk' && this.active);
    document.querySelectorAll('.nav-item').forEach(button=>{const selected=button.dataset.page===this.page;button.classList.toggle('selected',selected);if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});
  }
}
