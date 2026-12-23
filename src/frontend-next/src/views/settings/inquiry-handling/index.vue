<script setup lang="ts">
import { onMounted } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import { handlingStageLabel, handlingTargetLabel } from '@/views/inquiries/inquiryWorktime';
import { useHandlingSettings } from './use-handling-settings';
import { handlingStages } from './work-calendar';

const { loading, saving, error, settings, times, canEdit, load, save, canClose } = useHandlingSettings();
defineExpose({ canClose });

onMounted(load);
</script>

<template>
  <section v-loading="loading" class="flex-col gap-12px" aria-label="询盘处理时限">
    <header class="flex-y-center flex-wrap gap-12px">
      <h1 class="text-20px font-600 leading-28px">询盘处理时限</h1>
      <span class="text-secondary">新规则只用于之后新开始的环节，正在计时的和历史记录不变</span>
      <div class="ml-auto flex gap-8px">
        <ElButton :disabled="loading || saving" @click="load">重新加载</ElButton>
        <ElButton type="primary" :disabled="!settings || !canEdit || loading" :loading="saving" @click="save">
          保存规则
        </ElButton>
      </div>
    </header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <div v-if="settings" class="settings-columns">
      <PagePanel title="各环节处理时长" note="按工作分钟填写" flush>
        <ElTable :data="handlingStages" row-key="stage">
          <ElTableColumn label="环节" width="150">
            <template #default="{ row }">{{ handlingStageLabel(row.stage) }}</template>
          </ElTableColumn>
          <ElTableColumn label="工作分钟" width="240">
            <template #default="{ row }">
              <div class="flex-y-center gap-8px">
                <ElInputNumber
                  v-model="settings.stage_minutes[row.stage]"
                  class="w-112px!"
                  :aria-label="handlingStageLabel(row.stage)"
                  :min="1"
                  :max="527040"
                  :precision="0"
                  :controls="false"
                  :disabled="!canEdit || saving"
                />
                <span class="text-12px text-secondary">
                  {{ handlingTargetLabel(settings.stage_minutes[row.stage] || 0) }}
                </span>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="note" label="计时规则" min-width="220" />
        </ElTable>
      </PagePanel>
      <PagePanel title="工作日历" note="北京时间，大小周交替，周日固定休息">
        <ElForm label-position="top" :disabled="!canEdit || saving">
          <ElFormItem label="上午工作时段">
            <div class="flex-y-center gap-8px">
              <ElInput v-model="times.morningStart" class="w-120px!" type="time" aria-label="上午开始" />
              <span>至</span>
              <ElInput v-model="times.morningEnd" class="w-120px!" type="time" aria-label="上午结束" />
            </div>
          </ElFormItem>
          <ElFormItem label="下午工作时段">
            <div class="flex-y-center gap-8px">
              <ElInput v-model="times.afternoonStart" class="w-120px!" type="time" aria-label="下午开始" />
              <span>至</span>
              <ElInput v-model="times.afternoonEnd" class="w-120px!" type="time" aria-label="下午结束" />
            </div>
          </ElFormItem>
          <ElFormItem label="休息周六基准">
            <ElDatePicker
              v-model="settings.work_calendar.rest_saturday"
              class="w-200px!"
              type="date"
              value-format="YYYY-MM-DD"
              aria-label="休息周六基准"
              :clearable="false"
            />
          </ElFormItem>
        </ElForm>
        <p class="text-secondary">
          选一个休息的周六，系统按隔周周六休息计算。两个工作时段之间为午休，下班和休息日不累计处理时间。报价后跟进、样品进度跟进按左侧分钟数逐轮计算。
        </p>
      </PagePanel>
    </div>
  </section>
</template>

<style scoped lang="scss">
.settings-columns {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 1.7fr) minmax(320px, 1fr);
}

@media (max-width: 1050px) {
  .settings-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
