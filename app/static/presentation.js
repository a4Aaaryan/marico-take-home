// Recalculate after playback controls or supporting panels change the available
// transcript height. Layout only: acknowledgement still requires presented().
export function fitReply(node) {
  const transcript=node?.closest('#conversation');
  if(!transcript?.getClientRects().length || !node.getClientRects().length)return;
  document.body.classList.remove('review-expanded');
  const style=getComputedStyle(node),container=getComputedStyle(transcript);
  const pixels=value=>Number.parseFloat(value)||0;
  const required=Math.ceil(node.getBoundingClientRect().height+pixels(style.marginTop)+pixels(style.marginBottom)+
    pixels(container.paddingTop)+pixels(container.paddingBottom)+2);
  if(required>transcript.clientHeight){
    document.body.classList.add('review-expanded');document.body.style.setProperty('--review-height',`${required}px`);
  }
  transcript.scrollTop=transcript.scrollHeight;
}

// Shared UI visibility guard; never acknowledge a detached/hidden response.
export function presented(node) {
  if(document.hidden || !node?.isConnected || !node.getClientRects().length || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
  for(let parent=node;parent;parent=parent.parentElement) {
    const style=getComputedStyle(parent);
    if(style.visibility!=='visible' || Number(style.opacity)===0 || style.display==='none') return false;
  }
  const transcript=node.closest('#conversation'),rect=node.getBoundingClientRect();
  if(transcript){const bounds=transcript.getBoundingClientRect();if(rect.top<bounds.top-1||rect.bottom>bounds.bottom+1)return false;}
  // Non-modal operator drawers must not count as showing an obscured review.
  if(document.querySelector('dialog[open]')){
    const x=Math.min(innerWidth-1,Math.max(1,rect.right-2)),y=Math.min(innerHeight-1,Math.max(1,rect.top+rect.height/2));
    const hit=document.elementFromPoint(x,y);if(!hit||!node.contains(hit))return false;
  }
  return true;
}
