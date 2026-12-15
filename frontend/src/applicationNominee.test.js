import {describe,expect,it} from 'vitest';
import {normalizeApplicationParties,nomineeFromParty,validateApplicationNominee} from './applicationNominee';

describe('Application nominee selection',()=>{
  it('lists co-applicants and guarantors with stable references and party details',()=>{
    const parties=normalizeApplicationParties({parties:[
      {party_id:'p-1',party_type:'CO_APPLICANT',full_name:'Ravi Kumar',relationship:'Brother',date_of_birth:'1990-04-02',mobile:'9876543210',current_address:'Hyderabad'},
      {party_id:'p-2',party_type:'GUARANTOR',full_name:'Sita Devi',relationship:'Mother'},
    ]});
    expect(parties).toHaveLength(2);
    expect(nomineeFromParty(parties[0])).toMatchObject({nominee_party_id:'p-1',nominee_name:'Ravi Kumar',nominee_relation:'Brother',nominee_address:'Hyderabad'});
    expect(nomineeFromParty(null)).toMatchObject({nominee_selection:'OTHER',nominee_party_id:'',nominee_name:'',nominee_date_of_birth:'',nominee_relation:'',nominee_mobile:'',nominee_address:''});
  });
  it('supports legacy single-party fields and uses the configured adult age/relationship rules',()=>{
    expect(normalizeApplicationParties({co_applicant_name:'Ravi',co_applicant_relation:'Brother'})[0].party_id).toBe('CO_APPLICANT_1');
    const config={allowed_relationships:['Brother','Other'],minimum_age_years:18};
    expect(validateApplicationNominee({nominee_selection:'OTHER',nominee_name:'A',nominee_date_of_birth:'2012-05-01',nominee_relation:'Friend',nominee_mobile:'9',nominee_address:'X'},config,new Date('2026-12-15'))).toMatchObject({
      nominee_relation:'Choose an allowed nominee relationship.',nominee_date_of_birth:'Nominee must be at least 18 years old.',
    });
  });
});
