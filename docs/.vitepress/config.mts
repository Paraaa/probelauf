import fs from 'node:fs'
import path from 'node:path'
import { defineConfig } from 'vitepress'
import llmstxt from 'vitepress-plugin-llms'
import { repoLinks } from './repo-links'
import { readingMinutes } from './reading-time'

// Base URL of the repository, e.g. https://github.com/<owner>/probelauf. Links from the docs to
// files outside docs/ (source code, examples) point there. Without it they render as plain text.
const repoUrl = process.env.DOCS_REPO_URL

// Path the site is served under: '/' locally, '/probelauf/' on GitHub Pages (set by docs.yml).
const base = process.env.DOCS_BASE ?? '/'

export default defineConfig({
  // llms.txt and llms-full.txt: the documentation as plain Markdown for language models.
  // Ideas are left out, since nothing on that page is decided.
  vite: {
    plugins: [llmstxt({ domain: 'https://paraaa.github.io', ignoreFiles: ['ideas.md'] })],
  },

  title: 'Probelauf',
  description: 'Test your agent before your users do.',
  lang: 'en-US',
  base,
  cleanUrls: true,
  lastUpdated: true,
  // The favicon isn't rewritten by VitePress, so it gets the base itself.
  head: [['link', { rel: 'icon', type: 'image/svg+xml', href: `${base}brand/probelauf-app-icon.svg` }]],

  // concepts/README.md stays the entry page on GitHub and becomes /concepts/ on the site.
  rewrites: {
    'concepts/README.md': 'concepts/index.md',
  },

  // Reading time for every page read from a Markdown file, shown above its content.
  transformPageData(pageData, { siteConfig }) {
    if (!pageData.filePath || pageData.frontmatter.layout === 'home') return
    const source = fs.readFileSync(path.join(siteConfig.srcDir, pageData.filePath), 'utf-8')
    pageData.frontmatter.readingTime = readingMinutes(source)
  },

  markdown: {
    config: (md) => {
      md.use(repoLinks, { docsDir: path.resolve(__dirname, '..'), repoUrl })
    },
  },

  themeConfig: {
    // The logo is the wordmark, so the text title would repeat it.
    logo: { light: '/brand/probelauf-logo.svg', dark: '/brand/probelauf-logo-dark.svg', alt: 'Probelauf' },
    siteTitle: false,
    nav: [
      { text: 'Overview', link: '/concepts/01-overview' },
      { text: 'Quickstart', link: '/concepts/quickstart' },
      { text: 'Tutorial', link: '/tutorial/' },
      {
        text: 'Reference',
        items: [
          { text: 'All pages', link: '/concepts/' },
          { text: 'Project setup', link: '/concepts/09-project-setup' },
          { text: 'CLI', link: '/concepts/10-cli' },
          { text: 'Glossary', link: '/concepts/glossary' },
          { text: 'Errors', link: '/concepts/errors' },
          { text: 'Changelog', link: '/changelog' },
        ],
      },
      {
        text: 'Extending',
        items: [
          { text: 'Extending Probelauf', link: '/extending' },
          { text: 'Architecture', link: '/architecture' },
          { text: 'Decisions', link: '/decisions' },
          { text: 'Ideas', link: '/ideas' },
        ],
      },
    ],

    sidebar: [
      {
        text: 'Introduction',
        items: [
          { text: 'Overview', link: '/concepts/01-overview' },
          { text: 'Quickstart', link: '/concepts/quickstart' },
        ],
      },
      {
        text: 'Tutorial: the basics',
        collapsed: false,
        items: [
          { text: 'Introduction', link: '/tutorial/' },
          { text: '1. Set up the example environment', link: '/tutorial/01-setup' },
          { text: '2. Connect the system', link: '/tutorial/02-connect' },
          { text: '3. A first scenario', link: '/tutorial/03-first-scenario' },
          { text: '4. Repeats and noise', link: '/tutorial/04-repeats-and-noise' },
          { text: '5. Scenarios from traces', link: '/tutorial/05-drafting' },
          { text: '6. Release a benchmark', link: '/tutorial/06-release' },
          { text: '7. Check a change', link: '/tutorial/07-check-a-change' },
        ],
      },
      {
        text: 'Tutorial: integrate a system',
        collapsed: false,
        items: [
          { text: '8. Integrate a system', link: '/tutorial/08-integrate' },
          { text: '9. Draft from its chats', link: '/tutorial/09-draft-ticketing' },
        ],
      },
      {
        text: 'Tutorial: improve the agent',
        collapsed: false,
        items: [{ text: '10. Let a model improve the prompt', link: '/tutorial/10-optimize' }],
      },
      {
        text: 'Concepts',
        items: [
          { text: 'Scenario', link: '/concepts/02-scenario' },
          { text: 'Environment', link: '/concepts/03-environment' },
          { text: 'Agent', link: '/concepts/04-agent' },
          { text: 'Checks', link: '/concepts/05-checks' },
          { text: 'Run', link: '/concepts/06-run' },
          { text: 'Benchmarks and versioning', link: '/concepts/07-benchmarks' },
          { text: 'Comparing runs', link: '/concepts/08-comparing-runs' },
        ],
      },
      {
        text: 'Guides',
        items: [
          { text: 'Integrating your own system', link: '/concepts/11-integrating' },
          { text: 'Writing good scenarios', link: '/concepts/13-writing-scenarios' },
          { text: 'Drafting from traces', link: '/concepts/12-drafting' },
          { text: 'Optimizing prompts', link: '/concepts/14-optimizing' },
        ],
      },
      {
        text: 'Reference',
        items: [
          { text: 'All pages', link: '/concepts/' },
          { text: 'Project setup', link: '/concepts/09-project-setup' },
          { text: 'CLI', link: '/concepts/10-cli' },
          { text: 'Errors', link: '/concepts/errors' },
          { text: 'Glossary', link: '/concepts/glossary' },
          { text: 'References', link: '/references' },
          { text: 'Changelog', link: '/changelog' },
        ],
      },
      {
        text: 'Extending Probelauf',
        items: [
          { text: 'Overview', link: '/extending' },
          { text: 'Architecture', link: '/architecture' },
          { text: 'Decisions', link: '/decisions' },
          { text: 'Ideas', link: '/ideas' },
        ],
      },
    ],

    outline: [2, 3],
    search: { provider: 'local' },
    socialLinks: repoUrl ? [{ icon: 'github', link: repoUrl }] : [],
    editLink: repoUrl
      ? { pattern: `${repoUrl}/edit/main/docs/:path`, text: 'Edit this page' }
      : undefined,
  },
})
