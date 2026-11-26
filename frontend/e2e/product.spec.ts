/** Keyboard use, theme persistence, unsaved-edit protection and the second sample, in a real browser. */
import { expect, test } from '@playwright/test'

test('the workspace can be used from the keyboard', async ({ page, request }) => {
  const project = await (await request.post('/api/demo')).json()
  await page.goto(`/app/projects/${project.id}`)
  await expect(page.getByRole('heading', { name: 'Research workflow' })).toBeVisible()

  // skip link is the first stop and moves to the content
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()

  // the copilot: open with Enter, focus moves in, Escape returns it
  const launcher = page.getByRole('button', { name: 'Ask assistant' })
  await launcher.focus()
  await page.keyboard.press('Enter')
  const question = page.getByRole('textbox', { name: 'Your question' })
  await expect(question).toBeFocused()
  await page.keyboard.type('What is a residual plot?')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('log')).toContainText('A residual is the actual value')
  await question.focus()
  await page.keyboard.press('Escape')
  await expect(launcher).toBeFocused()

  // dialogs keep focus inside and give it back
  const edit = page.getByRole('button', { name: 'Edit', exact: true })
  await edit.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog')
  for (let i = 0; i < 14; i++) {
    await page.keyboard.press('Tab')
    expect(await dialog.evaluate((node) => node.contains(document.activeElement))).toBe(true)
  }
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(edit).toBeFocused()

  // every focused control in the header area shows a visible focus indicator
  await edit.blur()
  await edit.focus()
  await page.keyboard.press('Shift+Tab')
  const outline = await page.evaluate(() => getComputedStyle(document.activeElement!).outlineStyle)
  expect(outline).not.toBe('none')

  await request.delete(`/api/projects/${project.id}`)
})

test('theme persists and unsaved edits survive the browser Back button', async ({ page, request }) => {
  const project = await (await request.post('/api/demo?sample=spring')).json()
  await page.goto('/app/settings')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  for (const radio of await page.getByRole('radio').all()) {
    const box = (await radio.boundingBox())!
    expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(24)
  }
  await page.getByRole('radio', { name: /Dark/ }).check()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('radio', { name: /Dark/ })).toBeChecked()
  await page.getByRole('radio', { name: /Light/ }).check()

  await page.goto(`/app/projects/${project.id}`)
  await page.getByRole('navigation', { name: 'Project sections' }).getByRole('link', { name: 'Data', exact: true }).click()
  const note = page.getByLabel('Description of mass_grams')
  await note.fill('typed but not saved')
  const messages: string[] = []
  page.once('dialog', (d) => { messages.push(d.message()); void d.dismiss() })
  await page.goBack()
  await expect.poll(() => messages).toEqual(['You have unsaved changes. Leave and discard them?'])
  await expect(note).toHaveValue('typed but not saved')
  await expect(page).toHaveURL(/\/data$/)
  page.once('dialog', (d) => void d.accept())
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'Research workflow' })).toBeVisible()

  // the second sample: a rising, nearly straight relationship where decay is correctly refused
  await page.goto(`/app/projects/${project.id}/analysis`)
  await page.getByRole('button', { name: 'Run analysis' }).click()
  await expect(page.getByTestId('analysis-results')).toBeVisible()
  await page.goto(`/app/projects/${project.id}/models`)
  const exponential = page.getByRole('region', { name: 'Exponential decay model' })
  await expect(exponential).toContainText(/cannot be identified|do not follow exponential decay/)
  await expect(page.getByText('Simulated sample data').first()).toBeVisible()

  await request.delete(`/api/projects/${project.id}`)
})

test('a PNG exported in dark mode is drawn with the light palette', async ({ page, request }) => {
  const project = await (await request.post('/api/demo')).json()
  await page.addInitScript(() => localStorage.setItem('labmate-theme', 'dark'))
  await page.goto(`/app/projects/${project.id}/charts`)
  await expect(page.locator('.recharts-line-dot')).toHaveCount(21)
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'PNG' }).click()
  const file = await (await download).path()
  const { readFileSync } = await import('node:fs')
  const dataUrl = `data:image/png;base64,${readFileSync(file).toString('base64')}`
  const counts = await page.evaluate(async (source) => {
    const image = new Image()
    image.src = source
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = image.width
    canvas.height = image.height
    const context = canvas.getContext('2d')!
    context.drawImage(image, 0, 0)
    const pixels = context.getImageData(0, 0, image.width, image.height).data
    let seriesColour = 0
    let black = 0
    for (let i = 0; i < pixels.length; i += 4) {
      const [r, g, b] = [pixels[i], pixels[i + 1], pixels[i + 2]]
      if (Math.abs(r - 14) < 12 && Math.abs(g - 116) < 12 && Math.abs(b - 144) < 12) seriesColour++ // light --color-chart-data
      if (r < 8 && g < 8 && b < 8) black++
    }
    return { seriesColour, black, total: pixels.length / 4 }
  }, dataUrl)
  expect(counts.seriesColour).toBeGreaterThan(200)
  expect(counts.black / counts.total).toBeLessThan(0.02) // unresolved CSS variables would render black
  await request.delete(`/api/projects/${project.id}`)
})
