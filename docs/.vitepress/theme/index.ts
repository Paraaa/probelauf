// The default theme, with the reading time above each page and a few styles in style.css.
import DefaultTheme from 'vitepress/theme'
import { h } from 'vue'
import ReadingTime from './ReadingTime.vue'
import './style.css'

export default {
  extends: DefaultTheme,
  Layout: () => h(DefaultTheme.Layout, null, { 'doc-before': () => h(ReadingTime) }),
}
