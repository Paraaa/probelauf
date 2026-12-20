// The default theme, with the reading time above each page, Mermaid diagrams and a few styles
// in style.css.
import { useRoute } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import { h, nextTick, onMounted, watch } from 'vue'
import { renderMermaid, watchColorScheme } from './mermaid'
import ReadingTime from './ReadingTime.vue'
import './style.css'

export default {
  extends: DefaultTheme,
  Layout: () => h(DefaultTheme.Layout, null, { 'doc-before': () => h(ReadingTime) }),
  setup() {
    const route = useRoute()
    onMounted(() => {
      void renderMermaid()
      watchColorScheme()
    })
    watch(
      () => route.path,
      () => nextTick(() => renderMermaid()),
    )
  },
}
