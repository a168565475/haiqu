<script setup lang="ts">
import { computed } from 'vue';
import { sequencePosterUrl } from '@/api/outreach';
import { injectSequenceReview } from '../use-sequence-review';

/** 海报原样；对方语言的那份没有时用英文的 */
const props = defineProps<{ local?: boolean }>();
const { id, detail } = injectSequenceReview();

const poster = computed(() => detail.value?.poster);
const source = computed(() =>
  poster.value
    ? sequencePosterUrl(id.value, { version: poster.value.version, local: props.local && poster.value.has_local })
    : ''
);
</script>

<template>
  <img v-if="poster" class="poster" :src="source" :alt="poster.headline.join(' ')" />
</template>

<style scoped>
.poster {
  display: block;
  width: 100%;
  max-width: 640px;
  aspect-ratio: 5 / 2;
  margin: 14px 0;
  background: var(--erp-color-subtle);
}
</style>
