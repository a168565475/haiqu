<script setup lang="ts">
import { computed } from 'vue';
import type { PartVariant } from '@/types/workshopReporting';
import { orderText } from '../wage-line';

/** 一个部位用在哪些款色上：一款一行，右边是订单数量 */
const props = defineProps<{
  label: string;
  variants?: PartVariant[];
  /** 整单一共几款；选项多、又每款都用时只写一行合计 */
  allCount?: number;
}>();

const products = computed(() => (props.variants ?? []).flatMap(variant => variant.products));
const folded = computed(
  () => Boolean(props.allCount) && products.value.length === props.allCount && props.allCount! > 1
);
/** 规格各款不同时，把规格写在各自的颜色上面 */
const groups = computed(() =>
  (props.variants ?? []).map(variant => ({ ...variant, title: props.variants!.length > 1 ? variant.label : '' }))
);
</script>

<template>
  <div class="part">
    <strong class="block break-words font-500">{{ variants?.length === 1 ? variants[0]!.label : label }}</strong>
    <span v-if="folded" class="block text-secondary">全部 {{ products.length }} 款，共 {{ orderText(products) }}</span>
    <template v-else>
      <div v-for="group in groups" :key="group.label">
        <span v-if="group.title" class="block break-words">{{ group.title }}</span>
        <ul>
          <li v-for="product in group.products" :key="product.id" class="flex justify-between gap-24px text-secondary">
            <span class="min-w-0 break-words">{{ product.color }}</span>
            <span class="shrink-0">{{ orderText([product]) }}</span>
          </li>
        </ul>
      </div>
    </template>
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
