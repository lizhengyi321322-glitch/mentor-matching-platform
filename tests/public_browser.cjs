const {chromium}=require('playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');

(async()=>{
  const base=process.env.PUBLIC_DEMO_URL || 'https://yanlu-f3cfe4bced29.loca.lt';
  const accounts=JSON.parse(fs.readFileSync('instance/cloud/login-accounts.json','utf8')).accounts;
  const owner=fs.readFileSync('instance/cloud/deployment-access.txt','utf8').match(/负责人口令：([^\r\n]+)/)[1];
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  const page=await context.newPage();page.setDefaultTimeout(60000);page.setDefaultNavigationTimeout(60000);
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  async function enterTunnel(p){
    await p.goto(base,{waitUntil:'domcontentloaded'});
    if((await p.title())==='Tunnel website ahead!'){
      const ip=(await p.locator('body').innerText()).match(/hosted by:\s*([\d.]+)/)[1];
      await p.getByRole('textbox').fill(ip);
      await p.getByRole('button',{name:'Continue',exact:true}).click();
    }
    await p.getByRole('heading',{name:'看清方向，再选导师。'}).waitFor();
  }
  async function login(username){
    const a=accounts.find(a=>a.username===username);
    await page.goto(base+'/accounts/login/',{waitUntil:'domcontentloaded'});
    assert.equal(await page.locator('input[name="user_id"]').count(),0);
    await page.locator('#username').fill(a.username);
    await page.locator('#password').fill(a.password);
    await page.getByRole('button',{name:'登录',exact:true}).click();
    await page.waitForURL(username==='chen'?'**/teacher/':'**/student/applications/',{waitUntil:'domcontentloaded'});
  }
  await enterTunnel(page);
  assert.equal(await page.locator('.prof-card').count(),9);
  await page.screenshot({path:'test-results/public-home-desktop.png',fullPage:true});
  await page.getByRole('textbox',{name:'搜索导师'}).fill('陈明远');
  await page.getByRole('button',{name:'搜索',exact:true}).click();
  assert.equal(await page.locator('.prof-card').count(),1);
  await page.getByRole('link',{name:'查看主页'}).click();
  await page.waitForURL('**/mentors/1/',{waitUntil:'domcontentloaded'});
  await page.getByRole('heading',{name:'研究简介',exact:true}).waitFor();
  assert.equal(await page.locator('#access_code').count(),0);
  await page.goto(base+'/student/profile/',{waitUntil:'domcontentloaded'});
  await page.waitForURL('**/accounts/login/',{waitUntil:'domcontentloaded'});
  await page.screenshot({path:'test-results/public-account-login.png',fullPage:true});
  await login('wutong');
  await page.getByRole('heading',{name:'我的进组志愿'}).waitFor();
  await page.goto(base+'/teacher/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('.es-code').innerText(),'403');
  await page.goto(base+'/manage/',{waitUntil:'domcontentloaded'});
  await page.waitForURL('**/demo/access/',{waitUntil:'domcontentloaded'});
  await page.getByRole('heading',{name:'管理本届进组。'}).waitFor();
  await login('chen');
  await page.getByRole('heading',{name:'候选学生',exact:true}).waitFor();
  await page.goto(base+'/demo/access/',{waitUntil:'domcontentloaded'});
  await page.locator('#access_code').fill(owner);
  await page.getByRole('button',{name:'验证并进入管理端'}).click();
  await page.waitForURL('**/manage/',{waitUntil:'domcontentloaded'});
  await page.getByRole('heading',{name:'本届进组，一目了然。'}).waitFor();
  await page.getByRole('button',{name:'退出',exact:true}).click();
  await page.getByRole('heading',{name:'看清方向，再选导师。'}).waitFor();
  await page.goto(base+'/manage/',{waitUntil:'domcontentloaded'});
  await page.waitForURL('**/demo/access/',{waitUntil:'domcontentloaded'});
  await context.close();
  const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true});
  const mp=await mobile.newPage();mp.setDefaultTimeout(60000);mp.setDefaultNavigationTimeout(60000);
  await enterTunnel(mp);
  assert.ok(await mp.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await mp.screenshot({path:'test-results/public-home-mobile.png',fullPage:true});
  await browser.close();assert.deepEqual(errors,[]);
  console.log('Public cloud browser checks passed: anonymous home/search/details, password login, role restrictions, separate admin protection, logout, mobile.');
})().catch(e=>{console.error(e);process.exit(1)});
