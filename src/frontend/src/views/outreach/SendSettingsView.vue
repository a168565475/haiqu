<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { fetchSendSettings, outreachErrorMessage, updateSendSettings, updateSendingMailbox } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { SendingMailbox, SendSettingsPage } from '@/types/outreach'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('mailer.view_sendsettings'))
const canEdit = computed(() => authStore.hasPermission('mailer.change_sendsettings'))
const canEditMailbox = computed(() => authStore.hasPermission('mailer.change_mailbox'))

const loading = ref(false)
const saving = ref(false)
const errorMessage = ref('')
const page = ref<SendSettingsPage | null>(null)
const etag = ref<string | null>(null)
const form = reactive({ daily_limit: 200, window_start_hour: 9, window_end_hour: 17, min_gap_seconds: 60, max_gap_seconds: 180, fallback_timezone: 'Europe/Berlin' })
const mailboxBusy = ref('')

const usagePercent = computed(() => {
  if (!page.value?.today.limit) return 0
  return Math.min(100, Math.round(page.value.today.sent / page.value.today.limit * 100))
})

function apply(result: { data: SendSettingsPage; etag: string | null }) {
  page.value = result.data
  etag.value = result.etag
  const { updated_at: _ignored, ...values } = result.data.settings
  Object.assign(form, values)
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    apply(await fetchSendSettings())
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

async function save() {
  if (!etag.value) return
  if (form.window_start_hour >= form.window_end_hour) { ElMessage.warning('结束时间必须晚于开始时间'); return }
  if (form.min_gap_seconds > form.max_gap_seconds) { ElMessage.warning('最大间隔不能小于最小间隔'); return }
  saving.value = true
  try {
    apply(await updateSendSettings({ ...form }, etag.value))
    ElMessage.success('已保存')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    saving.value = false
  }
}

async function changeMailbox(mailbox: SendingMailbox, payload: { is_active?: boolean; daily_limit?: number }) {
  mailboxBusy.value = mailbox.id
  try {
    apply(await updateSendingMailbox(mailbox.id, payload, mailbox.version))
    ElMessage.success('已保存')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    await load()
  } finally {
    mailboxBusy.value = ''
  }
}

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page send-settings erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看发信设置" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>发信设置</h1><p>控制每天发多少封、什么时候发；保守起步，看退信情况再慢慢加量</p></div>
          <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <div v-loading="loading" class="settings-grid">
        <section class="erp-list-data panel">
          <h2>今天</h2>
          <div class="today-numbers">
            <p><span>已发</span><strong>{{ page?.today.sent ?? '—' }}</strong></p>
            <p><span>上限</span><strong>{{ page?.today.limit ?? '—' }}</strong></p>
            <p><span>还能发</span><strong>{{ page?.today.remaining ?? '—' }}</strong></p>
            <p><span>排队中</span><strong>{{ page?.queued ?? '—' }}</strong></p>
          </div>
          <el-progress :percentage="usagePercent" :stroke-width="10" />
        </section>

        <section class="erp-list-data panel">
          <h2>发送规则</h2>
          <el-form label-width="130px" :disabled="!canEdit" @submit.prevent>
            <el-form-item label="全系统每天最多"><el-input-number v-model="form.daily_limit" :min="1" :max="5000" :step="50" /><span class="unit">封</span></el-form-item>
            <el-form-item label="收件人工作时间">
              <el-input-number v-model="form.window_start_hour" :min="0" :max="23" /><span class="unit">点 到</span>
              <el-input-number v-model="form.window_end_hour" :min="1" :max="24" /><span class="unit">点（周一到周五，按对方国家时间）</span>
            </el-form-item>
            <el-form-item label="两封信间隔">
              <el-input-number v-model="form.min_gap_seconds" :min="0" :max="3600" :step="30" /><span class="unit">到</span>
              <el-input-number v-model="form.max_gap_seconds" :min="0" :max="3600" :step="30" /><span class="unit">秒（同一发件地址，随机）</span>
            </el-form-item>
            <el-form-item label="国家未知时按"><el-input v-model="form.fallback_timezone" class="timezone" /><span class="unit">时区</span></el-form-item>
            <el-form-item v-if="canEdit"><el-button type="primary" :loading="saving" @click="save">保存</el-button></el-form-item>
          </el-form>
        </section>
      </div>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>发件地址（新增地址暂在后台管理里添加）</span></div>
        <div class="erp-list-table-frame">
          <el-table :data="page?.mailboxes || []" row-key="id" empty-text="还没有发件地址">
            <el-table-column label="发件地址" min-width="220" prop="email_address" />
            <el-table-column label="显示名" min-width="160" prop="display_name" />
            <el-table-column label="发信服务器" min-width="160" prop="smtp_host" />
            <el-table-column label="今天已发" width="100" align="right" prop="sent_today" />
            <el-table-column label="每天上限" width="170">
              <template #default="{ row }">
                <el-input-number :model-value="row.daily_limit" :min="1" :max="500" size="small" :disabled="!canEditMailbox || mailboxBusy === row.id"
                  @change="(value: number | undefined) => value && value !== row.daily_limit && changeMailbox(row, { daily_limit: value })" />
              </template>
            </el-table-column>
            <el-table-column label="启用" width="90">
              <template #default="{ row }">
                <el-switch :model-value="row.is_active" :loading="mailboxBusy === row.id" :disabled="!canEditMailbox"
                  @change="(value: string | number | boolean) => changeMailbox(row, { is_active: Boolean(value) })" />
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.send-settings.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; }
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .settings-grid { display: grid; flex: none; grid-template-columns: minmax(260px, 1fr) 2fr; gap: 14px; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; }
  .today-numbers { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }
  .today-numbers p { display: flex; flex-direction: column; margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .today-numbers strong { font-size: 24px; line-height: 32px; color: var(--el-text-color-primary); font-variant-numeric: tabular-nums; }
  .unit { margin: 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .timezone { width: 200px; }
  .table-card { flex: none; }
  .table-toolbar { font-size: 12px; }
  @media (max-width: 1100px) { .settings-grid { grid-template-columns: 1fr; } }
}
</style>
