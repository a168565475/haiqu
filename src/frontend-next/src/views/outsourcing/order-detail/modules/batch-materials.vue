<script setup lang="ts">
import { computed } from 'vue';
import { materialSpecificationValue } from '@/utils/componentSourceColumns';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import TubeOutsourcingDetailTable from '@/components/outsourcing/TubeOutsourcingDetailTable.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useOrderDetailContext } from '../detail-context';
import { materialColumns } from '../line-columns';
import { materialQuantity } from '../order-text';

/** 随批次单一起发出的五金或辅料 */
const { detail, materialName } = useOrderDetailContext();
const materialRows = computed(() => detail.value?.materials || []);
</script>

<template>
  <PagePanel
    v-if="materialRows.length"
    class="batch-material-panel flex-none"
    :title="`附带${materialName} · ${materialRows.length} 项`"
    note="按所选加工厂随本单一起发出，不单独回货"
    flush
  >
    <TubeOutsourcingDetailTable class="batch-materials" :columns="materialColumns" :rows="materialRows">
      <template #cell-name="{ row }">
        <ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: row.material_selection_snapshot }">
          {{ row.name }}
        </ProcessingMaterialDetails>
      </template>
      <template #cell-specification="{ row }">{{ materialSpecificationValue(row) }}</template>
      <template #cell-quantity="{ row }">{{ materialQuantity(row.quantity) }}</template>
      <template #cell-unit="{ row }">{{ row.unit || '单位未识别' }}</template>
    </TubeOutsourcingDetailTable>
  </PagePanel>
</template>
