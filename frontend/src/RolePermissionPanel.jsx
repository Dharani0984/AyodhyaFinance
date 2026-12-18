import React,{useState} from 'react';
import {ShieldCheck, Building2, CheckCircle2, UsersRound, LockKeyhole, Search} from 'lucide-react';

export const ORG_PERMISSIONS=[
 ['org.branch.read','View branches','See branch master details.'],
 ['org.branch.manage','Manage branches','Create or update branches.'],
 ['org.employee.read','View staff directory','See employees and reporting details.'],
 ['org.employee.manage','Manage employees and teams','Maintain staff and team assignments.'],
 ['org.role.read','View roles','See organization roles and permissions.'],
 ['org.role.manage','Manage roles and permissions','Request role and permission changes.'],
 ['org.bulk.manage','Import master data','Upload organization master records.'],
];
export const SANCTION_PERMISSIONS=[
 ['los.sanction.submit','Prepare & submit sanction','Review the final approved Credit terms and submit the sanction.'],
 ['los.sanction.approve','Approve or reject sanction','Issue the sanction and generate the Sanction Order and KFS upon approval.'],
 ['los.sanction.acceptance','Record customer acceptance','Capture acceptance evidence and advance to Post-Ops.'],
];
export const SINGLE='los.sanction.single_approval';
export const PERMISSION_KEYS=[...ORG_PERMISSIONS,...SANCTION_PERMISSIONS].map(([code])=>code).concat(SINGLE);
export function roleMatrix(role){
 const entries=Object.fromEntries((role?.permissions||[]).map(p=>[p.permission_code,Boolean(p.is_allowed)]));
 return Object.fromEntries(PERMISSION_KEYS.map(code=>[code,Boolean(role?.sanction_permissions?.[code]??entries[code])]));
}
export default function RolePermissionPanel({roles,selectedRole,onSelect,matrix,onChange,onSave,busy}){
 const [search,setSearch]=useState('');
 const current=roles.find(r=>String(r.id)===String(selectedRole));
 const original=roleMatrix(current);
 const changes=PERMISSION_KEYS.filter(code=>Boolean(matrix[code])!==original[code]);
 const single=Boolean(matrix[SINGLE]);
 const both=matrix['los.sanction.submit']&&matrix['los.sanction.approve'];
 const toggle=(code,value)=>onChange({...matrix,[code]:value,...(!value&&['los.sanction.submit','los.sanction.approve'].includes(code)?{[SINGLE]:false}:{})});
 const renderRows=rows=>rows.filter(row=>row.join(' ').toLowerCase().includes(search.trim().toLowerCase())).map(([code,label,description])=><label key={code} className="permission-row"><span><strong>{label}</strong><small>{description}</small></span><input type="checkbox" checked={Boolean(matrix[code])} onChange={e=>toggle(code,e.target.checked)} disabled={busy||!current}/></label>);
 return <section className="panel role-permission-panel">
 <div className="permission-heading"><div className="permission-icon"><ShieldCheck size={22}/></div><div><h2>Role permissions</h2><p>Choose a role and configure what its employees may do.</p></div></div>
 <div className="permission-toolbar"><label>Role<select value={selectedRole} disabled={busy} onChange={e=>onSelect(e.target.value)}>{roles.map(r=><option value={r.id} key={r.id}>{r.display_name||r.code} · {r.code}</option>)}</select></label><label>Search permissions<div className="permission-search"><Search size={16}/><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search by action"/></div></label></div>
 <div className="permission-summary"><span><strong>{PERMISSION_KEYS.filter(code=>matrix[code]).length}</strong> enabled permissions</span><span className={changes.length?'permission-pending':'permission-current'}>{changes.length?changes.length+' unsaved changes':'Approved configuration'}</span></div>
 <section className="permission-group"><header><ShieldCheck size={18}/><div><h3>LOS · Sanction</h3><p>Applies only to the configured Sanction workflow and authorized branch.</p></div></header>
 {renderRows(SANCTION_PERMISSIONS)}
 <div className="permission-mode"><h4>Sanction approval mode</h4><p>Choose whether a separate checker is required for sanction issuance.</p><div className="permission-mode-grid">
 <label className={'permission-mode-card '+(!single?'active':'')}><input type="radio" name="sanction-mode" checked={!single} onChange={()=>toggle(SINGLE,false)} disabled={busy||!current}/><UsersRound size={23}/><strong>Maker–Checker</strong><small>Two different authorized employees.</small></label>
 <label className={'permission-mode-card '+(single?'active':'')}><input type="radio" name="sanction-mode" checked={single} onChange={()=>toggle(SINGLE,true)} disabled={busy||!current||!both}/><CheckCircle2 size={23}/><strong>Single Approval</strong><small>One employee can issue approved terms.</small></label>
 </div>{!both&&<p className="permission-help">Enable Prepare & submit and Approve or reject to select Single Approval.</p>}
 <div className="permission-info"><LockKeyhole size={16}/><span>Final Credit terms cannot be changed here. Credit, QC and disbursement approval controls remain unchanged.</span></div></div></section>
 <section className="permission-group"><header><Building2 size={18}/><div><h3>Organisation & masters</h3><p>Administrative access; grant only what the role needs.</p></div></header>{renderRows(ORG_PERMISSIONS)}</section>
 <div className="permission-footer"><p>Changes take effect only after a different authorized administrator approves the request in Governance.</p><button className="accent" disabled={busy||!current||!changes.length||(single&&!both)} onClick={()=>onSave(Object.fromEntries(changes.map(code=>[code,Boolean(matrix[code])]))) }>{busy?'Submitting…':'Submit changes for approval'}</button></div>
 </section>;
}
