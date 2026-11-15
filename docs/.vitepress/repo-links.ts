import path from 'node:path'
import type MarkdownIt from 'markdown-it'

interface Options {
  /** Absolute path of the docs/ folder (the VitePress source dir). */
  docsDir: string
  /** Repository base URL. Without it, links out of docs/ render as plain text. */
  repoUrl?: string
}

/**
 * Rewrite relative links that leave docs/ (e.g. ``../../src/probelauf/run.py``).
 *
 * The pages link to source files so they read well on GitHub. On the site those files don't
 * exist, so the links point to the repository instead, or are dropped if no URL is known.
 */
export function repoLinks(md: MarkdownIt, { docsDir, repoUrl }: Options): void {
  const repoRoot = path.dirname(docsDir)

  md.core.ruler.push('repo_links', (state) => {
    const relativePath: string | undefined = state.env.relativePath
    if (!relativePath) return
    const pageDir = path.dirname(path.join(docsDir, relativePath))

    for (const block of state.tokens) {
      const children = block.children ?? []
      const open: number[] = []
      for (const token of children) {
        if (token.type === 'link_open') {
          const href = token.attrGet('href') ?? ''
          const target = outsideTarget(href, pageDir, docsDir)
          if (target === null) {
            open.push(0)
            continue
          }
          const repoPath = path.relative(repoRoot, target).split(path.sep).join('/')
          if (repoUrl) {
            token.attrSet('href', `${repoUrl.replace(/\/$/, '')}/blob/main/${repoPath}`)
            open.push(0)
          } else {
            token.type = 'html_inline'
            token.content = ''
            open.push(1)
          }
        } else if (token.type === 'link_close') {
          if (open.pop() === 1) {
            token.type = 'html_inline'
            token.content = ''
          }
        }
      }
    }
  })
}

function outsideTarget(href: string, pageDir: string, docsDir: string): string | null {
  if (!href || /^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith('#') || href.startsWith('/')) {
    return null
  }
  const target = path.resolve(pageDir, href.split('#')[0])
  const rel = path.relative(docsDir, target)
  return rel.startsWith('..') ? target : null
}
