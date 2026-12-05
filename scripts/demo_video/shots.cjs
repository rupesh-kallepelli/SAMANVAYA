/* High-resolution screenshots of the live SAMANVAYA site for the deck. */
const { chromium } = require('@playwright/test')
const path = require('path')
const D = __dirname
const BASE = 'https://samanvaya-348635731675.asia-south1.run.app'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function main() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, locale: 'en-IN' })
  const page = await ctx.newPage()
  const login = async (email) => {
    await page.goto(BASE + '/login', { waitUntil: 'networkidle' })
    const tok = await page.evaluate(async (e) => (await (await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: e, password: 'demo1234' }) })).json()).access_token, email)
    await page.evaluate((t) => localStorage.setItem('samanvaya.token', t), tok)
  }
  const ask = async (text, waitFor) => {
    const n = page.getByRole('button', { name: /New/ })
    if (await n.count()) { await n.first().click(); await sleep(500) }
    for (let attempt = 0; attempt < 4; attempt++) {
      await page.getByRole('textbox', { name: 'Message' }).fill(text)
      await page.keyboard.press('Enter')
      await page.waitForFunction(waitFor, null, { timeout: 90000 })
      if (!(await page.evaluate(() => document.body.innerText.includes('rules engine, not Gemini')))) return
      await sleep(8000); await page.getByRole('button', { name: /New/ }).first().click(); await sleep(500)
    }
  }

  await page.goto(BASE + '/login', { waitUntil: 'networkidle' }); await sleep(1500)
  await page.screenshot({ path: path.join(D, 'shot_login.png') })

  await login('asha.reddy@samanvaya.demo')
  await page.goto(BASE + '/citizen', { waitUntil: 'networkidle' }); await sleep(1500)
  await page.getByText('What you can report').first().scrollIntoViewIfNeeded()
  await page.evaluate(() => window.scrollBy(0, -20)); await sleep(800)
  await page.screenshot({ path: path.join(D, 'shot_citizen.png') })

  await page.goto(BASE + '/citizen/assistant', { waitUntil: 'networkidle' }); await sleep(800)
  await page.locator('#lang').selectOption('en'); await sleep(500)
  await ask('Near Lakshmi Nagar main road the traffic signal is dead, a manhole is open and stray dogs are attacking people',
    () => document.body.innerText.includes('What we understood'))
  await sleep(1500)
  await page.getByText('Forwarded to this authority').first().scrollIntoViewIfNeeded().catch(() => {})
  await page.evaluate(() => { const e = [...document.querySelectorAll('*')].find((x) => x.textContent === 'What we understood'); if (e) e.scrollIntoView({ block: 'start' }) })
  await sleep(800)
  await page.screenshot({ path: path.join(D, 'shot_multi.png') })

  await login('ravi.kumar@samanvaya.demo')
  await page.goto(BASE + '/assistant', { waitUntil: 'networkidle' }); await sleep(800)
  await ask('What do I have to do today?', () => /WO-\d{4}-\d+/.test(document.body.innerText) && !document.body.innerText.includes('Understanding your message'))
  await sleep(1500)
  await page.getByText('What do I have to do today?', { exact: true }).last().evaluate((e) => e.scrollIntoView({ block: 'start' }))
  await sleep(800)
  await page.screenshot({ path: path.join(D, 'shot_ravi.png') })

  await login('farah.ali@samanvaya.demo')
  await page.goto(BASE + '/command', { waitUntil: 'networkidle' }); await sleep(3000)
  await page.screenshot({ path: path.join(D, 'shot_command.png') })
  await page.goto(BASE + '/map', { waitUntil: 'networkidle' }); await sleep(3000)
  await page.screenshot({ path: path.join(D, 'shot_map.png') })
  await browser.close()
  console.log('done')
}
main().catch((e) => { console.error(e); process.exit(1) })
