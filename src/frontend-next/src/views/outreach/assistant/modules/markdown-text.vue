<script setup lang="ts">
import { computed } from 'vue';
import { renderMarkdown } from '../../assistantMarkdown';

const props = defineProps<{ source: string }>();
const html = computed(() => renderMarkdown(props.source));
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown 先转义全部文本 -->
  <div class="markdown" v-html="html" />
</template>

<style scoped lang="scss">
.markdown {
  line-height: 1.75;
  overflow-wrap: anywhere;

  :deep(h2) {
    margin: 18px 0 8px;
    font-size: 17px;
    font-weight: 600;
  }

  :deep(h3) {
    margin: 18px 0 6px;
    font-size: 15px;
    font-weight: 600;
  }

  :deep(:is(h4, h5)) {
    margin: 12px 0 4px;
    font-weight: 600;
  }

  > :deep(:first-child) {
    margin-top: 0;
  }

  :deep(p) {
    margin: 6px 0;
  }

  :deep(:is(ul, ol)) {
    margin: 6px 0;
    padding-left: 20px;
  }

  :deep(ul) {
    list-style: disc;
  }

  :deep(ol) {
    list-style: decimal;
  }

  :deep(blockquote) {
    margin: 8px 0;
    padding: 6px 12px;
    background: var(--erp-color-subtle);
  }

  :deep(table) {
    width: 100%;
    margin: 8px 0;
    border-collapse: collapse;
  }

  :deep(:is(th, td)) {
    padding: 6px 8px;
    border: 1px solid var(--erp-color-border);
    text-align: left;
    vertical-align: top;
  }

  :deep(th) {
    background: var(--erp-color-subtle);
    font-weight: 600;
  }

  :deep(code) {
    padding: 0 4px;
    border-radius: 4px;
    background: var(--erp-color-subtle);
  }
}
</style>
