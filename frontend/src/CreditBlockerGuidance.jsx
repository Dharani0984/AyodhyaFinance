import React from 'react';

// Presentation only: callers pass existing workflow/validation blockers.
export default function CreditBlockerGuidance({items=[],onNavigateStep}){
  if(!items.length)return null;
  return <section className="panel credit-blocker-guidance" aria-label="Credit blockers">
    <div className="section-title"><h3>Action required</h3><span className="checklist-status in_progress">{items.length} pending</span></div>
    {items.map((item,index)=><article className="credit-blocker-row" key={item.key||index}>
      <strong>{item.title}</strong><p>{item.why}</p><small>Next action: {item.action}</small><small>Owner: {item.owner}</small>
      {item.field?<a href={'#'+item.field} onClick={event=>{event.preventDefault();const field=document.getElementById(item.field);field?.scrollIntoView?.({block:'center'});field?.focus();}}>Go to {item.linkLabel||item.title}</a>:item.step?<button type="button" className="secondary" onClick={()=>onNavigateStep?.(item.step)}>Open {item.step}</button>:null}
    </article>)}
  </section>;
}
