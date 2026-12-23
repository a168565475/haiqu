<script setup lang="ts">
import type { TaxBracketRow, TaxScheme } from '@/types/attendance';

/** 是否自动算个税、起征点和税率表 */
defineProps<{ rules: TaxScheme; brackets: TaxBracketRow[] }>();
const emit = defineEmits<{ edit: [change: Partial<TaxScheme>] }>();
</script>

<template>
  <section class="grid gap-10px" aria-label="个人所得税全局规则">
    <div class="flex flex-wrap items-center gap-8px">
      <span>工资表自动计算个税</span>
      <ElSwitch
        :model-value="rules.enabled"
        aria-label="工资表自动计算个税"
        @update:model-value="emit('edit', { enabled: Boolean($event) })"
      />
      <span class="text-secondary">
        {{ rules.enabled ? '已启用（按累计预扣法自动算，工资表内仍可手改）' : '已关闭（自动税额为零，手填税额保留）' }}
      </span>
    </div>
    <div class="flex flex-wrap items-center gap-8px">
      <span>月起征点（基本减除）</span>
      <ElInputNumber
        class="!w-112px"
        :model-value="rules.monthly_threshold"
        aria-label="月起征点"
        :controls="false"
        :min="0"
        :step="500"
        :precision="2"
        @update:model-value="emit('edit', { monthly_threshold: $event })"
      />
      <span class="text-secondary">元/月（现行法规 5,000 元/月，每年 60,000 元）</span>
      <ElPopover trigger="click" placement="bottom-end" :width="460">
        <template #reference>
          <ElButton class="ml-auto" link type="primary">查看 2026 七级税率表</ElButton>
        </template>
        <ElTable :data="brackets" row-key="level" size="small">
          <ElTableColumn prop="level" label="级数" width="60" />
          <ElTableColumn prop="range" label="全年应纳税所得额" min-width="180" />
          <ElTableColumn label="税率" width="70" align="right">
            <template #default="{ row }">{{ row.rate }}%</template>
          </ElTableColumn>
          <ElTableColumn label="速算扣除数" width="110" align="right">
            <template #default="{ row }">¥{{ row.quick_deduction?.toLocaleString('zh-CN') }}</template>
          </ElTableColumn>
        </ElTable>
      </ElPopover>
    </div>
  </section>
</template>
