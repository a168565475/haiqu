<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { connectionLabel, serverConnectionLabel } from '../config-text';
import type { CredentialKey } from '../config-text';
import type { WeComConfigState } from '../use-wecom-config';

const { state } = defineProps<{ state: WeComConfigState }>();
const { config, form, busy, stale, dirty, loading, loadError, operationError, credentialReadMessage } = state;
const { switchDisabled, credentialStatus, loadConfig, copyAddress } = state;

const callbackFields: Array<{ key: CredentialKey; id: string; label: string; length: number; help: string }> = [
  {
    key: 'callback_token',
    id: 'wecom-token',
    label: 'Token',
    length: 32,
    help: '不超过 32 位的字母或数字，用于后续消息回调校验。'
  },
  {
    key: 'callback_aes_key',
    id: 'wecom-aes',
    label: 'EncodingAESKey',
    length: 43,
    help: '43 位消息加密密钥；与网页登录 Secret 分开保存。'
  }
];

const statusFacts = computed(() => {
  const saved = config.value;
  if (!saved) return [];
  return [
    { label: '企业与应用参数', value: saved.configuration_complete ? '已配置' : '待完善' },
    { label: '应用 Secret', value: credentialStatus('secret') },
    { label: '服务器加密配置', value: saved.encryption_ready ? '就绪' : '未配置' },
    { label: '服务器连接', value: serverConnectionLabel(saved) },
    { label: '最近检查', value: saved.last_checked_at ? formatDateTime(saved.last_checked_at) : '尚未检查' },
    { label: '工作台实际登录', value: '需实际验证' }
  ];
});
const addresses = computed(() => [
  { label: '工作台应用主页', value: config.value?.erp_origin || '' },
  { label: '网页登录回调', value: config.value?.callback_url || '' },
  { label: '网页授权可信域名', value: config.value?.trusted_domain || '' }
]);
</script>

<template>
  <p v-if="loading" class="p-32px text-center text-secondary" role="status">正在读取企业微信配置…</p>
  <div v-else-if="loadError" class="flex-col-center gap-12px p-32px" role="alert">
    <h2 class="text-15px font-600">暂时无法加载配置</h2>
    <p>{{ loadError }}</p>
    <ElButton @click="loadConfig">重新加载配置</ElButton>
  </div>
  <div v-else-if="config" class="flex-col gap-12px">
    <ElAlert v-if="operationError" :title="operationError" type="error" :closable="false" show-icon>
      <ElButton size="small" :disabled="busy" @click="loadConfig">重新加载配置</ElButton>
    </ElAlert>
    <ElAlert
      v-if="credentialReadMessage"
      class="credential-read-error"
      type="error"
      :closable="false"
      show-icon
      :title="`${credentialReadMessage}。请重新填写对应字段并保存；留空会保留原有凭据。`"
    />
    <div class="config-grid">
      <PagePanel title="应用配置" note="企业内部自建应用">
        <ElForm label-position="top" @submit.prevent>
          <FactList
            class="mb-12px"
            :label-width="150"
            :facts="[
              { label: '企业 ID（CorpID）', value: config.corp_id },
              { label: '应用 ID（AgentId）', value: config.agent_id },
              { label: 'ERP 访问地址', value: config.erp_origin }
            ]"
          />
          <p class="mb-12px text-12px text-secondary">
            企业 ID 在企业微信后台“我的企业 → 企业信息”，应用 ID 在“应用管理 → 对应自建应用”，供核对。
          </p>
          <ElFormItem :label="`应用 Secret · ${credentialStatus('secret')}`">
            <ElInput
              id="wecom-secret"
              v-model="form.secret"
              class="w-280px!"
              type="password"
              autocomplete="new-password"
              maxlength="512"
              :disabled="busy || stale"
              placeholder="需要更换时填写，留空保留原值"
            />
            <p class="help">已保存的密钥不会显示出来。忘记了请到企业微信后台重新查看，再填到这里。</p>
          </ElFormItem>
          <div class="flex-y-center gap-16px">
            <div>
              <strong class="font-600">启用企业微信登录</strong>
              <p class="text-secondary">
                完成配置与连接检查后即可启用。成员身份沿用已有绑定；遇到同名员工需先人工核对，具备有效权限后才能进入系统。
              </p>
            </div>
            <ElSwitch v-model="form.enabled" class="ml-auto" aria-label="启用企业微信登录" :disabled="switchDisabled" />
          </div>
          <p v-if="dirty" class="mt-8px text-warning">有未保存的修改；请先保存，再检查连接。</p>
        </ElForm>
      </PagePanel>
      <PagePanel title="接入状态">
        <strong class="text-16px font-600">{{ connectionLabel(config) }}</strong>
        <p class="mb-12px text-secondary">{{ config.last_check_message || '请先保存配置，再检查连接' }}</p>
        <FactList :label-width="110" :facts="statusFacts" />
        <p class="mt-12px text-secondary">连接检查通过后，还需从企业微信工作台实际打开一次，确认员工身份与登录结果。</p>
      </PagePanel>
    </div>
    <PagePanel title="消息回调凭据" note="仅保存凭据，本期不接收消息事件">
      <ElForm class="flex flex-wrap gap-x-24px" label-position="top" @submit.prevent>
        <ElFormItem
          v-for="item in callbackFields"
          :key="item.key"
          :label="`${item.label} · ${credentialStatus(item.key)}`"
        >
          <ElInput
            :id="item.id"
            v-model="form[item.key]"
            class="w-280px!"
            type="password"
            autocomplete="new-password"
            :maxlength="item.length"
            :disabled="busy || stale"
            placeholder="需要更换时填写，留空保留原值"
          />
          <p class="help">{{ item.help }}</p>
        </ElFormItem>
      </ElForm>
    </PagePanel>
    <PagePanel title="企业微信后台填写信息" note="接入完成后使用以下地址">
      <div v-for="item in addresses" :key="item.label" class="address-row">
        <span class="w-150px shrink-0 text-secondary">{{ item.label }}</span>
        <span class="address-value break-all">{{ item.value || '—' }}</span>
        <ElButton size="small" :aria-label="`复制${item.label}`" @click="copyAddress(item.value)">复制</ElButton>
      </div>
      <p class="mt-8px text-secondary">将使用人员加入应用可见范围，并按企业微信后台要求配置服务器可信 IP。</p>
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.config-grid {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 1.6fr) minmax(300px, 1fr);
}

.help {
  width: 100%;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

.address-row {
  display: flex;
  min-height: 40px;
  align-items: center;
  gap: 12px;
  border-bottom: 1px solid var(--erp-color-border-subtle);
}
</style>
