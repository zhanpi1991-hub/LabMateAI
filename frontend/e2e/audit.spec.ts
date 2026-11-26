/** Every page at phone, tablet and desktop widths: layout, accessibility and console errors. */
import AxeBuilder from '@axe-core/playwright'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const RUNS = [
  { width: 375, theme: 'light' }, { width: 768, theme: 'light' }, { width: 1440, theme: 'light' },
  { width: 375, theme: 'dark' }, { width: 768, theme: 'dark' }, { width: 1440, theme: 'dark' },
]
const TABS = ['', '/experiment', '/data', '/analysis', '/models', '/charts', '/interpretation', '/report']

async function seed(request: APIRequestContext) {
  const project = await (await request.post('/api/demo')).json()
  const [dataset] = await (await request.get(`/api/projects/${project.id}/datasets`)).json()
  const analysis = await (await request.post(`/api/datasets/${dataset.id}/analyses`, { data: {} })).json()
  await request.post(`/api/analyses/${analysis.id}/interpret`, { data: {} })
  await request.post(`/api/projects/${project.id}/experiments`, {
    data: { topic: 'Cooling of hot water', research_question: 'How fast does it cool?', equipment: 'cup, thermometer' },
  })
  await request.post(`/api/projects/${project.id}/reports`)
  const empty = await (await request.post('/api/projects', { data: { title: 'Empty project with a very long title '.repeat(4) } })).json()
  return { full: project.id as number, empty: empty.id as number }
}

async function settle(page: Page) {
  await page.waitForLoadState('networkidle')
  await expect(page.getByRole('status')).toHaveCount(0)
}

async function inspect(page: Page, name: string, problems: string[]) {
  const layout = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    const small = [...document.querySelectorAll<HTMLElement>('button, select, input:not(.sr-only), a.btn')]
      .filter((el) => {
        // a checkbox is also activated by clicking its label, so the label is its target
        const target = el.matches('input[type=checkbox]') ? (el.closest('label') ?? el) : el
        const box = target.getBoundingClientRect()
        // WCAG 2.2 minimum target size is 24 x 24 CSS pixels
        return box.width > 0 && box.height > 0 && (box.width < 24 || box.height < 24)
      })
      .map((el) => el.outerHTML.slice(0, 90))
    return { overflow: document.documentElement.scrollWidth - width, small }
  })
  if (layout.overflow > 0) problems.push(`${name}: horizontal overflow of ${layout.overflow}px`)
  for (const el of layout.small) problems.push(`${name}: target under 24px: ${el}`)
  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  for (const violation of axe.violations) {
    problems.push(`${name}: [${violation.impact}] ${violation.id} x${violation.nodes.length}: ${violation.nodes[0].target.join(' ')}`)
  }
}

for (const { width, theme } of RUNS) {
  test(`all pages at ${width}px, ${theme} theme`, async ({ page, request }) => {
    test.setTimeout(300_000)
    await page.addInitScript((value) => localStorage.setItem('labmate-theme', value), theme)
    const ids = await seed(request)
    const problems: string[] = []
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => m.type() === 'error' && errors.push(`${m.text()} ${m.location().url}`))
    await page.setViewportSize({ width, height: width < 500 ? 812 : 900 })

    const pages: [string, string][] = [
      ['landing', '/'],
      ['dashboard', '/app'],
      ['projects', '/app/projects'],
      ['settings', '/app/settings'],
      ...TABS.map((t): [string, string] => [`project${t || '/overview'}`, `/app/projects/${ids.full}${t}`]),
      ...TABS.map((t): [string, string] => [`empty${t || '/overview'}`, `/app/projects/${ids.empty}${t}`]),
      ['not-found', '/missing'],
    ]
    for (const [name, url] of pages) {
      await page.goto(url)
      await settle(page)
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
      await inspect(page, name, problems)
      await page.screenshot({ path: test.info().outputPath(`${name.replace(/\//g, '-')}.png`), fullPage: true })
    }

    // the models page with its collapsed content opened and its alternative plot
    await page.goto(`/app/projects/${ids.full}/models`)
    await settle(page)
    await page.getByText('Actual and predicted values', { exact: true }).click()
    await page.getByText('How these models and diagnostics are calculated').click()
    await inspect(page, 'models expanded', problems)
    await page.getByRole('button', { name: 'Actual vs predicted' }).click()
    await inspect(page, 'models actual vs predicted', problems)

    // AI results: a contextual action and a copilot answer (offline in tests)
    await page.goto(`/app/projects/${ids.full}/models`)
    await settle(page)
    await page.getByRole('button', { name: 'Compare the models' }).click()
    await expect(page.getByRole('region', { name: 'Compare the models result' })).toBeVisible()
    await inspect(page, 'AI action result', problems)
    await page.goto(`/app/projects/${ids.full}`)
    await settle(page)
    await page.getByRole('button', { name: 'Ask assistant' }).click()
    await page.getByRole('textbox', { name: 'Your question' }).fill('What does my data show?')
    await page.getByRole('button', { name: 'Send question' }).click()
    await expect(page.getByRole('log')).toContainText('Offline reference')
    await page.getByText('What the copilot can see').click()
    await page.getByText('About this answer').click()
    await inspect(page, 'copilot answer', problems)
    await page.screenshot({ path: test.info().outputPath('copilot.png') })

    // overlays
    await page.goto('/app')
    await settle(page)
    await page.getByRole('button', { name: 'Create New Research' }).first().click()
    await inspect(page, 'create dialog', problems)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await page.goto(`/app/projects/${ids.full}`)
    await settle(page)
    await page.getByRole('button', { name: 'Ask assistant' }).click()
    await inspect(page, 'assistant panel', problems)
    await page.screenshot({ path: test.info().outputPath('assistant.png') })
    await page.getByRole('button', { name: 'Close assistant' }).click()
    if (width < 1024) {
      await page.getByRole('button', { name: 'Open menu', exact: true }).click()
      await inspect(page, 'mobile menu', problems)
    }

    // error state: project that does not exist
    const before = errors.length
    await page.goto('/app/projects/999999')
    await expect(page.getByRole('alert')).toContainText('Project not found')
    await inspect(page, 'missing project', problems)
    errors.length = before

    await request.delete(`/api/projects/${ids.full}`)
    await request.delete(`/api/projects/${ids.empty}`)
    expect.soft(problems, problems.join('\n')).toEqual([])
    expect.soft(errors, errors.join('\n')).toEqual([])
  })
}
