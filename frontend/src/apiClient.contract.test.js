// @vitest-environment node
import {readdirSync,readFileSync} from 'node:fs';
import {basename,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {expect,it} from 'vitest';

it('routes application fetch calls through the central API client',()=>{
  const root=fileURLToPath(new URL('./',import.meta.url));
  const walk=dir=>readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?walk(join(dir,entry.name)):[join(dir,entry.name)]);
  const paths=walk(root).filter(path=>/\.(js|jsx)$/.test(path)&&basename(path)!=='apiClient.js'&&!/\.test\./.test(path));
  expect(paths.filter(path=>/\b(?:fetch|fetcher)\s*\(/.test(readFileSync(path,'utf8')))).toEqual([]);
});
