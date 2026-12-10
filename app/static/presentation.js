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
