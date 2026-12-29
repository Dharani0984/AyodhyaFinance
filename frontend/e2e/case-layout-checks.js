import {expect} from '@playwright/test';

// Shared viewport contract: the shell and visible step reminder fit within the
// case workspace; wide tables may scroll inside their own containers.
export async function checkCaseLayout(page, stage, step, capture) {
  const position=page.getByRole('region',{name:'Current workflow position'});
  await expect(position).toBeVisible();
  await expect(position).toContainText(stage);
  if(step)await expect(position).toContainText(step);
  const original=page.viewportSize();
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]) {
    await page.setViewportSize({width,height});
    const bounds=await page.evaluate(()=>{
      const content=document.querySelector('.application-detail-content').getBoundingClientRect();
      const position=document.querySelector('.workflow-position').getBoundingClientRect();
      const summary=document.querySelector('.case-summary-strip').getBoundingClientRect();
      return {viewport:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,
        contentLeft:content.left,contentRight:content.right,contentTop:content.top,
        positionLeft:position.left,positionRight:position.right,summaryBottom:summary.bottom};
    });
    expect(bounds.scroll).toBeLessThanOrEqual(bounds.viewport);
    expect(bounds.positionLeft).toBeGreaterThanOrEqual(bounds.contentLeft-1);
    expect(bounds.positionRight).toBeLessThanOrEqual(bounds.contentRight+1);
    expect(bounds.summaryBottom).toBeLessThanOrEqual(bounds.contentTop+1);
    if(capture)await page.screenshot({path:capture(width)});
  }
  if(original)await page.setViewportSize(original);
}
