<script setup lang="ts">
import { computed } from 'vue';
import type { FormRules } from 'element-plus';
import StatusTag from '@/components/list/status-tag.vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { FinanceAccount } from '@/types/financeAccounts';
import FactGrid from '../../shared/fact-grid.vue';
import { activeTag, statusText } from '../../shared/status';
import type { AccountEditor } from '../use-account-editor';

/** 公司账户的详情、新增和编辑窗口 */
const props = defineProps<{ editor: AccountEditor }>();
const {
  dialog,
  mode,
  title,
  record,
  latest,
  detailLoading,
  form,
  formError,
  fieldErrors,
  conflict,
  uncertain,
  submitting,
  currencies,
  currencyLoading,
  currencyError,
  loadCurrencies,
  closeDialog,
  save,
  compareLatest,
  acceptLatestVersion
} = props.editor;

const required = [{ required: true, message: '请填写此项', trigger: 'blur' }];
const rules: FormRules = {
  account_type: required,
  category: required,
  name: required,
  account_number: required,
  currency_id: required
};

function facts(account: FinanceAccount) {
  return [
    { label: '账户类型', value: account.account_type },
    { label: '账户类别', value: account.category },
    { label: '币种', value: `${account.currency_code} · ${account.currency_name}` },
    { label: '账户账号', value: account.account_number, wide: true }
  ];
}
const latestFacts = computed(() => {
  const value = latest.value;
  if (!value) return [];
  return [
    { label: '名称 / 类型 / 类别', value: `${value.name} / ${value.account_type} / ${value.category}`, wide: true },
    { label: '币种 / 状态', value: `${value.currency_code} / ${statusText(value.status)}` },
    { label: '账户账号', value: value.account_number, wide: true }
  ];
});
const currentCurrencyMissing = computed(
  () => record.value && !currencies.value.some(item => item.id === record.value?.currency_id)
);
</script>

<template>
  <AppWindowDialog
    v-model="dialog"
    :title="title"
    :width="mode === 'detail' ? 640 : 860"
    :min-width="280"
    :before-close="closeDialog"
    :close-on-click-modal="false"
    :minimizable="false"
    destroy-on-close
  >
    <div v-loading="detailLoading" class="min-h-80px flex-col gap-12px">
      <ElAlert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      <ElAlert
        v-if="uncertain"
        title="提交结果尚未确认，输入已保留。请重试原提交，不会重复创建账户。"
        type="warning"
        :closable="false"
      />

      <template v-if="mode === 'detail' && record">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600">{{ record.name }}</h2>
          <span class="text-secondary">{{ record.code }}</span>
          <StatusTag v-bind="activeTag(record.status)" />
        </div>
        <FactGrid :facts="facts(record)" />
        <p class="text-secondary">账户维护不会改变历史收款快照；已引用的账户可以停用，不可删除。</p>
      </template>

      <template v-else-if="mode !== 'detail' && (mode === 'create' || record)">
        <ElForm
          :ref="editor.formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          class="field-grid"
          :disabled="submitting || uncertain"
          @submit.prevent="save"
        >
          <ElFormItem label="账户类型" prop="account_type" :error="fieldErrors.account_type">
            <ElInput v-model="form.account_type" maxlength="80" aria-label="账户类型" />
          </ElFormItem>
          <ElFormItem label="账户编码">
            <ElInput
              :model-value="record?.code || '保存时自动生成'"
              readonly
              title="已有编码保留，新增自动编号"
              aria-label="账户编码"
            />
          </ElFormItem>
          <ElFormItem label="账户类别" prop="category" :error="fieldErrors.category">
            <ElInput v-model="form.category" maxlength="80" aria-label="账户类别" />
          </ElFormItem>
          <ElFormItem label="账户名称" prop="name" :error="fieldErrors.name">
            <ElInput v-model="form.name" maxlength="200" aria-label="账户名称" />
          </ElFormItem>
          <ElFormItem label="账户账号" prop="account_number" class="col-span-2" :error="fieldErrors.account_number">
            <ElInput
              v-model="form.account_number"
              inputmode="text"
              maxlength="100"
              aria-label="账户账号"
              placeholder="按文本保存，保留完整账号及前导零"
            />
          </ElFormItem>
          <ElFormItem label="币种" prop="currency_id" :error="fieldErrors.currency_id">
            <ElSelect
              v-model="form.currency_id"
              aria-label="账户币种"
              filterable
              remote
              :remote-method="loadCurrencies"
              :loading="currencyLoading"
            >
              <ElOption
                v-for="item in currencies"
                :key="item.id"
                :value="item.id"
                :label="`${item.code} · ${item.chinese_name}`"
              />
              <ElOption
                v-if="currentCurrencyMissing"
                :value="record!.currency_id"
                :label="`${record!.currency_code} · 当前币种（请核对有效状态）`"
                disabled
              />
            </ElSelect>
            <span v-if="currencyError" class="text-danger" role="alert">
              {{ currencyError }}
              <ElButton link type="primary" @click="loadCurrencies()">重试</ElButton>
            </span>
          </ElFormItem>
          <ElFormItem label="账户状态" prop="status" :error="fieldErrors.status">
            <ElRadioGroup v-model="form.status">
              <ElRadio value="ACTIVE">启用</ElRadio>
              <ElRadio value="INACTIVE">停用</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
        </ElForm>
        <p class="text-secondary">账户变更不改写历史收款快照。已引用账户不可删除，可停用。</p>
        <div v-if="conflict && record">
          <ElButton @click="compareLatest">查看最新版本并比较</ElButton>
        </div>
        <section v-if="latest" class="flex-col gap-12px border-1 border-line rounded-8px border-solid p-12px">
          <strong class="font-600">服务器最新版本（当前输入未替换）</strong>
          <FactGrid :facts="latestFacts" />
          <div><ElButton @click="acceptLatestVersion">已比较，保留当前输入继续修改</ElButton></div>
        </section>
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="submitting || uncertain" @click="closeDialog()">
        {{ mode === 'detail' ? '关闭' : '取消' }}
      </ElButton>
      <ElButton
        v-if="mode !== 'detail'"
        type="primary"
        :loading="submitting"
        :disabled="detailLoading || (mode === 'edit' && !record)"
        @click="save"
      >
        {{ uncertain ? '重试原提交' : '保存账户' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
