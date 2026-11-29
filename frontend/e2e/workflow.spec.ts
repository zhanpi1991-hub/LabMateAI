import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const SAMPLE = fileURLToPath(new URL('../../backend/app/sample_data/temperature_change_simulated.csv', import.meta.url))

function watchErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(`${m.text()} ${m.location().url}`))
  return errors
}

test('complete research workflow', async ({ page }) => {
  const errors = watchErrors(page)
  const tab = (name: string) => page.getByRole('navigation', { name: 'Project sections' }).getByRole('link', { name, exact: true }).click()

  await test.step('open the application', async () => {
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Your Research. Your Data. Your Discovery.')
    await page.getByRole('link', { name: 'Start Research' }).first().click()
    await expect(page.getByRole('heading', { name: 'Welcome to your lab' })).toBeVisible()
  })

  await test.step('create a project with a research question', async () => {
    await page.getByRole('button', { name: 'Create New Research' }).first().click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Research title').fill('Cooling of hot water')
    await dialog.getByLabel('Research question').fill('How does water temperature change over time?')
    await dialog.getByLabel('Hypothesis').fill('Temperature decreases, fastest at the start.')
    await dialog.getByRole('button', { name: 'Create project' }).click()
    await expect(page.getByRole('heading', { level: 1, name: 'Cooling of hot water' })).toBeVisible()
  })

  await test.step('make and edit a planning worksheet', async () => {
    await tab('Experiment')
    await expect(page.getByText('LabMate does not generate practical procedures')).toBeVisible()
    await expect(page.getByLabel('Available equipment')).toHaveCount(0)
    await page.getByRole('button', { name: 'Create planning worksheet' }).click()
    await expect(page.getByText('NOT written by a language model')).toBeVisible()
    for (const gone of ['Experimental methodology', 'Materials and equipment', 'Data collection plan']) {
      await expect(page.getByRole('heading', { name: gone })).toHaveCount(0)
    }
    await page.getByRole('button', { name: 'Edit worksheet' }).click()
    await page.getByRole('textbox', { name: 'Independent variables' }).fill('Time in seconds')
    await page.getByRole('textbox', { name: /Safety concerns to raise/ }).fill('E2E-CONCERN ask the supervising adult')
    await page.getByRole('button', { name: 'Save worksheet' }).click()
    await expect(page.getByText('Edited by you')).toBeVisible()
    await expect(page.getByTestId('review-state')).toContainText('No qualified adult review is recorded')
    await page.getByRole('button', { name: 'Mark that I have read it' }).click()
    await expect(page.getByTestId('review-state')).toContainText('You marked it as read')
    await expect(page.getByTestId('review-state')).toContainText('No qualified adult review is recorded')
    await page.getByRole('button', { name: 'Check my worksheet' }).click()
    await expect(page.getByRole('region', { name: 'Check my worksheet result' })).toContainText('to a qualified adult before any practical work')
  })

  await test.step('upload a CSV and preview it', async () => {
    await tab('Data')
    await page.getByLabel('Upload CSV file').setInputFiles({ name: 'bad.csv', mimeType: 'text/csv', buffer: Buffer.from('a,b\n1,2,3\n') })
    await expect(page.getByRole('alert')).toContainText('Line 2 has 3 fields')
    await page.getByLabel('Upload CSV file').setInputFiles({ name: 'cooling_run.csv', mimeType: 'text/csv', buffer: readFileSync(SAMPLE) })
    await expect(page.getByRole('cell', { name: '79.8' })).toBeVisible()
    await expect(page.getByText('Rows 1–15 of 21')).toBeVisible()
    await page.getByRole('button', { name: 'Next' }).click()
    await expect(page.getByRole('cell', { name: '37.2' })).toBeVisible()
  })

  await test.step('run the analysis', async () => {
    await tab('Analysis')
    await page.getByRole('button', { name: 'Run analysis' }).click()
    const results = page.getByTestId('analysis-results')
    const reading = results.getByRole('region', { name: 'What this fit can tell you' })
    await expect(reading).toContainText('No overall direction is described')
    await expect(results.getByText('decreasing')).toHaveCount(0)
    await expect(results.getByRole('row', { name: /temperature_celsius 21 0/ })).toContainText('79.8')
    await expect(results.getByText(/relationship may be non-linear/)).toBeVisible()
    const download = page.waitForEvent('download')
    await results.getByRole('button', { name: 'Statistics CSV' }).click()
    expect(readFileSync(await (await download).path(), 'utf8')).toContain('temperature_celsius,21,0,')
  })

  await test.step('compare models, inspect residuals and rates', async () => {
    await tab('Models')
    const view = page.getByTestId('models')
    await expect(view.getByRole('region', { name: 'Linear model' })).toContainText('RMSE2.19')
    await expect(view.getByRole('region', { name: 'Exponential decay model' })).toContainText('RMSE0.1565')
    await expect(view.getByRole('group', { name: /^Observed temperature_celsius/ }).locator('.recharts-line')).toHaveCount(2)

    const linear = view.getByRole('region', { name: 'Linear residuals' })
    const exponential = view.getByRole('region', { name: 'Exponential residuals' })
    await expect(linear).toContainText('Possible systematic pattern')
    await expect(linear.locator('.residual-flagged')).not.toHaveCount(0)
    await expect(exponential).toContainText('No systematic pattern was flagged')
    // both residual plots share a vertical scale, so their sizes can be compared
    const ticks = (region: typeof linear) => region.locator('.recharts-yAxis-tick-labels .recharts-cartesian-axis-tick-value').allTextContents()
    for (const region of [linear, exponential]) {
      await expect.poll(() => ticks(region)).toEqual(['-5', '-2.5', '0', '2.5', '5'])
    }
    await linear.locator('.recharts-scatter-symbol, .residual-flagged').first().hover()
    await expect(linear.locator('.recharts-tooltip-wrapper')).toContainText('Residual')
    await view.getByRole('button', { name: 'Actual vs predicted' }).click()
    await expect(view.getByRole('group', { name: 'Linear model: actual against predicted values' })).toBeVisible()
    await view.getByRole('button', { name: 'Residual plot' }).click()

    await expect(view.getByRole('region', { name: 'Early interval' })).toContainText('Rows (n): 11')
    await expect(view.getByRole('region', { name: 'Late interval' })).toContainText('Rows (n): 10')
    await expect(view).toContainText('Estimated sample rates: early -0.04644, late -0.02359')
    await expect(view).toContainText('LabMate does not compare the two rates')
    await expect(view).not.toContainText('1.97 times')
    await expect(view).toContainText('No statistical test of the difference was performed')

    await view.getByLabel('Early / late split (x)').fill('60')
    await view.getByRole('button', { name: 'Update comparison' }).click()
    await expect(view.getByRole('region', { name: 'Early interval' })).toContainText('this one has 2 row(s)')
    await view.getByLabel('Early / late split (x)').fill('300')
    await view.getByRole('button', { name: 'Update comparison' }).click()
    await expect(view.getByRole('region', { name: 'Early interval' })).toContainText('Rows (n): 6')
    await view.getByRole('button', { name: 'Reset to defaults' }).click()
    await expect(view.getByRole('region', { name: 'Early interval' })).toContainText('Rows (n): 11')
  })

  await test.step('view charts and export one', async () => {
    await tab('Charts')
    await expect(page.locator('.recharts-line-dot')).toHaveCount(21)
    for (const kind of ['Scatter', 'Histogram', 'Correlation', 'Bar', 'Line']) {
      await page.getByRole('group', { name: 'Chart type' }).getByRole('button', { name: kind }).click()
      if (kind === 'Correlation') await expect(page.getByRole('table')).toBeVisible()
      else await expect(page.locator('svg.recharts-surface').first()).toBeVisible()
    }
    await expect(page.locator('.recharts-line-dot')).toHaveCount(21)
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'PNG' }).click()
    const png = readFileSync(await (await download).path())
    expect(png.subarray(1, 4).toString()).toBe('PNG')
    expect(png.length).toBeGreaterThan(5000)
    await expect(page.getByText('Time (s)').first()).toBeVisible()
    await page.getByRole('button', { name: 'Explain this graph' }).click()
    await expect(page.getByRole('region', { name: 'Explain this graph result' })).toContainText('NOT written by a language model')
  })

  await test.step('request an interpretation', async () => {
    await tab('Interpretation')
    await page.getByRole('button', { name: 'Create offline summary' }).click()
    await expect(page.getByRole('heading', { name: 'Hypothesis assessment: Inconclusive' })).toBeVisible()
    await expect(page.getByTestId('interpretation')).toContainText('NOT written by a language model')
  })

  await test.step('ask the assistant', async () => {
    await page.getByRole('button', { name: 'Ask assistant' }).click()
    const panel = page.getByRole('complementary', { name: 'Research assistant' })
    await panel.getByLabel('Your question').fill('What does my data show?')
    await panel.getByRole('button', { name: 'Send question' }).click()
    await expect(panel).toContainText('Linear fit of temperature_celsius vs time_seconds')
    await panel.getByRole('button', { name: 'Close assistant' }).click()
  })

  await test.step('generate, edit and export the report', async () => {
    await tab('Report')
    await page.getByRole('button', { name: 'Generate report' }).click()
    const report = page.getByTestId('report')
    await expect(report.getByRole('heading', { name: 'Future Research Directions' })).toBeVisible()
    await expect(report).toContainText('[Requires user input')
    await expect(report.locator('.recharts-line-dot')).toHaveCount(21)
    await page.getByRole('button', { name: 'Draft the discussion section' }).click()
    await page.getByRole('button', { name: 'Insert into section' }).click()
    await expect(page.getByRole('textbox', { name: 'Discussion' })).toHaveValue(/Offline fallback template, not written by a language model/)
    await page.getByRole('textbox', { name: 'Conclusion' }).fill('The water temperature fell during the recorded period.')
    await page.getByRole('button', { name: 'Save report' }).click()
    await expect(report).toContainText('The water temperature fell during the recorded period.')

    const download = page.waitForEvent('download')
    await page.getByRole('link', { name: 'Export Markdown' }).click()
    const markdown = readFileSync(await (await download).path(), 'utf8')
    expect(markdown).toContain('# Cooling of hot water')
    expect(markdown).toContain('## Safety information (added by LabMate)')
    expect(markdown).toContain('LabMate does not determine whether a real-world experiment is safe.')
    expect(markdown).toContain('No qualified adult review is recorded.')
    expect(markdown).toContain('E2E-CONCERN ask the supervising adult')
    expect(markdown).toContain('## Unchecked author notes (typed text, not verified or approved)')
    expect(markdown).not.toContain('Drafted with LabMate AI')
    expect(markdown).not.toContain('**Procedure**')
    expect(markdown).toContain('Offline fallback template, not written by a language model')
    expect(markdown).toContain('The water temperature fell during the recorded period.')
    expect(markdown).toContain('| temperature_celsius | 21 |')
    expect(markdown).toContain('### Model comparison (calculated)')
    expect(markdown).toContain('### Early and late rates (calculated)')

    await page.evaluate(() => { (window as unknown as { printed: boolean }).printed = false; window.print = () => { (window as unknown as { printed: boolean }).printed = true } })
    await page.getByRole('button', { name: 'Print or save as PDF' }).click()
    await page.waitForFunction(() => (window as unknown as { printed: boolean }).printed)
    await page.emulateMedia({ media: 'print' })
    await expect(page.getByRole('button', { name: 'Edit report' })).toBeHidden()
    await expect(report).toBeVisible()
    await expect(report.getByRole('region', { name: 'Unchecked author notes' })).toContainText('E2E-CONCERN')
    await expect(report.getByRole('region', { name: 'Unchecked author notes' })).toBeVisible()
    await expect(report.getByRole('region', { name: 'Safety information' })).not.toContainText('E2E-CONCERN')
    await expect(report).toContainText('Text typed by the author is not checked, verified or approved by LabMate.')
    await expect(report.getByRole('region', { name: 'Safety information' })).toBeVisible()
    await page.setViewportSize({ width: 794, height: 1123 }) // A4 at 96 dpi
    await page.screenshot({ path: test.info().outputPath('print-layout.png') })
    const pdf = await page.pdf({ format: 'A4' })
    expect(pdf.subarray(0, 4).toString()).toBe('%PDF')
    await test.info().attach('report.pdf', { body: pdf, contentType: 'application/pdf' })
    await page.emulateMedia({ media: 'screen' })
    await page.setViewportSize({ width: 1280, height: 720 })
  })

  await test.step('data persists after reload and the project can be deleted', async () => {
    await page.reload()
    await expect(page.getByTestId('report')).toContainText('The water temperature fell')
    await page.getByRole('button', { name: 'Delete project' }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Delete project' }).click()
    await expect(page.getByRole('heading', { name: 'Start your first research project' })).toBeVisible()
  })

  // the deliberately malformed upload logs one expected 422 in the browser console
  expect(errors.filter((e) => !e.includes('422'))).toEqual([])
})

