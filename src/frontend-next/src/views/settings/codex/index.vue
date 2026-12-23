<script setup lang="ts">
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { connectionStatusText, connectionTime } from './connection-text';
import RateLimits from './modules/rate-limits.vue';
import { useCodexConnection } from './use-codex-connection';

const {
  permitted,
  allowed,
  connection,
  model,
  error,
  notice,
  challenge,
  challengeDisplayEnded,
  loading,
  busy,
  operating,
  ownsOperation,
  canCancel,
  canEdit,
  canChangeAccount,
  canSaveModel,
  canTest,
  modelChanged,
  refreshView,
  perform,
  canClose
} = useCodexConnection();
defineExpose({ canClose });
</script>

<template>
  <section class="flex-col gap-12px" aria-label="Codex 连接设置" data-testid="codex-connection-settings">
    <p v-if="!permitted" role="alert">当前账号无权管理 Codex 连接。</p>
    <p v-else-if="!allowed" role="status">正在核对 ERP 登录身份，请稍候。</p>
    <template v-else>
      <header class="flex-y-center gap-12px">
        <p class="text-secondary">管理 ERP 专属账号。先连接账号，再选模型并运行一次最小测试。</p>
        <ElButton class="ml-auto" data-action="read" :disabled="busy" @click="refreshView">
          {{ loading ? '读取中…' : '重新读取' }}
        </ElButton>
      </header>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElAlert v-if="notice" :title="notice" type="info" :closable="false" show-icon role="status" />

      <div v-if="connection" class="connection-content">
        <PagePanel title="连接状态">
          <div class="flex-col gap-12px">
            <p class="text-16px font-600" data-testid="connection-status">
              {{ connectionStatusText[connection.status] || '连接状态未知' }}
            </p>
            <FactList
              :label-width="96"
              :facts="[
                { label: '当前账号', value: connection.account?.display_name || '未连接或未知' },
                { label: '账号套餐', value: connection.account?.plan_type || '未知' },
                { label: '最近检查', value: connectionTime(connection.last_checked_at) },
                { label: '最近测试', value: connectionTime(connection.last_test_at) }
              ]"
            />
            <p v-if="connection.paused">新任务已暂停；恢复状态以服务器返回为准。</p>
            <p v-if="operating" role="status">
              操作正在进行，请等待状态更新。{{ ownsOperation ? '' : '本次操作由其他管理员发起。' }}
            </p>
            <p v-if="connection.status === 'ERROR'" class="text-danger">
              {{
                connection.error_code === 'USAGE_LIMIT_EXCEEDED'
                  ? '官方用量已达限制，新任务已暂停。请等待额度恢复或更换可用账号后测试。'
                  : '连接未就绪，请重新读取状态，或重新授权后测试。'
              }}
            </p>
            <div class="flex flex-wrap gap-8px">
              <ElButton
                v-if="!connection.account"
                data-action="login"
                type="primary"
                :disabled="!canEdit"
                @click="perform('login')"
              >
                连接账号
              </ElButton>
              <template v-else>
                <ElButton data-action="switch" :disabled="!canChangeAccount" @click="perform('switch')">
                  更换账号
                </ElButton>
                <ElButton data-action="disconnect" :disabled="!canChangeAccount" @click="perform('disconnect')">
                  断开连接
                </ElButton>
              </template>
              <ElButton data-action="refresh" :disabled="!canEdit" @click="perform('refresh')">刷新账号与限额</ElButton>
              <ElButton
                v-if="connection.operation?.can_cancel && ownsOperation"
                data-action="cancel"
                :disabled="!canCancel"
                @click="perform('login-cancel')"
              >
                取消本次授权
              </ElButton>
            </div>
            <p v-if="challengeDisplayEnded" role="status">
              验证码的本地展示已结束，仍在等待官方完成状态；请以连接状态更新为准。
            </p>
            <div v-if="challenge" class="authorization" data-testid="authorization">
              <p>打开官方页面，输入本次验证码完成授权。</p>
              <a class="text-primary" :href="challenge.verification_url" target="_blank" rel="noopener noreferrer">
                前往 OpenAI 官方授权页面
              </a>
              <p>
                验证码：
                <strong class="text-20px tracking-2px">{{ challenge.user_code }}</strong>
              </p>
              <p class="text-secondary">
                本地展示截止：{{
                  connectionTime(challenge.expires_at)
                }}，官方授权结果以连接状态为准。关闭窗口会隐藏验证码，不代表取消授权。
              </p>
            </div>
          </div>
        </PagePanel>

        <div class="flex-col gap-12px">
          <PagePanel title="模型与最小测试">
            <div class="flex-col gap-12px">
              <!-- 用原生下拉：当前模型已不可用时仍要显示出来，但不能再选 -->
              <label class="flex-y-center gap-8px">
                选定模型
                <select
                  v-model="model"
                  class="model-select"
                  aria-label="选定模型"
                  :disabled="!canEdit || !connection.models.length"
                >
                  <option value="" disabled>请选择可用模型</option>
                  <option v-if="model && !connection.models.some(item => item.id === model)" :value="model" disabled>
                    {{ model }}（当前不可用）
                  </option>
                  <option v-for="item in connection.models" :key="item.id" :value="item.id">
                    {{ item.display_name || item.id }}
                  </option>
                </select>
              </label>
              <p v-if="!connection.models.length">当前没有可用模型信息，请刷新账号状态。</p>
              <p v-if="modelChanged" class="text-warning">模型尚未保存；保存后需要重新测试。</p>
              <div class="flex gap-8px">
                <ElButton data-action="save-model" :disabled="!canSaveModel" @click="perform('model')">
                  保存模型
                </ElButton>
                <ElButton data-action="test" type="primary" :disabled="!canTest" @click="perform('test')">
                  运行最小测试
                </ElButton>
              </div>
            </div>
          </PagePanel>
          <RateLimits :connection="connection" />
        </div>
      </div>
      <p v-else-if="loading" role="status">正在读取连接状态…</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.connection-content {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
}

.authorization {
  display: flex;
  align-items: flex-start;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--erp-color-info-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-info-soft);
}

.model-select {
  width: 240px;
  height: 32px;
  padding: 0 8px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
}
</style>
