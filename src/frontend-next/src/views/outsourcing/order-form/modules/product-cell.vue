<script setup lang="ts">
import TitleCell from '@/components/list/title-cell.vue';
import type { FabricLine, PlanProduct } from '../plan-types';

/** 产品名称，编号放在下面小字；颜色另有一列 */
defineProps<{ product?: PlanProduct; fabric?: FabricLine }>();
</script>

<template>
  <span v-if="fabric" class="font-500">{{ fabric.productLabel }}</span>
  <TitleCell v-else :title="product?.product_name" :note="product?.note" />
</template>