test('demo project and mobile layout', async ({ page }) => {
  const errors = watchErrors(page)
  await page.setViewportSize({ width: 375, height: 812 })
  const noSidewaysScroll = async (where: string) => {
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow, `horizontal overflow on ${where}`).toBeLessThanOrEqual(0)
  }

  await page.goto('/')
  await noSidewaysScroll('landing')
  await page.goto('/app')
  await page.getByRole('button', { name: 'Load demo project' }).first().click()
  await expect(page.getByRole('heading', { name: 'Research workflow' })).toBeVisible()
  await expect(page.getByText('Simulated sample data').first()).toBeVisible()
  await noSidewaysScroll('overview of new sample')
  await page.goto(`${page.url()}/data`)
  await expect(page.getByRole('cell', { name: '79.8' })).toBeVisible()
  const crumbs = await page.getByRole('navigation', { name: 'Breadcrumb' }).boundingBox()
  expect(crumbs!.height, 'breadcrumbs stay on one line on a phone').toBeLessThan(36)
  const launcher = await page.getByRole('button', { name: 'Ask assistant' }).boundingBox()
  expect(launcher!.width).toBeLessThanOrEqual(48)
  await noSidewaysScroll('data')

  const base = page.url().replace(/\/data.*$/, '')
  await page.goto(`${base}/analysis`)
  await expect(page.getByRole('button', { name: 'Run analysis' })).toBeVisible()
  // Record the widest layout at EVERY page change, starting before the click. A chart that is briefly
  // wider than the screen before it measures itself is then caught every time, not only when timing is unlucky.
  const watchWidth = () => page.evaluate(() => {
    const state = window as unknown as { widest: number }
    state.widest = 0
    new MutationObserver(() => {
      state.widest = Math.max(state.widest, document.documentElement.scrollWidth - window.innerWidth)
    }).observe(document.body, { subtree: true, childList: true, attributes: true })
  })
  const widest = () => page.evaluate(() => (window as unknown as { widest: number }).widest)
  await watchWidth()
  await page.getByRole('button', { name: 'Run analysis' }).click()
  await expect(page.getByTestId('analysis-results').locator('svg.recharts-surface')).toBeVisible()
  expect(await widest(), 'widest overflow while analysis results render').toBeLessThanOrEqual(0)
  await watchWidth()
  await page.getByRole('navigation', { name: 'Project sections' }).getByRole('link', { name: 'Models', exact: true }).click()
  await expect(page.getByTestId('models').locator('svg.recharts-surface').first()).toBeVisible()
  await expect(page.getByTestId('models').locator('svg.recharts-surface')).toHaveCount(4)
  expect(await widest(), 'widest overflow while the model charts render').toBeLessThanOrEqual(0)
  await page.getByRole('navigation', { name: 'Project sections' }).getByRole('link', { name: 'Analysis', exact: true }).click()
  await expect(page.getByTestId('analysis-results')).toBeVisible()
  await noSidewaysScroll('analysis')
  await page.goto(`${base}/report`)
  await page.getByRole('button', { name: 'Generate report' }).click()
  await expect(page.getByTestId('report')).toContainText('SIMULATED sample data')
  await noSidewaysScroll('report')
  for (const tab of ['', '/experiment', '/models', '/charts', '/interpretation']) {
    await page.goto(base + tab)
    await expect(page.getByRole('navigation', { name: 'Project sections' })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await noSidewaysScroll(tab || 'overview')
  }
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole('link', { name: 'Dashboard' }).first().click()
  await expect(page.getByRole('heading', { name: 'Welcome to your lab' })).toBeVisible()
  await noSidewaysScroll('dashboard')
  expect(errors).toEqual([])
})
