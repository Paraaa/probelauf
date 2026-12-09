// Reading time per page, computed from the Markdown source at build time.

/** Words a reader gets through per minute. Low, because the pages are technical. */
export const WORDS_PER_MINUTE = 100

/**
 * Count the words a reader reads in a Markdown page.
 *
 * Left out: frontmatter, fenced code blocks and imported snippets (code is skimmed, not
 * read word by word), HTML comments, link targets and container markers.
 */
export function countWords(markdown: string): number {
  const prose = markdown
    .replace(/^---\n[\s\S]*?\n---\n/, '')
    .replace(/^(`{3,}|~{3,})[^\n]*\n[\s\S]*?^\1\s*$/gm, '')
    .replace(/^<<<.*$/gm, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/\]\([^)]*\)/g, ']')
    .replace(/^:::.*$/gm, '')
  return prose.split(/\s+/).filter((token) => /[\p{L}\p{N}]/u.test(token)).length
}

/** Minutes to read a page, at least one. */
export function readingMinutes(markdown: string): number {
  return Math.max(1, Math.round(countWords(markdown) / WORDS_PER_MINUTE))
}
