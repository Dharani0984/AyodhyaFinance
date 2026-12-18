// @vitest-environment jsdom
import React,{useState} from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import RolePermissionPanel,{roleMatrix,SINGLE} from './RolePermissionPanel';
afterEach(cleanup);
const role={id:7,code:'SANCTION',display_name:'Sanction',permissions:[{permission_code:'org.branch.read',is_allowed:true}],sanction_permissions:{
 'los.sanction.submit':true,'los.sanction.approve':true,'los.sanction.acceptance':true,[SINGLE]:false}};
function TestPanel({onSave,record=role}){
 const [matrix,setMatrix]=useState(roleMatrix(record));
 return <RolePermissionPanel roles={[record]} selectedRole="7" onSelect={()=>{}} matrix={matrix} onChange={setMatrix} onSave={onSave}/>;
}
describe('Role permission configuration',()=>{
 it('shows the approved permissions and submits only the selected mode change',()=>{
   const save=vi.fn();render(<TestPanel onSave={save}/>);
   expect(screen.getByRole('radio',{name:/Maker–Checker/}).checked).toBe(true);
   expect(screen.getByRole('checkbox',{name:/View branches/}).checked).toBe(true);
   expect(screen.getByRole('button',{name:'Submit changes for approval'}).disabled).toBe(true);
   fireEvent.click(screen.getByRole('radio',{name:/Single Approval/}));
   fireEvent.click(screen.getByRole('button',{name:'Submit changes for approval'}));
   expect(save).toHaveBeenCalledWith({[SINGLE]:true});
 });
 it('disables Single Approval if approve permission is revoked',()=>{
   render(<TestPanel onSave={vi.fn()}/>);
   fireEvent.click(screen.getByRole('radio',{name:/Single Approval/}));
   fireEvent.click(screen.getByRole('checkbox',{name:/Approve or reject sanction/}));
   expect(screen.getByRole('radio',{name:/Single Approval/}).disabled).toBe(true);
   expect(screen.getByRole('radio',{name:/Maker–Checker/}).checked).toBe(true);
 });
});
