export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const safeFilename = (name: string) =>
  name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'export'

/** CSV cell with spreadsheet formula-injection protection for text values. */
export function csvCell(value: unknown): string {
  if (value === null || value === undefined) return ''
  let text = String(value)
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export const toCsv = (rows: unknown[][]) => rows.map((row) => row.map(csvCell).join(',')).join('\n') + '\n'

/**
 * A serialised SVG cannot see the page's CSS variables, so they are replaced with their values.
 * The light palette is used because the exported image has a white background.
 */
export function inlineThemeColours(root: Element) {
  const probe = document.createElement('div')
  probe.dataset.theme = 'light'
  probe.hidden = true
  document.body.append(probe)
  const styles = getComputedStyle(probe)
  const resolve = (value: string) =>
    value.replace(/var\((--[\w-]+)\)/g, (_, name: string) => styles.getPropertyValue(name).trim() || '#1f2945')
  for (const element of [root, ...root.querySelectorAll('*')]) {
    for (const attribute of [...element.attributes]) {
      if (attribute.value.includes('var(')) element.setAttribute(attribute.name, resolve(attribute.value))
    }
  }
  probe.remove()
}

/** Renders the chart's SVG to a PNG with a title baked in. */
export async function downloadChartPng(container: HTMLElement, title: string, filename: string) {
  const svg = container.querySelector<SVGSVGElement>('svg.recharts-surface')
  if (!svg) throw new Error('The chart is not ready to export yet.')
  const { width, height } = svg.getBoundingClientRect()
  const clone = svg.cloneNode(true) as SVGSVGElement
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  clone.setAttribute('width', String(width))
  clone.setAttribute('height', String(height))
  clone.style.fontFamily = 'sans-serif'
  inlineThemeColours(clone)
  const url = URL.createObjectURL(
    new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml;charset=utf-8' }),
  )
  try {
    const image = new Image()
    await new Promise((resolve, reject) => {
      image.onload = resolve
      image.onerror = () => reject(new Error('Could not render the chart image.'))
      image.src = url
    })
    const scale = 2
    const header = 36
    const canvas = document.createElement('canvas')
    canvas.width = width * scale
    canvas.height = (height + header) * scale
    const context = canvas.getContext('2d')!
    context.scale(scale, scale)
    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, width, height + header)
    context.fillStyle = '#172236'
    context.font = '600 15px sans-serif'
    context.fillText(title, 12, 23, width - 24)
    context.drawImage(image, 0, header, width, height)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
    if (!blob) throw new Error('Could not create the PNG file.')
    downloadBlob(filename, blob)
  } finally {
    URL.revokeObjectURL(url)
  }
}
