const {chromium}=require('playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');

(async()=>{
  const base=process.env.PRIVATE_DEMO_URL || 'http://127.0.0.1:3001';
  const privateText=fs.readFileSync(process.env.PRIVATE_DEMO_ACCESS_FILE || 'instance/deployment-access.txt','utf8');
  const visitor=privateText.match(/访客口令：([^\r\n]+)/)[1];
  const owner=privateText.match(/负责人口令：([^\r\n]+)/)[1];
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  const page=await context.newPage();
  page.setDefaultTimeout(60000);
  page.setDefaultNavigationTimeout(60000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(base+'/manage/',{waitUntil:'domcontentloaded'});
  if((await page.title())==='Tunnel website ahead!'){
    const ip=(await page.locator('body').innerText()).match(/hosted by:\s*([\d.]+)/)[1];
    await page.getByRole('textbox').fill(ip);
    await page.getByRole('button',{name:'Continue',exact:true}).click();
    await page.waitForURL('**/demo/access/',{waitUntil:'domcontentloaded'});
  }
  assert.ok(page.url().includes('/demo/access/'));
  await page.screenshot({path:'test-results/private-access-desktop.png',fullPage:true});
  await page.locator('#access_code').fill(visitor);
  await page.getByRole('button',{name:'进入演示'}).click();
  await page.waitForURL('**/accounts/login/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('input[name="user_id"][value="1"]').count(),0);
  await page.locator('form[action="/accounts/demo-login/"]').filter({has:page.locator('input[value="17"]')}).getByRole('button').click();
  await page.waitForURL('**/student/applications/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('article.panel').count(),3);
  await page.goto(base+'/manage/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('text=此功能仅对演示负责人开放。').count(),1);
  await page.locator('#access_code').fill(owner);
  await page.getByRole('button',{name:'进入演示'}).click();
  await page.waitForURL('**/accounts/login/',{waitUntil:'domcontentloaded'});
  await page.locator('form[action="/accounts/demo-login/"]').filter({has:page.locator('input[value="1"]')}).getByRole('button').click();
  await page.waitForURL('**/manage/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('h1').innerText(),'本届进组，一目了然。');
  await page.getByRole('button',{name:'退出访问',exact:true}).click();
  await page.waitForURL('**/demo/access/',{waitUntil:'domcontentloaded'});
  await page.goto(base+'/',{waitUntil:'domcontentloaded'});
  assert.ok(page.url().includes('/demo/access/'));
  await context.close();
  const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true});
  const mp=await mobile.newPage();mp.setDefaultNavigationTimeout(60000);await mp.goto(base,{waitUntil:'domcontentloaded'});
  if((await mp.title())==='Tunnel website ahead!'){
    const ip=(await mp.locator('body').innerText()).match(/hosted by:\s*([\d.]+)/)[1];
    await mp.getByRole('textbox').fill(ip);
    await mp.getByRole('button',{name:'Continue',exact:true}).click();
    await mp.waitForURL('**/demo/access/',{waitUntil:'domcontentloaded'});
  }
  assert.ok(await mp.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await mp.screenshot({path:'test-results/private-access-mobile.png',fullPage:true});
  await browser.close();
  assert.deepEqual(errors,[]);
  console.log('Private demo browser checks passed: gate, visitor roles, owner-only admin, logout, mobile.');
})().catch(e=>{console.error(e);process.exit(1);});
