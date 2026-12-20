// Renders ```mermaid blocks in the browser. Only `mermaid` itself is needed, loaded on the
// first page that has a diagram, so no bundler settings are involved. The source is kept on
// the element, so a diagram is drawn again when the reader switches between light and dark.

const BLOCKS = 'div.language-mermaid, div.mermaid[data-source]'
let counter = 0
let iconsRegistered = false

// Colours of the site's light and dark theme. Diagrams set only the accent of their boxes
// (`classDef`), with transparent fills, so they work on both backgrounds.
const LIGHT = {
  background: '#ffffff',
  primaryColor: '#f6f6f7',
  primaryBorderColor: '#c2c2c4',
  primaryTextColor: '#1b1b1f',
  secondaryColor: '#f6f6f7',
  tertiaryColor: '#f6f6f7',
  lineColor: '#8e8e93',
  textColor: '#3c3c43',
  edgeLabelBackground: '#ffffff',
  clusterBkg: 'transparent',
  clusterBorder: '#c2c2c4',
}
const DARK = {
  background: '#1b1b1f',
  primaryColor: '#202127',
  primaryBorderColor: '#3c3f44',
  primaryTextColor: '#dfdfd6',
  secondaryColor: '#202127',
  tertiaryColor: '#202127',
  lineColor: '#8b8b93',
  textColor: '#c8c8c0',
  edgeLabelBackground: '#1b1b1f',
  clusterBkg: 'transparent',
  clusterBorder: '#3c3f44',
}

export async function renderMermaid(): Promise<void> {
  const blocks = Array.from(document.querySelectorAll<HTMLElement>(BLOCKS))
  if (blocks.length === 0) return
  const { default: mermaid } = await import('mermaid')
  // Open-source icons for icon shapes, e.g. `A@{ icon: "lucide:database", label: "data" }`.
  if (!iconsRegistered) {
    mermaid.registerIconPacks([
      { name: 'lucide', loader: () => import('@iconify-json/lucide/icons.json').then((m) => m.default) },
    ])
    iconsRegistered = true
  }
  const dark = document.documentElement.classList.contains('dark')
  const font = getComputedStyle(document.body).fontFamily
  mermaid.initialize({
    startOnLoad: false,
    theme: 'base',
    themeVariables: { ...(dark ? DARK : LIGHT), fontFamily: font, fontSize: '15px' },
  })
  for (const block of blocks) {
    const source = block.dataset.source ?? block.querySelector('code')?.textContent ?? ''
    // Render in place, inside the page's styles, so that text is measured as it will be shown.
    const figure = document.createElement('div')
    figure.className = 'mermaid'
    figure.dataset.source = source
    block.replaceWith(figure)
    try {
      const { svg } = await mermaid.render(`mermaid-${counter++}`, source, figure)
      figure.innerHTML = svg
    } catch (error) {
      console.error('mermaid:', error)
    }
  }
}

export function watchColorScheme(): void {
  let dark = document.documentElement.classList.contains('dark')
  new MutationObserver(() => {
    const now = document.documentElement.classList.contains('dark')
    if (now !== dark) {
      dark = now
      void renderMermaid()
    }
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
}
