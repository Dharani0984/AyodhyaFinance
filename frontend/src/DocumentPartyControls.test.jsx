import React from 'react';
import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {DocumentPartyFilter,documentPartyOptions,evidenceForParty,evidencePartyLabel} from './DocumentPartyControls';

it('filters existing evidence by saved party ID, not by display name or document category',()=>{
  const options=documentPartyOptions({parties:[{party_id:'g1',party_type:'GUARANTOR',full_name:'Test'},
    {party_id:'g2',party_type:'GUARANTOR',full_name:'Test'}]});
  const onChange=vi.fn();
  render(<DocumentPartyFilter options={options} value="ALL" onChange={onChange}/>);
  fireEvent.change(screen.getByLabelText('Filter by party'),{target:{value:'party:g2'}});
  expect(onChange).toHaveBeenCalledWith('party:g2');
  expect(evidenceForParty({party_reference:'party:g1'},'party:g2')).toBe(false);
  expect(evidenceForParty({},'UNASSIGNED')).toBe(true);
  expect(evidencePartyLabel('party:removed',options)).toBe('Former or unknown case party');
});
