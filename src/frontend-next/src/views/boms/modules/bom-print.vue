<script setup lang="ts">
import { usePageActive } from '@/composables/usePageActive';
import type { BomPreviewSection } from '@/utils/bomPreview';
import BomPrintDocument from '@/components/boms/BomPrintDocument.vue';
import type { BomDetail } from '@/types/bom';

/** 打印稿放在 body 下，打印时隐藏整个应用，只输出这一份。后台页签的打印稿不能留在 body 里 */
defineProps<{ bom: BomDetail; sections: BomPreviewSection[] }>();
const active = usePageActive();
</script>

<template>
  <Teleport v-if="active" to="body"><BomPrintDocument :bom="bom" :sections="sections" /></Teleport>
</template>

<style lang="scss">
@media print {
  // 共用打印样式会把 #app 设为显示，这里多写一层 html 才能盖过它
  html body:has(> .bom-print-document) > #app,
  html body:has(> .bom-print-document) > :not(.bom-print-document) {
    display: none !important;
  }
}
</style>
