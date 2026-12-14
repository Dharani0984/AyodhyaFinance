import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
for(const file of ['check-rule-registry.mjs','check-workflow-screen-map.mjs','check-text-sources.mjs']) {
  const result=spawnSync(process.execPath,[path.join(path.dirname(fileURLToPath(import.meta.url)),file)],{stdio:'inherit'});
  if(result.status!==0) process.exit(result.status??1);
}
