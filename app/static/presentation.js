// Shared UI visibility guard; never acknowledge a detached/hidden response.
export function presented(node) {
  if(document.hidden || !node?.isConnected || !node.getClientRects().length || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
  for(let parent=node;parent;parent=parent.parentElement) {
    const style=getComputedStyle(parent);
    if(style.visibility!=='visible' || Number(style.opacity)===0 || style.display==='none') return false;
  }
  return true;
}
