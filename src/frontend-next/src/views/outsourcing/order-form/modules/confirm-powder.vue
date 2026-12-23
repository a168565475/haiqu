<script setup lang="ts">
import { computed } from 'vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import PlanGrid from './plan-grid.vue';

const { powderColumns, powderGroups, powderCellText } = useTubeOrderFormContext();
const planned = computed(() => powderGroups.value.filter(line => line.total > 0));
</script>

<template>
  <PlanGrid class="confirm-table" :columns="powderColumns" label="本次提交的喷塑合计">
    <tbody>
      <tr v-for="line in planned" :key="line.first.group.id + line.first.row.component_identity">
        <td v-for="column in powderColumns" :key="column.key" :class="{ num: column.num }">
          <ProcessingMaterialDetails
            v-if="column.key === 'part_name'"
            :materials="line.first.row"
            :alternatives="line.rows"
          >
            <strong class="font-500">{{ powderCellText(line, column.key) }}</strong>
          </ProcessingMaterialDetails>
          <template v-else>{{ powderCellText(line, column.key) }}</template>
        </td>
      </tr>
    </tbody>
  </PlanGrid>
</template>
