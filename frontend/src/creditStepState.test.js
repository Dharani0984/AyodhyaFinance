import {describe, expect, it} from 'vitest';
import {creditStepState} from './creditStepState.js';

describe('Credit step states',()=>{
  it('uses only Not ready, Ready, Done and Skipped with prerequisite navigation',()=>{
    expect(creditStepState('Deviations',{step:'CAM (Credit Appraisal Memo)',appraisals:[]})).toEqual({
      state:'Not ready',message:'Complete CAM first.',target:'CAM (Credit Appraisal Memo)'});
    expect(creditStepState('Recommendation',{step:'Recommendation',appraisals:[{}],deviations:[]} ).state).toBe('Ready');
    expect(creditStepState('Recommendation',{step_state:{Recommendation:'Completed'}}).state).toBe('Done');
    expect(creditStepState('Deviations',{step:'Recommendation',appraisals:[{}],deviations:[]}).state).toBe('Skipped');
    expect(creditStepState('Deviations',{step:'Recommendation',appraisals:[{}],
      deviations:[{status:'APPROVED'}],step_state:{Deviations:'Completed'}}).state).toBe('Done');
  });

  it('routes Recommendation to Deviations while any deviation remains pending',()=>{
    expect(creditStepState('Recommendation',{step:'Recommendation',appraisals:[{}],
      deviations:[{status:'PENDING'}]})).toEqual({state:'Not ready',
      message:'Complete Deviation Review first.',target:'Deviations'});
  });
});
