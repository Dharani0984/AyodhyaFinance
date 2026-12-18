// Windows fallback for the HTML PDF renderer; no customer data is written to a temporary HTML file.
import { chromium } from 'playwright';
const buffers = [];
for await (const chunk of process.stdin) buffers.push(chunk);
const html = Buffer.concat(buffers).toString('utf8');
const executablePath = process.env.DOCUMENT_CHROMIUM_EXECUTABLE;
const browser = await chromium.launch(executablePath ? { executablePath, headless:true } :
  { channel:process.platform === 'win32' ? 'msedge' : 'chromium', headless:true });
try {
  const context = await browser.newContext({javaScriptEnabled:false,serviceWorkers:'block'});
  await context.route('**/*', route => route.abort());
  const page = await context.newPage();
  await page.setContent(html, {waitUntil:'load',timeout:30000});
  const pdf = await page.pdf({format:'A4',preferCSSPageSize:true,printBackground:true,displayHeaderFooter:false});
  process.stdout.write(pdf);
} finally {
  await browser.close();
}
