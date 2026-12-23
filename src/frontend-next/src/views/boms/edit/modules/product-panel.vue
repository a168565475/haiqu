<script setup lang="ts">
import { computed } from 'vue';
import BomProductImage from '@/components/boms/BomProductImage.vue';
import FactList from '@/components/page/fact-list.vue';
import { number } from '../../bomEditorHelpers';
import { injectBomEditor } from '../use-bom-editor';

const { bom, openProductConfirmDialog } = injectBomEditor();

const groups = computed(() => {
  const current = bom.value;
  if (!current) return [];
  return [
    {
      title: '基本信息',
      facts: [
        { label: '生产任务单号', value: current.production_task_number },
        { label: 'BOM 编号', value: current.bom_number },
        { label: '订单号', value: current.order_number },
        { label: '产品编号', value: current.product_code_snapshot || current.product_number_snapshot },
        { label: '货号', value: current.item_number_snapshot }
      ]
    },
    {
      title: '产品属性',
      facts: [
        { label: '产品名称', value: current.product_name_snapshot },
        { label: '产品规格', value: current.specification_snapshot },
        { label: '单位', value: current.product_unit_name },
        { label: '颜色', value: current.product_color_snapshot },
        { label: '材质', value: current.material_snapshot }
      ]
    },
    {
      title: '数量信息',
      facts: [
        { label: '当前订单数量', value: number(current.current_order_quantity) },
        { label: 'BOM 订单数量', value: number(current.order_quantity) },
        { label: '原表数量', value: number(current.source_quantity) },
        { label: '批次合计', value: number(current.batch_quantity) }
      ]
    }
  ];
});
</script>

<template>
  <div v-if="bom" class="product-panel">
    <BomProductImage :task-id="bom.production_task_id || ''" :product-line-id="bom.production_task_product_id || ''" />
    <section v-for="group in groups" :key="group.title" class="product-details">
      <h3 class="mb-12px font-600">{{ group.title }}</h3>
      <FactList :facts="group.facts" :label-width="96" />
    </section>
    <ElButton class="open-product" @click="openProductConfirmDialog">查看产品信息</ElButton>
  </div>
</template>

<style scoped lang="scss">
.product-panel {
  display: grid;
  align-items: start;
  grid-template-columns: 320px repeat(3, minmax(0, 1fr));
  gap: 16px 32px;
  padding: 16px;
}

.open-product {
  justify-self: start;
  grid-column: 1;
}
</style>
