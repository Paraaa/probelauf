<script setup lang="ts">
// Shows the reading time that config.mts stores in the page's frontmatter.
import { useData } from 'vitepress'

const { frontmatter } = useData()
</script>

<template>
  <p v-if="frontmatter.readingTime" class="reading-time">
    {{ frontmatter.readingTime }} min read
  </p>
</template>

<style scoped>
.reading-time {
  margin: 0 0 16px;
  font-size: 14px;
  color: var(--vp-c-text-2);
}
</style>
