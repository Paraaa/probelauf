// Renders ```mermaid blocks in the browser. Only `mermaid` itself is needed, loaded on the
// first page that has a diagram, so no bundler settings are involved. The source is kept on
// the element, so a diagram is drawn again when the reader switches between light and dark.

const BLOCKS = 'div.language-mermaid, div.mermaid[data-source]'
let counter = 0

export async function renderMermaid(): Promise<void> {
  const blocks = Array.from(document.querySelectorAll<HTMLElement>(BLOCKS))
  if (blocks.length === 0) return
  const { default: mermaid } = await import('mermaid')
  const dark = document.documentElement.classList.contains('dark')
  mermaid.initialize({ startOnLoad: false, theme: dark ? 'dark' : 'default' })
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
