<script setup lang="ts">
import { computed } from 'vue';
import { materialSpecificationValue } from '@/utils/componentSourceColumns';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import { materialNumber, materialZoneName } from '../plan-text';
import type { PlanColumn } from '../plan-types';
import PlanGrid from './plan-grid.vue';

/** 旧请求随单带出的五金或辅料，只供核对，不能改 */
const { entry, materialRows, factoryName } = useTubeOrderFormContext();
const columns = computed<PlanColumn[]>(() => [
  { key: 'name', label: `${entry.materialName}名称`, width: 180 },
  { key: 'material', label: '材质', width: 110 },
  { key: 'specification', label: '规格', width: 160 },
  { key: 'color', label: '颜色', width: 100 },
  { key: 'quantity', label: '原提交数量', width: 120, num: true },
  { key: 'factory', label: '加工厂', width: 160 },
  { key: 'zone', label: '来源仓库 / 库区', width: 200 }
]);
</script>

<template>
  <PlanGrid id="hardware-items" class="material-grid" :columns="columns" :label="`附带${entry.materialName}明细`">
    <tbody>
      <tr v-for="row in materialRows" :key="row.bom_line_id">
        <td>
          <ProcessingMaterialDetails
            :materials="{ input_material_selection_snapshot: row.material_selection_snapshot }"
          >
            {{ row.name }}
          </ProcessingMaterialDetails>
          <span v-if="row.external_supply">（外供）</span>
        </td>
        <td>{{ row.material || '—' }}</td>
        <td>{{ materialSpecificationValue(row) }}</td>
        <td>{{ row.color || '—' }}</td>
        <td v-if="row.external_supply" colspan="3">—</td>
        <template v-else>
          <td class="num">{{ materialNumber(row.quantity) }} {{ row.unit }}</td>
          <td>{{ factoryName(row.factoryId) }}</td>
          <td>{{ materialZoneName(row) }}</td>
        </template>
      </tr>
    </tbody>
  </PlanGrid>
</template>

<style scoped>
.material-grid {
  min-height: 160px;
  flex: 1 1 160px;
  border-top: 1px solid var(--erp-color-border);
}
</style>
