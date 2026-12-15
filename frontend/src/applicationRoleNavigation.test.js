import {describe, expect, it} from 'vitest';
import {filterApplicationNavigation, SEEDED_ROLE_MENU_EXPECTATIONS} from './applicationRoleNavigation';

const menu = ['dashboard', 'allocation', 'leads', 'applications', 'masters', 'reports', 'governance', 'settings']
  .map(id => ({id, label:id[0].toUpperCase()+id.slice(1)}));

describe('seeded role navigation',()=>{
  for (const [role, expected] of Object.entries(SEEDED_ROLE_MENU_EXPECTATIONS)) {
    it(`shows the expected menu for ${role}`,()=>{
      const actual=filterApplicationNavigation(menu,[role],{allocationManager:role==='ADMIN'}).map(item=>item.label);
      expect(actual).toEqual(expected);
    });
  }
});
