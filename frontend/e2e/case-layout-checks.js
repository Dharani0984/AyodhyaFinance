import {expect} from '@playwright/test';

// Shared viewport contract: the shell and visible step reminder fit within the
// case workspace; wide tables may scroll inside their own containers.
export async function checkCaseLayout(page, stage, step, capture) {
  const position=page.getByRole('region',{name:'Current workflow position'});
  await expect(position).toBeVisible();
  await expect(position).toContainText(stage);
  if(step)await expect(position).toContainText(step);
  const original=page.viewportSize();
  for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]) {
    await page.setViewportSize({width,height});
    await expect.poll(()=>page.evaluate(()=>{
      const content=document.querySelector('.application-detail-content'),r=content.getBoundingClientRect();
      const position=document.querySelector('.workflow-position').getBoundingClientRect();
      const summary=document.querySelector('.case-summary-strip').getBoundingClientRect();
      const bad=[...content.querySelectorAll('button,input,select,textarea')].filter(el=>{
        const b=el.getBoundingClientRect();
        if(!b.width||!b.height)return false;
        for(let p=el.parentElement;p&&p!==content;p=p.parentElement){
          if(['auto','scroll'].includes(getComputedStyle(p).overflowX))return false;
        }
        return b.left<r.left-1||b.right>r.right+1;
      }).map(el=>({label:(el.getAttribute('aria-label')||el.textContent||el.name||el.tagName).trim().slice(0,100),right:Math.round(el.getBoundingClientRect().right)}));
      const stages=[...content.querySelectorAll('.preops-workspace,.credit-workspace,.cam-workspace,.credit-approval-workspace,.post-sanction-workspace')];
      const theme=stages.every(el=>getComputedStyle(el).fontFamily.includes('Inter')&&getComputedStyle(el).fontSize==='14px');
      const rails=[...content.querySelectorAll('.preops-review-tabs,.verification-tabs,.cam-tabs')].every(el=>getComputedStyle(el).overflowX==='auto'&&getComputedStyle(el).flexWrap==='nowrap');
      const headers=[...content.querySelectorAll(':is(.preops-workspace,.credit-workspace,.cam-workspace,.credit-approval-workspace,.post-sanction-workspace) table th')].every(el=>getComputedStyle(el).backgroundColor==='rgb(237, 244, 250)');
      return {
        theme,rails,headers,
        viewportFits:document.documentElement.scrollWidth<=document.documentElement.clientWidth+1,
        positionFits:position.left>=r.left-1&&position.right<=r.right+1,
        summaryFits:summary.bottom<=r.top+1,
        overflowingControls:window.innerWidth<=680?bad:[]
      };
    })).toEqual({theme:true,rails:true,headers:true,viewportFits:true,positionFits:true,summaryFits:true,overflowingControls:[]});
    if(capture)await page.screenshot({path:capture(width)});
  }
  if(original)await page.setViewportSize(original);
}


// Small synthetic fixtures: no customer documents or external services.
export const syntheticDocumentPng=Buffer.from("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","base64");
export function syntheticDocumentPdf(){
  const stream='BT /F1 18 Tf 40 110 Td (Synthetic test document) Tj ET';
  const objects=[
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 320 240] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}\nendstream`
  ];
  let pdf='%PDF-1.4\n';
  const offsets=[0];
  for(const [i,obj] of objects.entries()){
    offsets.push(Buffer.byteLength(pdf));
    pdf+=`${i+1} 0 obj\n${obj}\nendobj\n`;
  }
  const start=Buffer.byteLength(pdf);
  pdf+=`xref\n0 ${offsets.length}\n0000000000 65535 f \n`;
  for(const offset of offsets.slice(1))pdf+=`${String(offset).padStart(10,'0')} 00000 n \n`;
  pdf+=`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(pdf);
}
