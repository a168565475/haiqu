<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { renderMarkdown } from '@/views/outreach/assistantMarkdown';
import { markReferences, placeReferences } from './reference-links';

/** links：单号 → 站内地址，正文里出现的单号变成能点的链接 */
const props = defineProps<{ source: string; links?: Record<string, string> }>();
const router = useRouter();

const html = computed(() => {
  const marked = markReferences(props.source, props.links ?? {});
  return placeReferences(renderMarkdown(marked.text), marked.references);
});

function openLink(event: MouseEvent) {
  const link = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[data-reference]');
  if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  router.push(link.getAttribute('href')!);
}
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown 先转义全部文本，链接只用校验过的站内地址 -->
  <div class="markdown" @click="openLink" v-html="html" />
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

  :deep(a) {
    color: var(--erp-color-brand);

    &:hover {
      text-decoration: underline;
    }
  }

  :deep(code) {
    padding: 0 4px;
    border-radius: 4px;
    background: var(--erp-color-subtle);
  }
}
</style>
