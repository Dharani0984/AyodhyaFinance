import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const registryPath=path.join(root,'backend/app/shared/rules/rule_registry.json');
const registry=JSON.parse(fs.readFileSync(registryPath,'utf8'));
const testFiles=[path.join(root,'tests'),path.join(root,'backend/app/modules/los/tests')]
  .flatMap(dir=>fs.existsSync(dir)?fs.readdirSync(dir).filter(name=>/^test_.*\.py$/.test(name)).map(name=>fs.readFileSync(path.join(dir,name),'utf8')):[]);
const tests=testFiles.join('\n');
const sourceDir=path.join(root,'frontend/src');
const source=fs.readdirSync(sourceDir).filter(name=>/\.(jsx|js)$/.test(name))
  .map(name=>fs.readFileSync(path.join(sourceDir,name),'utf8')).join('\n');
const failures=[];
for(const rule of registry.rules||[]) {
  for(const key of ['rule_code','label','check_function','tab','field','severity','step','test_id'])
    if(!rule[key])failures.push(`${rule.rule_code||'<unnamed>'}: missing ${key}`);
  if(rule.test_id&&!tests.includes(rule.test_id))failures.push(`${rule.rule_code}: no test ${rule.test_id}`);
  const key=String(rule.field||'').replace(/^field-/,'').replaceAll('-','_');
  if(rule.field&&!source.includes(rule.field)&&!source.includes(key))failures.push(`${rule.rule_code}: no UI control or generated input for ${rule.field}`);
}
for(const rule of registry.cam_rules||[]) {
  for(const key of ['rule_code','label','check_function','tab','tab_code','field','severity','step','test_id'])
    if(!rule[key])failures.push(`${rule.rule_code||'<unnamed>'}: missing ${key}`);
  if(rule.test_id&&!tests.includes(rule.test_id))failures.push(`${rule.rule_code}: no test ${rule.test_id}`);
  if(rule.field&&!source.includes(rule.field))failures.push(`${rule.rule_code}: no UI control for ${rule.field}`);
}
let creditRulesWithoutTests=0;
for(const rule of registry.credit_rules||[]) {
  for(const key of ['rule_code','label','check_function','tab','field','severity','step'])
    if(!rule[key])failures.push(`${rule.rule_code||'<unnamed>'}: missing ${key}`);
  if(rule.test_id&&!tests.includes(rule.test_id))failures.push(`${rule.rule_code}: no test ${rule.test_id}`);
  if(!rule.test_id){
    creditRulesWithoutTests++;
    if(!rule.test_gap)failures.push(`${rule.rule_code}: missing test and documented test gap`);
  }
  if(rule.field&&!source.includes(rule.field)&&!source.includes(String(rule.field).replace(/^field-/,'').replaceAll('-','_')))
    failures.push(`${rule.rule_code}: no UI control or displayed mapping for ${rule.field}`);
}
for(const [code,rule] of Object.entries(registry.templates||{})) {
  for(const key of ['label','check_function','tab','field','severity','step','test_id'])
    if(!rule[key])failures.push(`template ${code}: missing ${key}`);
  if(rule.test_id&&!tests.includes(rule.test_id))failures.push(`template ${code}: no test ${rule.test_id}`);
  if(rule.field&&!source.includes(rule.field)&&!source.includes('field-'))failures.push(`template ${code}: no UI field mapping ${rule.field}`);
}
if(failures.length){console.error('Rule registry validation failed:\n- '+failures.join('\n- '));process.exit(1);}
console.log(`Rule registry valid: ${(registry.rules||[]).length} static rules, ${(registry.cam_rules||[]).length} CAM rules, ${(registry.credit_rules||[]).length} Credit rules (${creditRulesWithoutTests} without direct tests), ${Object.keys(registry.templates||{}).length} templates; UI mappings checked.`);
