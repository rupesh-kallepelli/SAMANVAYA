/**
 * Real-time voice in a real browser: Chrome plays a recorded caller clip as its microphone
 * (fake media device), which flows through the AudioWorklet capture, our WebSocket relay and Gemini Live,
 * and back as audio + live captions + a draft report card in the chat.
 * Needs the backend running with a Gemini key, and clips from scripts/voice_test/make_clips.py.
 */
import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const CLIP = path.resolve(here, '../../scripts/voice_test/clips/report_en_48k.wav')

test.use({
  launchOptions: {
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${CLIP}`,
      '--autoplay-policy=no-user-gesture-required'],
  },
  permissions: ['microphone', 'geolocation'],
  geolocation: { latitude: 17.4216, longitude: 78.4442, accuracy: 20 }, // beside the Hanuman Temple, Old Market
})

async function loginAs(page: Page, email: string) {
  await page.goto('/login')
  const tok = await page.evaluate(async (e) => {
    const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: e, password: 'demo1234' }) })
    return (await r.json()).access_token as string
  }, email)
  await page.evaluate((t) => localStorage.setItem('samanvaya.token', t), tok)
}

test('speak to the assistant through the microphone and get a live voice reply with a draft report', async ({ page }) => {
  test.setTimeout(120_000)
  await loginAs(page, 'lakshmi.iyer@example.demo')
  await page.goto('/citizen/assistant')
  await page.getByRole('button', { name: /New/ }).click()
  await page.getByRole('button', { name: /Voice conversation/ }).click()

  await expect(page.getByText(/Gemini Live \(gemini-3\.8-live\)/).first()).toBeVisible({ timeout: 30_000 })
  // the phone's location is shared with the assistant during the call and described in words
  await expect(page.getByRole('button', { name: /Sharing location · near Hanuman Temple/ })).toBeVisible({ timeout: 20_000 })
  // live caption of what the "microphone" said
  await expect(page.locator('div', { hasText: /^You: .*water ?logging/i }).first()).toBeVisible({ timeout: 30_000 })
  // the agent called prepare_report: a draft card appears in the thread
  await expect(page.getByText('What we understood').first()).toBeVisible({ timeout: 45_000 })
  // and it spoke back (speaking state reached while audio was playing)
  await expect.poll(async () => page.evaluate(() => document.body.innerText.includes('Speaking')), { timeout: 30_000 }).toBe(true)
})
