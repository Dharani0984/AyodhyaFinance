import {describe, expect, it} from 'vitest';
import {workflowStepStatus} from './ApplicationStage.jsx';

describe('workflow sidebar step status',()=>{
  it('does not infer completion from step order when persisted state is absent',()=>{
    expect(workflowStepStatus({stageState:'current',stepState:{},stepLabel:'Credit Allocation',currentStep:'Credit Deviations'})).toBe('Pending');
    expect(workflowStepStatus({stageState:'current',stepState:{},stepLabel:'Credit Deviations',currentStep:'Credit Deviations'})).toBe('In Progress');
  });

  it('uses recorded status and stage state for completed and locked stages',()=>{
    expect(workflowStepStatus({stageState:'current',stepState:{'Credit Allocation':'Completed'},stepLabel:'Credit Allocation'})).toBe('Completed');
    expect(workflowStepStatus({stageState:'completed',stepState:{},stepLabel:'Credit Allocation'})).toBe('Completed');
    expect(workflowStepStatus({stageState:'locked',stepState:{'Credit Allocation':'Completed'},stepLabel:'Credit Allocation'})).toBe('Pending');
  });
});
