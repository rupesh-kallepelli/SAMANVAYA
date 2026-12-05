/* Records the SAMANVAYA demo walkthrough on the live Cloud Run site.
 * Output (this folder): raw/*.webm (video, no audio), marks.json (scene start times), call.webm + call.json (real call audio).
 * Run:  $env:NODE_PATH = "<repo>\frontend\node_modules"; node record.cjs
 */
const { chromium } = require('@playwright/test')
const fs = require('fs')
const path = require('path')

const D = __dirname
const BASE = 'https://samanvaya-348635731675.asia-south1.run.app'
const CARDS = 'file:///' + path.join(D, 'cards.html').replace(/\\/g, '/')
const N = JSON.parse(fs.readFileSync(path.join(D, 'narration.json'), 'utf8'))
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const marks = []
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a)
let t0 = 0
const now = () => (Date.now() - t0) / 1000

// Fake cursor so viewers can follow clicks (Playwright videos have no pointer).
const CURSOR = `(() => {
  const put = () => {
    if (document.getElementById('__cur') || !document.body) return;
    const c = document.createElement('div'); c.id = '__cur';
    c.style.cssText = 'position:fixed;width:22px;height:22px;border-radius:50%;background:rgba(201,120,88,.85);border:3px solid #fff;box-shadow:0 1px 6px rgba(0,0,0,.35);z-index:2147483647;pointer-events:none;transform:translate(-50%,-50%);transition:transform .12s';
    let p = {x: 640, y: 360}; try { p = JSON.parse(sessionStorage.getItem('__cur') || '') || p } catch (e) {}
    c.style.left = p.x + 'px'; c.style.top = p.y + 'px'; document.body.appendChild(c);
    addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; try { sessionStorage.setItem('__cur', JSON.stringify({x: e.clientX, y: e.clientY})) } catch (x) {} }, true);
    addEventListener('mousedown', () => { c.style.transform = 'translate(-50%,-50%) scale(.65)' }, true);
    addEventListener('mouseup', () => { c.style.transform = 'translate(-50%,-50%) scale(1)' }, true);
  };
  addEventListener('DOMContentLoaded', put); setInterval(put, 500);
})();`

// Tap everything the page plays (Gemini's voice) plus the microphone into one recorder.
const AUDIO_TAP = `(() => {
  const st = { chunks: [], startedAt: 0 }; window.__rec = st;
  let recCtx = null, recDest = null;
  const orig = AudioNode.prototype.connect;
  const ensure = () => {
    if (recCtx) return;
    recCtx = new AudioContext({ sampleRate: 48000 }); recDest = recCtx.createMediaStreamDestination();
    const r = new MediaRecorder(recDest.stream, { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 128000 });
    r.ondataavailable = (e) => { if (e.data.size) st.chunks.push(e.data) };
    r.start(500); st.rec = r; st.startedAt = Date.now();
  };
  const taps = new WeakMap();
  AudioNode.prototype.connect = function (dest, ...rest) {
    const res = orig.call(this, dest, ...rest);
    try {
      if (typeof AudioDestinationNode !== 'undefined' && dest instanceof AudioDestinationNode) {
        ensure();
        let tap = taps.get(this.context);
        if (!tap) { tap = this.context.createMediaStreamDestination(); taps.set(this.context, tap); orig.call(recCtx.createMediaStreamSource(tap.stream), recDest); }
        orig.call(this, tap);
      }
    } catch (e) { console.warn('tap failed', e) }
    return res;
  };
  const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (c) => {
    const s = await gum(c);
    try { if (c && c.audio) { ensure(); orig.call(recCtx.createMediaStreamSource(s), recDest); } } catch (e) { console.warn('mic tap failed', e) }
    return s;
  };
  window.__dumpRec = () => new Promise((resolve) => {
    if (!st.rec) return resolve(null);
    st.rec.onstop = () => { const fr = new FileReader(); fr.onload = () => resolve({ b64: String(fr.result).split(',')[1], startedAt: st.startedAt }); fr.readAsDataURL(new Blob(st.chunks, { type: 'audio/webm' })) };
    st.rec.stop();
  });
})();`

