<script setup lang="ts">
import { defineAsyncComponent, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { Guide, Plus } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import HistoryDialog from './modules/history-dialog.vue';
import LineTable from './modules/line-table.vue';
import MetalOperationDialog from './modules/metal-operation-dialog.vue';
import OperationDialog from './modules/operation-dialog.vue';
import SchemeFields from './modules/scheme-fields.vue';
import { provideWageForm, useWageForm } from './use-wage-form';

/** 点了引导才加载 */
const WageGuide = defineAsyncComponent(() => import('./wage-guide.vue'));

const router = useRouter();
const wageForm = useWageForm();
provideWageForm(wageForm);
const {
  title,
  isChange,
  form,
  loading,
  loadError,
  load,
  returnReason,
  changingApproved,
  saving,
  canSubmit,
  moneyTotal,
  isMetalWorkshop,
  addLine,
  openHistory,
  editOperations,
  skippedCount,
  savePrices,
  canSavePrices,
  openMetalOperationPicker,
  submitForApproval
} = wageForm;

const back = () => router.push({ name: 'wage-schemes' });

const { guiding, closeGuide } = useGuideSwitch(() => true);

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="工价方案加载失败" @retry="load">
    <section class="h-full flex-col" :aria-label="title">
      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
        <div class="flex-y-center shrink-0 gap-12px">
          <h1 class="text-20px font-600 leading-28px">{{ title }}</h1>
          <ElButton
            v-if="canSubmit && (!isChange || returnReason || changingApproved) && !guiding"
            :icon="Guide"
            @click="guiding = true"
          >
            教我填
          </ElButton>
        </div>
        <ElAlert
          v-if="returnReason"
          class="shrink-0"
          type="warning"
          show-icon
          :closable="false"
          :title="`退回原因：${returnReason}`"
        />
        <PagePanel title="基本信息" class="shrink-0"><SchemeFields /></PagePanel>
        <PagePanel title="工价明细" class="lines-panel" :note="`${form.lines.length} 条`" flush>
          <template #actions>
            <ElButton data-testid="choose-history" @click="openHistory">选择历史数据</ElButton>
            <ElButton data-testid="add-operation-button" @click="editOperations">编辑工序</ElButton>
            <ElButton
              v-if="isMetalWorkshop"
              data-testid="choose-metal-operations"
              aria-haspopup="dialog"
              @click="openMetalOperationPicker"
            >
              工价选择
            </ElButton>
            <ElButton data-testid="add-line" :icon="Plus" @click="addLine">添加明细</ElButton>
          </template>
          <LineTable />
        </PagePanel>
      </div>
      <!-- 公共操作栏总显示提交按钮，这里没有提交权限时要整个隐藏 -->
      <footer
        class="flex-y-center shrink-0 gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px"
        data-testid="form-actions"
      >
        <span data-testid="wage-total">
          每件工价合计：
          <strong class="text-18px font-600">¥{{ moneyTotal }}</strong>
        </span>
        <span v-if="skippedCount" class="text-secondary" data-testid="wage-skipped">
          还有 {{ skippedCount }} 道没选部位，提交时不算
        </span>
        <span class="ml-auto" />
        <ElCheckbox v-if="canSubmit && canSavePrices" v-model="savePrices" data-testid="save-prices">
          改过的单价和次数存回方案，下次直接带出
        </ElCheckbox>
        <ElButton @click="back">返回</ElButton>
        <ElButton
          v-if="canSubmit"
          type="primary"
          data-testid="submit-wage"
          :loading="saving"
          @click="submitForApproval"
        >
          提交
        </ElButton>
      </footer>

      <HistoryDialog />
      <MetalOperationDialog />
      <OperationDialog />
      <WageGuide v-if="guiding" @close="closeGuide" />
    </section>
    <template #actions><ElButton @click="back">返回列表</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
// 明细占满剩余高度，表格自己滚动；窗口很矮时保留最小高度，改由页面滚动
.lines-panel {
  display: flex;
  min-height: 320px;
  flex: 1;
  flex-direction: column;
  overflow: hidden;

  :deep(> div) {
    min-height: 0;
    flex: 1;
  }
}
</style>
