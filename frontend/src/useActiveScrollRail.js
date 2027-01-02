import {useEffect,useRef} from 'react';

// Reveal automatically advanced workflow tabs without scrolling the entire
// page, moving focus, or changing the employee's current form.
export function useActiveScrollRail(activeKey) {
  const rail=useRef(null);
  useEffect(()=>{
    const element=rail.current;
    const active=element?.querySelector('[aria-selected="true"],[aria-current="step"]');
    if(!element||!active)return;
    const frame=element.getBoundingClientRect(), tab=active.getBoundingClientRect();
    if(tab.left<frame.left+2)element.scrollLeft+=tab.left-frame.left-2;
    else if(tab.right>frame.right-2)element.scrollLeft+=tab.right-frame.right+2;
  },[activeKey]);
  return rail;
}
