<script setup lang="ts">
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue';
import { attributeFields, tooltipKeys } from '../../material-issues/materialIssueDisplay';
import { numberText } from '../issue-lines';
import type { stockDeductions } from '../issue-lines';

/** 出库后按库区列出的实际扣库 */
defineProps<{ rows: ReturnType<typeof stockDeductions>; showPipeLength: boolean }>();
</script>

<template>
  <ElTable :data="rows">
    <ElTableColumn label="分区 / 物料部位" min-width="180">
      <template #default="{ row }">
        <BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">
          {{ row.line_type === 'SEMI' ? '半成品' : '原材料' }} · {{ row.material_name }}
        </BomAttributesTooltip>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="material" label="材质" min-width="90" />
    <ElTableColumn prop="specification" label="规格" min-width="150" />
    <template v-if="showPipeLength">
      <ElTableColumn prop="pipe_length_text" label="原管长度" width="84" align="right" />
      <ElTableColumn prop="cutting_length_text" label="切割长度" width="88" align="right" />
    </template>
    <ElTableColumn prop="color" label="颜色" min-width="96" />
    <ElTableColumn prop="warehouse_zone" label="扣库库区" min-width="140" />
    <ElTableColumn label="实际领用" width="112" align="right">
      <template #default="{ row }">{{ numberText(row.requested_quantity) }} {{ row.request_unit }}</template>
    </ElTableColumn>
    <ElTableColumn label="实际扣库" width="140" align="right">
      <template #default="{ row }">
        {{ numberText(row.stock_quantity) }} {{ row.stock_unit }}
        <template v-if="row.meter_quantity !== null">/ {{ numberText(row.meter_quantity) }} 米</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="库区扣前 / 扣后" width="168" align="right">
      <template #default="{ row }">
        {{ numberText(row.before_quantity) }} / {{ numberText(row.after_quantity) }} {{ row.stock_unit }}
      </template>
    </ElTableColumn>
  </ElTable>
</template>
