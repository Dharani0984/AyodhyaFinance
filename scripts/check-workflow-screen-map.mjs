import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const backend=fs.readFileSync(path.join(root,'backend/ayodhya/api.py'),'utf8');
const main=fs.readFileSync(path.join(root,'frontend/src/main.jsx'),'utf8');
const registrySource=fs.readFileSync(path.join(root,'frontend/src/caseScreenRegistry.js'),'utf8');
const preops=fs.readFileSync(path.join(root,'frontend/src/PreOpsWorkspace.jsx'),'utf8');
const errors=[];
const menuBlock=backend.match(/WORKFLOW_MENU_SCREENS\s*=\s*\{([\s\S]*?)\n\}/);
if(!menuBlock) errors.push('Backend workflow menu screen catalog is missing.');
else {
  const screens=[...menuBlock[1].matchAll(/"([^"]+)"/g)].map(match=>match[1]);
  for(const screen of screens) if(![`${screen}:`,`'${screen}':`,`"${screen}":`].some(key=>registrySource.includes(key)))
    errors.push(`Configured workflow tab ${screen} has no registered UI screen.`);
}
const preopsBlock=backend.match(/"Pre-Ops":\s*\{([^}]+)\}/);
if(!preopsBlock) errors.push('Backend Pre-Ops step catalog is missing.');
else {
  for(const [,step] of preopsBlock[1].matchAll(/"([^"]+)"/g)) {
    if(!preops.includes(`step === '${step}'`) && !preops.includes(`step==='${step}'`)) errors.push(`Pre-Ops step ${step} has no dedicated screen.`);
  }
}
if(!main.includes("queryPopup && <CaseQueryPopup") || !main.includes("Legacy queries (")) errors.push('Query history action has no mounted query dialog.');
if(!main.includes('<StageMovePanel') || !main.includes('ref={stageMovePanelRef}') || !main.includes('actions={caseQueryControls}') || !main.includes("stageMovePanelRef.current?.open('Stage')")) errors.push('Stage Move panel is not mounted as a direct workflow action.');
if(main.includes('workflow-tab-placeholder')||main.includes('dedicated data screen will appear')) errors.push('A workflow tab still falls back to a placeholder.');
if(main.includes("id:`query-${stageItem.code}`")) errors.push('Query is still injected as a workflow step instead of a case tab.');
if(errors.length){console.error('Workflow screen mapping failed:\n- '+errors.join('\n- '));process.exit(1);}
console.log('Workflow screen map valid: every configured menu screen and Pre-Ops step has a mounted UI route.');