async function main() {
  const browser = await chromium.launch({
    channel: 'chrome', headless: true,
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
      `--use-file-for-fake-audio-capture=${path.join(D, 'mic.wav')}`, '--autoplay-policy=no-user-gesture-required'],
  })
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 720 }, recordVideo: { dir: path.join(D, 'raw'), size: { width: 1280, height: 720 } },
    permissions: ['microphone', 'geolocation'], geolocation: { latitude: 17.4216, longitude: 78.4442, accuracy: 20 },
    locale: 'en-IN', timezoneId: 'Asia/Kolkata',
  })
  await ctx.addInitScript(CURSOR)
  await ctx.addInitScript(AUDIO_TAP)
  const page = await ctx.newPage()
  t0 = Date.now()

  // Live-voice events, read off the WebSocket the page itself opens.
  const call = { events: [], said: [], heard: [] }
  page.on('websocket', (ws) => {
    if (!ws.url().includes('/api/voice/live')) return
    ws.on('framereceived', ({ payload }) => {
      if (typeof payload !== 'string') return
      try {
        const ev = JSON.parse(payload)
        call.events.push({ t: now(), type: ev.type, name: ev.name, status: ev.status })
        if (ev.type === 'assistant' && ev.text) call.said.push(ev.text)
        if (ev.type === 'you' && ev.text) call.heard.push(ev.text)
        if (ev.type === 'tool' && ev.status !== 'running') log('tool', ev.name, ev.status)
      } catch (e) { /* binary or non-JSON */ }
    })
  })

  const move = async (x, y, steps = 25) => { await page.mouse.move(x, y, { steps }) }
  const click = async (loc) => {
    await loc.scrollIntoViewIfNeeded()
    const b = await loc.boundingBox()
    await move(b.x + b.width / 2, b.y + b.height / 2)
    await sleep(250)
    await loc.click()
  }
  const wheel = async (dy, times = 6, pause = 220) => { for (let i = 0; i < times; i++) { await page.mouse.wheel(0, dy / times); await sleep(pause) } }
  const scene = async (name, fn, tail = 1.0) => {
    const s = Date.now(); marks.push({ name, t: now() }); log('scene', name)
    await fn()
    const need = ((N[name] || 0) + tail) * 1000 - (Date.now() - s)
    if (need > 0) await sleep(need)
  }
  const signIn = async (who) => {
    await page.evaluate(() => { localStorage.removeItem('samanvaya.token') })
    await page.goto(BASE + '/login', { waitUntil: 'networkidle' })
    await click(page.getByRole('button', { name: new RegExp(who) }).first())
    await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 20000 })
    await page.waitForLoadState('networkidle')
  }
  const sendText = async (text) => {
    const box = page.getByRole('textbox', { name: 'Message' })
    await click(box)
    await box.pressSequentially(text, { delay: 28 })
    await sleep(300)
    await page.keyboard.press('Enter')
  }

  // Warm the server before the first scene (Cloud Run may be scaled to zero).
  await page.goto(BASE + '/api/health')
  await page.goto(CARDS + '#title')
  await sleep(600)

  await scene('n01', async () => { await move(1180, 660, 10) }, 0.8)

  await scene('n02', async () => {
    await page.goto(BASE + '/login', { waitUntil: 'networkidle' })
    await sleep(1500)
    for (const who of ['Asha Reddy', 'Ravi Kumar', 'Meena Joshi', 'Kiran Patel', 'Farah Ali', 'Vikram Rao']) {
      const b = await page.getByRole('button', { name: new RegExp(who) }).first().boundingBox()
      if (b) { await move(b.x + b.width / 2, b.y + b.height / 2, 18); await sleep(700) }
    }
  })

  await scene('n03', async () => {
    await click(page.getByRole('button', { name: /Asha Reddy/ }).first())
    await page.waitForURL(/\/citizen/, { timeout: 20000 })
    await page.waitForLoadState('networkidle')
    await sleep(1800)
    await move(640, 420)
    await wheel(700, 10, 260)
    await sleep(1200)
    await wheel(500, 8, 260)
  })

  await scene('n04', async () => {
    await page.goto(BASE + '/citizen/assistant', { waitUntil: 'networkidle' })
    await sleep(800)
    await click(page.getByRole('button', { name: /New/ }).first())
    await sleep(800)
    const lang = page.locator('#lang')
    await click(lang)
    await lang.selectOption('hi')
    await sleep(1500)
  }, 0.2)

  // The call: no narration, the real conversation is heard.
  let callStart = 0
  await scene('call', async () => {
    await click(page.getByRole('button', { name: /Voice conversation/ }).first())
    callStart = now()
    const deadline = Date.now() + 95000
    const has = (pred) => call.events.some(pred)
    while (Date.now() < deadline) {
      await sleep(500)
      const sub = call.events.find((e) => e.type === 'tool' && e.name === 'submit_report' && e.status === 'ok')
      if (sub) {
        // let it finish saying the reference number
        const t = sub.t
        while (Date.now() < deadline && !call.events.some((e) => e.type === 'turn_complete' && e.t > t + 1)) await sleep(400)
        await sleep(2500)
        break
      }
      if (has((e) => e.type === 'error')) { log('call error'); break }
    }
  }, 0)
  const audio = await page.evaluate(() => window.__dumpRec && window.__dumpRec())
  if (audio) {
    fs.writeFileSync(path.join(D, 'call.webm'), Buffer.from(audio.b64, 'base64'))
    fs.writeFileSync(path.join(D, 'call.json'), JSON.stringify({ offset_s: (audio.startedAt - t0) / 1000, callStart, ...call }, null, 1))
    log('call audio saved, offset', (audio.startedAt - t0) / 1000)
  } else log('NO CALL AUDIO')

  await scene('n05', async () => {
    const off = page.getByRole('button', { name: 'Turn off voice conversation' })
    if (await off.count()) await click(off.first())
    await sleep(800)
    await move(640, 400)
    await wheel(-400, 6, 260)
    await sleep(1500)
    await wheel(400, 6, 260)
  })

  await scene('n06', async () => {
    await click(page.getByRole('button', { name: /New|नया/ }).first())
    await sleep(600)
    const lang = page.locator('#lang')
    await click(lang)
    await lang.selectOption('en')
    await sleep(800)
    await sendText('Near Lakshmi Nagar main road the traffic signal is dead, a manhole is open and stray dogs are attacking people')
    marks.push({ name: 'fast_start', t: now() })
    await page.getByText('What we understood').first().waitFor({ timeout: 90000 })
    if (await page.evaluate(() => document.body.innerText.includes('rules engine, not Gemini'))) log('WARNING: n06 used the demo engine')
    marks.push({ name: 'fast_end', t: now() })
    await sleep(1200)
    await move(640, 420)
    await wheel(500, 8, 300)
    await sleep(1500)
  }, 2.0)

  await scene('ravi_login', async () => {
    marks.push({ name: 'fast_start', t: now() })
    await signIn('Ravi Kumar')
    await sleep(800)
    await page.goto(BASE + '/assistant', { waitUntil: 'networkidle' })
    marks.push({ name: 'fast_end', t: now() })
    await sleep(600)
  }, 0)

  await scene('n07', async () => {
    const n = page.getByRole('button', { name: /New/ })
    if (await n.count()) { await click(n.first()); await sleep(500) }
    await sendText('What do I have to do today?')
    marks.push({ name: 'fast_start', t: now() })
    for (let attempt = 0; attempt < 4; attempt++) {
      await page.waitForFunction(() => /WO-\d{4}-\d+/.test(document.body.innerText), null, { timeout: 90000 })
      if (!(await page.evaluate(() => document.body.innerText.includes('rules engine, not Gemini')))) break
      log('Gemini fell back to demo engine; asking again')
      await sleep(8000)
      await page.getByRole('button', { name: /New/ }).first().click()
      await sleep(600)
      const box = page.getByRole('textbox', { name: 'Message' })
      await box.fill('What do I have to do today?')
      await page.keyboard.press('Enter')
      await page.waitForFunction(() => !/WO-\d{4}-\d+/.test(document.body.innerText), null, { timeout: 10000 }).catch(() => {})
    }
    marks.push({ name: 'fast_end', t: now() })
    await sleep(1200)
    // keep the work list in view: put Ravi's question at the top of the thread, the start of the answer under it
    const q = page.getByText('What do I have to do today?', { exact: true }).last()
    await q.evaluate((e) => e.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    await sleep(1500)
    const b = await q.boundingBox()
    if (b) await move(b.x - 300, b.y + 90)
  }, 3.0)

  await scene('farah_login', async () => {
    marks.push({ name: 'fast_start', t: now() })
    await signIn('Farah Ali')
    marks.push({ name: 'fast_end', t: now() })
  }, 0)

  await scene('n08', async () => {
    await sleep(1500)
    await move(1150, 200)
    await page.evaluate(() => { const m = document.querySelector('main') || document.scrollingElement; window.scrollBy({ top: 420, behavior: 'smooth' }); if (m && m.scrollBy) m.scrollBy({ top: 420, behavior: 'smooth' }) })
    await sleep(3000)
    await page.goto(BASE + '/map', { waitUntil: 'networkidle' })
    await sleep(2500)
    await move(560, 380, 30); await sleep(800); await move(760, 330, 30)
  }, 1.5)

  await scene('n09', async () => { await page.goto(CARDS + '#arch'); await move(1180, 660, 10) }, 1.5)
  await scene('n10', async () => { await page.goto(CARDS + '#end') }, 3.0)

  fs.writeFileSync(path.join(D, 'marks.json'), JSON.stringify({ marks, end: now() }, null, 1))
  const vid = page.video()
  await ctx.close()
  const vp = await vid.path()
  fs.writeFileSync(path.join(D, 'video_path.txt'), vp)
  log('video', vp, 'length', now().toFixed(1))
  await browser.close()
}

main().catch((e) => { console.error(e); process.exit(1) })
