<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  fetchApprovalForm,
  readApprovalForm,
  readApprovalPeople,
  saveApprovalForm,
  saveApprovalPeople
} from '@/api/businessPurchasing';
import { formatDateTime } from '@/utils/format';
import type { ApprovalRule, ApprovalSetting, BizSettings, BuyerCompany } from '@/types/businessPurchasing';
import { bizError } from '../../shared/biz-access';
import { useSaving } from '../use-saving';
import ApprovalPeople from './approval-people.vue';
import ApprovalRuleCell from './approval-rule.vue';
import { fieldRows } from './approval-rows';

/** 定金、尾款由 ERP 去钉钉发起审批：用哪个应用、哪张审批单、每个格子填什么、谁是谁 */
defineProps<{ everyone: BizSettings['everyone']; buyers: BuyerCompany[] }>();
const setting = ref<ApprovalSetting>();
const error = ref('');
const { saving, run } = useSaving();
const form = reactive({ enabled: false, client_id: '', secret: '', process_code: '' });
const rules = ref<Record<string, ApprovalRule>>({});
const people = ref<{ employee_id: string; mobile: string; found: boolean }[]>([]);

function show(data: ApprovalSetting) {
  setting.value = data;
  Object.assign(form, {
    enabled: data.enabled,
    client_id: data.client_id,
    secret: '',
    process_code: data.process_code
  });
  rules.value = structuredClone(data.mapping);
}
const showPeople = (data: ApprovalSetting) => {
  people.value = data.people.map(({ employee_id, mobile, found }) => ({ employee_id, mobile, found }));
};
async function load() {
  error.value = '';
  try {
    const data = await fetchApprovalForm();
    show(data);
    showPeople(data);
  } catch (cause) {
    error.value = bizError(cause, '钉钉审批设置加载失败，请重试。');
  }
}

const rows = computed(() => fieldRows(setting.value?.fields ?? []));
const connected = computed(() =>
  Boolean(setting.value?.configured && setting.value.client_id && setting.value.process_code)
);
const body = () => ({ ...form, mapping: rules.value });
async function save() {
  if (await run(async () => show(await saveApprovalForm(body())), '已保存。')) return;
  // 没存成，开关退回去，免得看着像开了
  form.enabled = setting.value?.enabled ?? false;
}
const read = () => run(async () => show(await readApprovalForm()), '读到了，看看每个格子填什么。');

async function savePeople() {
  const filled = people.value.filter(row => row.employee_id || row.mobile.trim());
  if (filled.some(row => !row.employee_id || !(row.mobile.trim() || row.found))) {
    ElMessage.warning('姓名和手机号都要填。');
    return;
  }
  await run(async () => {
    const data = await saveApprovalPeople(
      filled.map(row => ({ employee_id: row.employee_id, mobile: row.mobile.trim() }))
    );
    showPeople(data);
    if (data.missing.length)
      ElMessage.warning({ message: `没核对上：${data.missing.join('；')}`, duration: 8000, showClose: true });
  }, '人员已保存。');
}

const readPeople = () =>
  run(async () => {
    const data = await readApprovalPeople();
    showPeople(data);
    if (data.missing.length)
      ElMessage.warning({ message: `没对上的：${data.missing.join('；')}`, duration: 10000, showClose: true });
  }, '从钉钉读好了。');

onMounted(load);
</script>

<template>
  <div v-if="error" class="flex-y-center gap-12px p-16px" role="alert">
    {{ error }}
    <ElButton @click="load">重新加载</ElButton>
  </div>
  <div v-else-if="setting" class="max-w-960px p-16px">
    <ElForm label-position="top" @submit.prevent="save">
      <ElFormItem label="定金、尾款去钉钉审批（关着就在 ERP 里批）">
        <ElSwitch v-model="form.enabled" aria-label="走钉钉审批" />
      </ElFormItem>
      <div class="grid grid-cols-3 gap-x-16px">
        <ElFormItem label="Client ID">
          <ElInput v-model="form.client_id" maxlength="100" aria-label="Client ID" />
        </ElFormItem>
        <ElFormItem label="Client Secret">
          <ElInput
            v-model="form.secret"
            type="password"
            autocomplete="new-password"
            maxlength="200"
            aria-label="Client Secret"
            :placeholder="setting.configured ? '已经填好，要换才填' : ''"
          />
        </ElFormItem>
        <ElFormItem label="审批单的模板编号">
          <ElInput v-model="form.process_code" maxlength="100" aria-label="模板编号" />
        </ElFormItem>
      </div>
      <div class="panel-buttons">
        <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
        <ElButton v-if="connected" :disabled="saving" @click="read">
          {{ rows.length ? '重新读取审批单' : '读取审批单' }}
        </ElButton>
      </div>
    </ElForm>

    <template v-if="rows.length">
      <h3 class="mb-8px mt-24px font-600">审批单“{{ setting.form_name }}”每个格子填什么</h3>
      <ElTable :data="rows" row-key="key">
        <ElTableColumn label="格子" width="240">
          <template #default="{ row }">
            <span v-if="row.table" class="text-secondary">{{ row.table }} /</span>
            {{ row.field.name }}
            <span v-if="row.field.required" class="is-required">必填</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="填什么">
          <template #default="{ row }">
            <ApprovalRuleCell
              v-if="row.field.fillable"
              v-model="rules[row.key]"
              :field="row.field"
              :setting="setting"
              :buyers="buyers"
            />
            <span v-else class="text-secondary">这种格子 ERP 填不了</span>
          </template>
        </ElTableColumn>
      </ElTable>
      <p v-for="text in setting.problems" :key="text" class="is-required mt-8px">{{ text }}</p>
    </template>

    <ApprovalPeople
      v-model="people"
      :everyone="everyone"
      :saving="saving"
      :readable="Boolean(setting.configured && setting.client_id)"
      @save="savePeople"
      @read="readPeople"
    />

    <p v-if="setting.failure" class="is-required mt-16px">
      {{ formatDateTime(setting.failure.at) }} {{ setting.failure.order_no }}：{{ setting.failure.error }}
    </p>
  </div>
</template>

<style scoped lang="scss">
.panel-buttons {
  display: flex;
  gap: 8px;

  .el-button {
    margin-left: 0;
  }
}

.is-required {
  color: var(--erp-color-danger);
}
</style>
