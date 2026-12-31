import {defineConfig,devices} from '@playwright/test';
const live = process.env.LOS_E2E === '1';
const backendServerCommand='python -m uvicorn ayodhya.api:app --host 127.0.0.1 --port 8000';

export default defineConfig({
  testDir:'./e2e',
  fullyParallel:false,
  // The real cases share one isolated seeded database and mutate master rows.
  workers:live?1:2,
  testIgnore:live ? [] : ['**/seed-login.spec.js'],
  reporter:'list',
  use:{baseURL:'http://127.0.0.1:5173',...devices['Desktop Chrome'],launchOptions:{...(process.env.PLAYWRIGHT_CHROMIUM_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_PATH}:{}),args:['--no-sandbox','--disable-gpu']}},
  webServer:[
    ...(!live?[]:[
      {command:backendServerCommand,cwd:'../backend',url:'http://127.0.0.1:8000/openapi.json',reuseExistingServer:false,timeout:180000},
    ]),
    {command:'npm run dev -- --host 127.0.0.1 --strictPort',url:'http://127.0.0.1:5173',reuseExistingServer:false,timeout:30000},
  ],
});
