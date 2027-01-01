import React, {useState} from 'react';
import { Home, Layers, ChartNoAxesColumn } from 'lucide-react';

/** Module shortcuts use the same role-filtered routes as the existing sidebar.
 * Unimplemented modules aren't advertised or linked to a dummy workspace. */
export default function EnterpriseNavbar({items=[], page, onNavigate}) {
  const modules=[
    {id:'dashboard',label:'Overview',Icon:Home,target:'dashboard'},
    {id:'applications',label:'LOS',Icon:Layers,target:'register'},
    {id:'reports',label:'Reports',Icon:ChartNoAxesColumn,target:'register'},
  ].filter(item=>items.some(nav=>nav.id===item.id));
  const [registerShortcut,setRegisterShortcut]=useState('applications');
  const active=page==='dashboard'?'dashboard':page==='register'?registerShortcut:'applications';
  return <nav className="enterprise-module-nav" aria-label="Module navigation">
    {modules.map(({id,label,Icon,target})=><button key={id} type="button" className={id===active?'is-active':''}
      aria-current={id===active?'page':undefined} onClick={()=>{if(onNavigate?.(target)!==false && target==='register')setRegisterShortcut(id);}}>
      <Icon size={19} aria-hidden="true"/><span>{label}</span>
    </button>)}
  </nav>;
}
