import { test, expect } from '@playwright/test'

for (const language of ['en', 'el']) {
  test(`${language}: a complete typed demonstration survives reload`, async ({ page, request }) => {
    let identifier
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    try {
      await page.goto('/')
      await expect(page.getByRole('heading', { name: 'Let’s read.' })).toBeVisible()
      if (language === 'el') await page.getByRole('button', { name: /Ελληνικά/ }).click()
      await expect(page.locator('.passage-choice')).toHaveCount(2)
      const created = page.waitForResponse(response => response.url().endsWith('/api/sessions') && response.request().method() === 'POST')
      await page.locator('.passage-list').getByRole('button', { name: 'Read', exact: true }).first().click()
      identifier = (await (await created).json()).id
      await page.getByRole('button', { name: 'Continue without transcription' }).click()
      await page.locator('#transcript').fill(language === 'en' ? 'Typed demonstration only.' : 'Παράδειγμα κειμένου.')
      await page.getByRole('button', { name: 'Compare words', exact: true }).click()
      await page.getByRole('button', { name: 'Continue to exercise' }).click()
      await page.getByRole('radio').first().check()
      await page.getByRole('button', { name: 'Check answer' }).click()
      await page.getByRole('button', { name: 'Finish session', exact: true }).click()
      await expect(page.getByRole('heading', { name: 'Reading complete.' })).toBeVisible()
      await page.reload()
      if (language === 'el') await page.getByRole('button', { name: /Ελληνικά/ }).click()
      await page.getByRole('button', { name: 'Progress', exact: true }).click()
      await expect(page.getByRole('button', { name: 'View session', exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'View session', exact: true }).click()
      await expect(page.getByRole('heading', { name: 'Reading complete.' })).toBeVisible()
      expect(errors).toEqual([])
    } finally {
      if (identifier) expect((await request.delete(`/api/sessions/${identifier}`)).ok()).toBeTruthy()
    }
  })
}

test('mobile navigation fits the viewport and experiments render', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Experiments', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Delayed reading outcomes' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy()
})
