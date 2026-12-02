/**
 * Playwright end-to-end test of the hackathon judge flow through the real UI.
 * Prereqs: backend on :8000 with freshly seeded data, frontend on :5173.
 * Run from /frontend:  npx playwright test --config e2e/playwright.config.ts
 */
import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PHOTO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../docs/demo-assets/drain-after-cleared.png')

async function loginAs(page: Page, name: string) {
  await page.goto('/login')
  await page.getByRole('button', { name: new RegExp(name) }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))
}

test('citizen report → two departments → field work → verification → resolved', async ({ page }) => {
  // Citizen reports through the assistant
  await loginAs(page, 'Asha Reddy')
  await page.goto('/citizen/assistant')
  await page.getByLabel('Message').fill('There is heavy waterlogging near my street. The drainage is blocked and the streetlight is not working.')
  await page.getByLabel('Message').press('Enter')
  await expect(page.getByText('What we understood').last()).toBeVisible()
  await expect(page.getByText('Electrical & Street Lighting').last()).toBeVisible()
  await page.getByRole('button', { name: /Submit report|submit as new/ }).last().click()
  const registered = page.getByText(/Your report INC-\d{4}-\d+ is registered/).last()
  await expect(registered).toBeVisible()
  const ref = (await registered.textContent())!.match(/INC-\d{4}-\d+/)![0]

  for (const [sup, worker] of [['Meena Joshi', 'Ravi Kumar'], ['Arjun Nair', 'Imran Khan']]) {
    // Supervisor assigns
    await loginAs(page, sup)
    await page.locator('a', { hasText: 'Awaiting assignment' }).first().click()
    await page.getByRole('button', { name: /Assign team/ }).click()
    await page.getByRole('checkbox', { name: new RegExp(worker) }).check()
    await page.getByRole('button', { name: 'Assign', exact: true }).click()
    await expect(page.getByRole('dialog')).toBeHidden()
    await expect(page.getByRole('button', { name: /Add \/ change assignee/ })).toBeVisible()

    // Field worker starts, uploads evidence, requests verification
    await loginAs(page, worker)
    await page.locator('a', { hasText: 'Assigned' }).first().click()
    await page.getByRole('button', { name: /Accept/ }).click()
    await page.getByRole('button', { name: /Start work/ }).click()
    await page.getByRole('button', { name: /Upload photo/ }).click()
    await page.locator('input[type=file]').setInputFiles(PHOTO)
    await expect(page.getByText('Photo uploaded')).toBeVisible()
    await page.getByRole('button', { name: /Request verification/ }).click()
    await page.getByRole('button', { name: /Send for verification/ }).click()

    // Supervisor verifies
    await loginAs(page, sup)
    await page.goto('/dept/approvals')
    await page.getByRole('button', { name: /Verify and close/ }).first().click()
    await expect(page.getByText('Approved').first()).toBeVisible()
  }

  // Command centre sees it resolved; assistant answers grounded on the record
  await loginAs(page, 'Asha Reddy')
  await page.goto('/citizen/assistant')
  await page.getByLabel('Message').fill(`What is the status of ${ref}?`)
  await page.getByLabel('Message').press('Enter')
  await expect(page.getByText(/currently resolved/i).last()).toBeVisible()
})
