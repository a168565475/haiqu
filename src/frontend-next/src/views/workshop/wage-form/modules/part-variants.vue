<script setup lang="ts">
import { computed } from 'vue';
import type { PartVariant } from '@/types/workshopReporting';
import { orderText } from '../wage-line';

/** 一个部位用在哪些款色上：一款一行，右边是订单数量 */
const props = defineProps<{
  label: string;
  variants?: PartVariant[];
}>();

/** 规格各款不同时，把规格写在各自的颜色上面 */
const groups = computed(() =>
  (props.variants ?? []).map(variant => ({ ...variant, title: props.variants!.length > 1 ? variant.label : '' }))
);
</script>

<template>
  <div class="part">
    <strong class="block break-words font-500">{{ variants?.length === 1 ? variants[0]!.label : label }}</strong>
    <div v-for="group in groups" :key="group.label">
      <span v-if="group.title" class="block break-words">{{ group.title }}</span>
      <ul>
        <li v-for="product in group.products" :key="product.id" class="flex justify-between gap-24px text-secondary">
          <span class="min-w-0 break-words">{{ product.color }}</span>
          <span class="shrink-0">{{ orderText([product]) }}</span>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped lang="scss">
.part {
  padding: 6px 0;
  font-size: 13px;
  line-height: 22px;
  white-space: normal;
}
</style>
