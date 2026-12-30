<script setup lang="ts">
import { computed, onMounted, reactive, ref, useTemplateRef } from 'vue';
import {
  fetchBizOptions,
  fetchBizSettings,
  saveAliases,
  saveApprovers,
  saveReviewers,
  saveTemplate
} from '@/api/businessPurchasing';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type {
  BizOptions,
  BizSettings,
  BuyerCompany,
  Phrase,
  StaffAlias,
  TemplateContent
} from '@/types/businessPurchasing';
import PageState from '@/components/page/page-state.vue';
import { bizError } from '../shared/biz-access';
import AliasesPanel from './modules/aliases-panel.vue';
import ApprovalPanel from './modules/approval-panel.vue';
import ApproversPanel from './modules/approvers-panel.vue';
import BuyersPanel from './modules/buyers-panel.vue';
import ClausesPanel from './modules/clauses-panel.vue';
import PaymentPanel from './modules/payment-panel.vue';
import PhrasesPanel from './modules/phrases-panel.vue';
import RemindersPanel from './modules/reminders-panel.vue';
import RobotPanel from './modules/robot-panel.vue';
import { newTemplate } from './new-template';
import { useSaving } from './use-saving';

const loading = ref(true);
const loadError = ref('');
const { saving, run } = useSaving();
const tab = ref<
  'phrases' | 'clauses' | 'payment' | 'buyers' | 'aliases' | 'approvers' | 'reminders' | 'robot' | 'approval'
>('phrases');
const buyers = ref<BuyerCompany[]>([]);
const phrases = ref<Phrase[]>([]);
const aliases = ref<StaffAlias[]>([]);
const approvers = ref<BizSettings['approvers']>({ steps: [[]], payers: [] });
const dingtalk = ref(false);
const reviewers = ref<string[]>([]);
const everyone = ref<BizSettings['everyone']>([]);
const options = ref<BizOptions>();
const version = ref(0);
const content = ref<TemplateContent>(newTemplate());
/** 条款和代号分开存，存了一样，另一样没存的照样提醒 */
const saved = reactive({ content: '', aliases: '', approvers: '' });
const names = () => JSON.stringify([reviewers.value, approvers.value]);
const unsaved = computed(() => ({
  content: saved.content !== JSON.stringify(content.value),
  aliases: saved.aliases !== JSON.stringify(aliases.value),
  approvers: saved.approvers !== names()
}));
useUnsavedChanges(
  () => unsaved.value,
  () => !loading.value && !loadError.value
);
const buyersPanel = useTemplateRef<InstanceType<typeof BuyersPanel>>('buyersPanel');
const phrasesPanel = useTemplateRef<InstanceType<typeof PhrasesPanel>>('phrasesPanel');

async function load() {
  loading.value = true;
  loadError.value = '';
  try {
    const [settings, choices] = await Promise.all([fetchBizSettings(), fetchBizOptions()]);
    buyers.value = settings.buyers;
    phrases.value = settings.phrases;
    aliases.value = settings.aliases;
    // 一步都没设的，先给一个空的让人填
    const { steps, payers } = settings.approvers;
    approvers.value = { steps: steps.length ? steps : [[]], payers };
    dingtalk.value = settings.dingtalk;
    reviewers.value = settings.reviewers;
    everyone.value = settings.everyone;
    options.value = choices;
    version.value = settings.template?.version_number ?? 0;
    content.value = settings.template?.content ?? newTemplate();
    saved.content = JSON.stringify(content.value);
    saved.aliases = JSON.stringify(aliases.value);
    saved.approvers = names();
  } catch (error) {
    loadError.value = bizError(error, '设置加载失败，请重试。');
  } finally {
    loading.value = false;
  }
}

/** 合同条款和付款方式是同一版，一起存 */
const saveContent = () =>
  run(async () => {
    const result = await saveTemplate(content.value, version.value);
    version.value = result.version_number;
    content.value = result.content;
    saved.content = JSON.stringify(content.value);
  }, '已保存，新订单会用这一版。');
const submitAliases = () =>
  run(async () => {
    await saveAliases(aliases.value.map(({ employee_id, alias }) => ({ employee_id, alias })));
    saved.aliases = JSON.stringify(aliases.value);
  }, '代号已保存。');

const submitApprovers = () =>
  run(async () => {
    await Promise.all([saveReviewers(reviewers.value), saveApprovers(approvers.value)]);
    saved.approvers = names();
  }, '审批人已保存。');

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="设置加载失败" @retry="load">
    <section v-if="!loading" class="h-full flex-col" aria-label="采购设置">
      <h1 class="mb-12px shrink-0 text-20px font-600 leading-28px">采购设置</h1>
      <div class="min-h-0 flex-col flex-1 border-1 border-line rounded-8px border-solid bg-surface">
        <header class="settings-tabs">
          <ElTabs v-model="tab">
            <ElTabPane label="常用内容" name="phrases" />
            <ElTabPane label="合同条款" name="clauses" />
            <ElTabPane label="付款方式" name="payment" />
            <ElTabPane label="购货单位" name="buyers" />
            <ElTabPane label="负责人代号" name="aliases" />
            <ElTabPane label="审批人" name="approvers" />
            <ElTabPane label="提醒" name="reminders" />
            <ElTabPane label="钉钉群" name="robot" />
            <ElTabPane v-if="dingtalk" label="钉钉审批" name="approval" />
          </ElTabs>
          <ElButton v-if="tab === 'phrases'" type="primary" @click="phrasesPanel?.open()">添加</ElButton>
          <ElButton v-else-if="tab === 'buyers'" type="primary" @click="buyersPanel?.open()">添加</ElButton>
          <ElButton
            v-else-if="tab === 'aliases'"
            type="primary"
            :disabled="!unsaved.aliases"
            :loading="saving"
            @click="submitAliases"
          >
            保存
          </ElButton>
          <ElButton
            v-else-if="tab === 'approvers'"
            type="primary"
            :disabled="!unsaved.approvers"
            :loading="saving"
            @click="submitApprovers"
          >
            保存
          </ElButton>
          <ElButton
            v-else-if="tab === 'clauses' || tab === 'payment'"
            type="primary"
            :disabled="!unsaved.content"
            :loading="saving"
            @click="saveContent"
          >
            保存
          </ElButton>
        </header>
        <div class="min-h-0 flex-1 overflow-auto">
          <PhrasesPanel v-if="tab === 'phrases'" ref="phrasesPanel" v-model="phrases" />
          <ClausesPanel v-else-if="tab === 'clauses'" v-model="content" />
          <PaymentPanel v-else-if="tab === 'payment'" v-model="content" :terms="options?.payment_terms ?? []" />
          <BuyersPanel v-else-if="tab === 'buyers'" ref="buyersPanel" v-model="buyers" />
          <RemindersPanel v-else-if="tab === 'reminders'" />
          <RobotPanel v-else-if="tab === 'robot'" />
          <ApprovalPanel v-else-if="tab === 'approval'" :everyone="everyone" :buyers="buyers" />
          <ApproversPanel
            v-else-if="tab === 'approvers'"
            v-model="approvers"
            v-model:reviewers="reviewers"
            :everyone="everyone"
          />
          <AliasesPanel v-else v-model="aliases" :employees="options?.employees ?? []" />
        </div>
      </div>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.settings-tabs {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 16px 0;
  border-bottom: 1px solid var(--erp-color-border);

  .el-tabs {
    min-width: 0;
    flex: 1;
  }

  :deep(.el-tabs__header) {
    margin: 0;
  }

  :deep(.el-tabs__nav-wrap::after) {
    display: none;
  }
}
</style>
