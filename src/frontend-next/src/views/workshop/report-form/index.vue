<script setup lang="ts">
import { defineAsyncComponent, onMounted, ref } from 'vue';
import { Guide } from '@element-plus/icons-vue';
import { formatWageMoney } from '@/utils/wageMoney';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import EmployeeRoster from '../employee-roster/index.vue';
import LineTable from './modules/line-table.vue';
import ScopeFields from './modules/scope-fields.vue';
import { provideReportForm, useReportForm } from './use-report-form';

/** 点了引导才加载 */
const ReportGuide = defineAsyncComponent(() => import('./report-guide.vue'));

const reportForm = useReportForm();
provideReportForm(reportForm);
const { isEdit, form, loading, saving, total, canManageEmployees, load, refreshEmployees, save, back } = reportForm;
const managerVisible = ref(false);
const { guiding, closeGuide } = useGuideSwitch(() => !isEdit.value);

onMounted(load);
</script>

<template>
  <section
    v-loading="loading"
    class="h-full flex-col"
    :aria-label="isEdit ? '编辑报工' : '新增报工'"
    data-testid="work-report-form"
  >
    <div class="mb-12px flex-y-center shrink-0 gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ isEdit ? '编辑报工' : '新增报工' }}</h1>
      <ElButton v-if="!isEdit && !guiding" :icon="Guide" @click="guiding = true">教我填</ElButton>
    </div>
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <PagePanel title="基本信息" class="shrink-0" data-testid="report-scope"><ScopeFields /></PagePanel>
      <PagePanel title="报工明细" flush class="lines-panel">
        <template #actions>
          <ElButton v-if="canManageEmployees" @click="managerVisible = true">员工管理</ElButton>
        </template>
        <LineTable />
      </PagePanel>
    </div>

    <FormActions
      class="wr-report-actions"
      :submit-text="isEdit ? '保存修改' : '提交报工'"
      :submitting="saving"
      @cancel="back"
      @submit="save"
    >
      <span class="mr-auto text-secondary">提交后计入当日报工记录，无需审核。</span>
      <span class="mr-16px" aria-live="polite">
        本次工费合计
        <strong class="ml-8px text-18px font-600" data-testid="report-total">{{ formatWageMoney(total) }}</strong>
      </span>
    </FormActions>

    <AppWindowDialog
      v-model="managerVisible"
      title="员工管理"
      :width="900"
      :height="680"
      destroy-on-close
      @closed="refreshEmployees"
    >
      <EmployeeRoster v-if="managerVisible" :locked-workshop="form.workshopId" />
    </AppWindowDialog>
    <ReportGuide v-if="guiding" :paused="managerVisible" @close="closeGuide" />
  </section>
</template>

<style scoped lang="scss">
.lines-panel {
  display: flex;
  min-height: 260px;
  flex: 1;
  flex-direction: column;
  overflow: hidden;

  :deep(> div) {
    min-height: 0;
    flex: 1;
  }
}
</style>
