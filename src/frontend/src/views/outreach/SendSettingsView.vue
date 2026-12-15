<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { createSendingMailbox, fetchSendSettings, outreachDate, outreachErrorMessage, testChangyou, testMailboxReceive, testMailboxSend, updateChangyou, updateSendSettings, updateSendingMailbox } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { ChangyouInput, MailboxSendTest, MailSecurity, SendChannel, SendingMailbox, SendingMailboxCreate, SendingMailboxInput, SendSettingsPage } from '@/types/outreach'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('mailer.view_sendsettings'))
const canEdit = computed(() => authStore.hasPermission('mailer.change_sendsettings'))
const canEditMailbox = computed(() => authStore.hasPermission('mailer.change_mailbox'))
const canAddMailbox = computed(() => authStore.hasPermission('mailer.add_mailbox'))

const loading = ref(false)
const saving = ref(false)
const errorMessage = ref('')
const page = ref<SendSettingsPage | null>(null)
const etag = ref<string | null>(null)
const form = reactive({
  daily_limit: 200, window_start_hour: 9, window_end_hour: 17, min_gap_seconds: 60, max_gap_seconds: 180, fallback_timezone: 'Europe/Berlin',
  mailbox_daily_cap: 50, imap_interval_minutes: 2, track_opens: false,
})
const mailboxCap = computed(() => page.value?.settings.mailbox_daily_cap ?? 500)
const isAdmin = computed(() => !!page.value?.is_admin)
const mailboxBusy = ref('')

const mailboxNames = computed(() => Object.fromEntries((page.value?.mailboxes || []).map(item => [item.id, item.email_address])))
const stats = computed(() => page.value?.stats || [])

function percent(value: number | null) {
  return value === null ? '—' : `${(value * 100).toFixed(1)}%`
}

const usagePercent = computed(() => {
  if (!page.value?.today.limit) return 0
  return Math.min(100, Math.round(page.value.today.sent / page.value.today.limit * 100))
})

function apply(result: { data: SendSettingsPage; etag: string | null }) {
  page.value = result.data
  etag.value = result.etag
  const { updated_at: _ignored, ...values } = result.data.settings
  Object.assign(form, values)
  if (result.data.changyou) Object.assign(cyForm, { user_id: result.data.changyou.user_id, key: '', from_mailbox: result.data.changyou.from_mailbox })
}

// ── 畅邮云投 ──
const CHANNELS: { value: SendChannel; label: string }[] = [{ value: 'SMTP', label: '邮箱直发' }, { value: 'CHANGYOU', label: '畅邮云投' }]
const channelLabel = (value: SendChannel) => CHANNELS.find(item => item.value === value)?.label || value
const cy = computed(() => page.value?.changyou || null)
const cyForm = reactive({ user_id: '', key: '', from_mailbox: false })
const cySaving = ref(false)
const cyTesting = ref(false)

async function saveChangyou() {
  const payload: ChangyouInput = { user_id: cyForm.user_id.trim(), from_mailbox: cyForm.from_mailbox }
  if (cyForm.key.trim()) payload.key = cyForm.key.trim()
  cySaving.value = true
  try {
    apply(await updateChangyou(payload))
    ElMessage.success('已保存')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    cySaving.value = false
  }
}

async function checkChangyou() {
  cyTesting.value = true
  try {
    apply(await testChangyou())
    if (cy.value?.check_error) ElMessage({ message: cy.value.check_error, type: 'error', duration: 8000, showClose: true })
    else ElMessage.success('连接成功')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    cyTesting.value = false
  }
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.error('复制失败，请手动选中复制')
  }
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

async function changeMailbox(mailbox: SendingMailbox, payload: SendingMailboxInput): Promise<boolean> {
  mailboxBusy.value = mailbox.id
  try {
    apply(await updateSendingMailbox(mailbox.id, payload, mailbox.version))
    ElMessage.success('已保存')
    return true
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    await load()
    return false
  } finally {
    mailboxBusy.value = ''
  }
}

// ── 收信（IMAP） ──
const imapVisible = ref(false)
const imapMailboxId = ref('')
const imapForm = reactive<Required<Pick<SendingMailboxInput, 'display_name' | 'username' | 'smtp_host' | 'smtp_port' | 'smtp_security'
  | 'imap_enabled' | 'imap_host' | 'imap_port' | 'imap_security' | 'use_for_sending' | 'signature'>>>({
  display_name: '', username: '', smtp_host: '', smtp_port: 465, smtp_security: 'SSL',
  imap_enabled: false, imap_host: '', imap_port: 993, imap_security: 'SSL', use_for_sending: true, signature: '',
})
const newPassword = ref('')
const testing = ref(false)
const testResult = ref<MailboxSendTest | null>(null)
const sendingTest = ref(false)
const testTo = ref('')
const imapMailbox = computed(() => page.value?.mailboxes.find(item => item.id === imapMailboxId.value) || null)
const imapDirty = computed(() => {
  const box = imapMailbox.value
  if (!box) return false
  return !!newPassword.value || (Object.keys(imapForm) as (keyof typeof imapForm)[]).some(key => imapForm[key] !== box[key])
})

function openImap(mailbox: SendingMailbox) {
  imapMailboxId.value = mailbox.id
  newPassword.value = ''
  Object.assign(imapForm, {
    display_name: mailbox.display_name, username: mailbox.username, smtp_host: mailbox.smtp_host,
    smtp_port: mailbox.smtp_port || 465, smtp_security: mailbox.smtp_security || 'SSL',
    imap_enabled: mailbox.imap_enabled, imap_host: mailbox.imap_host, imap_port: mailbox.imap_port || 993,
    imap_security: mailbox.imap_security || 'SSL', use_for_sending: mailbox.use_for_sending, signature: mailbox.signature || '',
  })
  testResult.value = null
  testTo.value = mailbox.email_address
  imapVisible.value = true
}

function securityChanged(value: string) {
  const ports: Record<string, number> = { SSL: 993, STARTTLS: 143 }
  if (ports[value] && [993, 143].includes(imapForm.imap_port)) imapForm.imap_port = ports[value]
}

async function saveImap() {
  const box = imapMailbox.value
  if (!box) return
  if (imapForm.imap_enabled && !imapForm.imap_host.trim()) { ElMessage.warning('打开收信前请先填收信服务器地址'); return }
  if (!imapForm.smtp_host.trim()) { ElMessage.warning('请填发信服务器地址'); return }
  const payload: SendingMailboxInput = { ...imapForm, imap_host: imapForm.imap_host.trim(), smtp_host: imapForm.smtp_host.trim() }
  if (newPassword.value) payload.password = newPassword.value
  if (await changeMailbox(box, payload)) {
    newPassword.value = ''
    testResult.value = null
    imapForm.signature = imapMailbox.value?.signature ?? imapForm.signature
  }
}

async function testSend() {
  const box = imapMailbox.value
  if (!box) return
  if (imapDirty.value) { ElMessage.warning('请先保存设置，再测试发信'); return }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(testTo.value.trim())) { ElMessage.warning('请填收件地址'); return }
  sendingTest.value = true
  testResult.value = null
  try {
    testResult.value = await testMailboxSend(box.id, testTo.value.trim())
    ElMessage({ message: testResult.value.message, type: testResult.value.ok ? 'success' : 'error', duration: 6000 })
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    sendingTest.value = false
  }
}

async function testReceive() {
  const box = imapMailbox.value
  if (!box) return
  if (imapDirty.value) { ElMessage.warning('请先保存设置，再测试收信'); return }
  testing.value = true
  testResult.value = null
  try {
    testResult.value = await testMailboxReceive(box.id)
    ElMessage({ message: testResult.value.message, type: testResult.value.ok ? 'success' : 'error', duration: 6000 })
    await load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    testing.value = false
  }
}

// ── 新增邮箱 ──
const PRESETS: Record<string, [string, string]> = {
  '163.com': ['smtp.163.com', 'imap.163.com'],
  '126.com': ['smtp.126.com', 'imap.126.com'],
  'qq.com': ['smtp.qq.com', 'imap.qq.com'],
}
const addVisible = ref(false)
const adding = ref(false)
const emptyAdd = (): SendingMailboxCreate => ({
  email_address: '', display_name: '', username: '', password: '', smtp_host: '', smtp_port: 465, smtp_security: 'SSL',
  imap_host: '', imap_port: 993, imap_security: 'SSL',
})
const addForm = reactive<SendingMailboxCreate>(emptyAdd())

function openAdd() {
  Object.assign(addForm, emptyAdd())
  addVisible.value = true
}

function fillPreset() {
  const domain = addForm.email_address.trim().toLowerCase().split('@')[1] || ''
  const preset = PRESETS[domain]
  if (!preset) return
  if (!addForm.smtp_host) Object.assign(addForm, { smtp_host: preset[0], smtp_port: 465, smtp_security: 'SSL' as MailSecurity })
  if (!addForm.imap_host) Object.assign(addForm, { imap_host: preset[1], imap_port: 993, imap_security: 'SSL' as MailSecurity })
}

async function submitAdd() {
  if (!addForm.email_address.trim() || !addForm.display_name.trim() || !addForm.password || !addForm.smtp_host.trim()) {
    ElMessage.warning('邮箱地址、发件人名字、密码或授权码、发信服务器都要填')
    return
  }
  adding.value = true
  try {
    apply(await createSendingMailbox({ ...addForm, email_address: addForm.email_address.trim(), smtp_host: addForm.smtp_host.trim(),
      imap_host: addForm.imap_host.trim() }))
    addForm.password = ''
    addVisible.value = false
    ElMessage.success('已添加')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    adding.value = false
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
          <div><h1>发信设置</h1></div>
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
          <dl v-if="!canEdit && page" class="rule-list">
            <div><dt>每个邮箱每天最多</dt><dd>{{ page.settings.mailbox_daily_cap }} 封</dd></div>
            <div><dt>收件人工作时间</dt><dd>{{ page.settings.window_start_hour }}–{{ page.settings.window_end_hour }} 点</dd></div>
            <div><dt>两封信间隔</dt><dd>{{ page.settings.min_gap_seconds }}–{{ page.settings.max_gap_seconds }} 秒</dd></div>
            <div><dt>读新邮件</dt><dd>每 {{ page.settings.imap_interval_minutes }} 分钟</dd></div>
          </dl>
          <el-form v-else label-width="140px" :disabled="!canEdit" @submit.prevent>
            <el-form-item label="全系统每天最多"><el-input-number v-model="form.daily_limit" :min="1" :max="5000" :step="50" /><span class="unit">封</span></el-form-item>
            <el-form-item label="每个邮箱每天最多"><el-input-number v-model="form.mailbox_daily_cap" :min="1" :max="500" :step="10" /><span class="unit">封</span></el-form-item>
            <el-form-item label="收件人工作时间">
              <el-input-number v-model="form.window_start_hour" :min="0" :max="23" /><span class="unit">点 到</span>
              <el-input-number v-model="form.window_end_hour" :min="1" :max="24" /><span class="unit">点</span>
            </el-form-item>
            <el-form-item label="两封信间隔">
              <el-input-number v-model="form.min_gap_seconds" :min="0" :max="3600" :step="30" /><span class="unit">到</span>
              <el-input-number v-model="form.max_gap_seconds" :min="0" :max="3600" :step="30" /><span class="unit">秒</span>
            </el-form-item>
            <el-form-item label="国家未知时按"><el-input v-model="form.fallback_timezone" class="timezone" /><span class="unit">时区</span></el-form-item>
            <el-form-item label="读新邮件"><span class="unit unit--lead">每</span><el-input-number v-model="form.imap_interval_minutes" :min="1" :max="60" /><span class="unit">分钟</span></el-form-item>
            <el-form-item label="打开追踪"><el-switch v-model="form.track_opens" /></el-form-item>
            <el-form-item v-if="canEdit"><el-button type="primary" :loading="saving" @click="save">保存</el-button></el-form-item>
          </el-form>
        </section>
      </div>

      <section v-if="cy" class="erp-list-data panel changyou">
        <h2>畅邮云投</h2>
        <div class="changyou-grid">
          <el-form label-width="110px" @submit.prevent>
            <el-form-item label="Token ID"><el-input v-model="cyForm.user_id" maxlength="100" autocomplete="off" /></el-form-item>
            <el-form-item label="Token Key">
              <el-input v-model="cyForm.key" type="password" show-password autocomplete="new-password" maxlength="200"
                :placeholder="cy.key_hint ? `已保存 ····${cy.key_hint}` : ''" />
            </el-form-item>
            <el-form-item label="发件地址">
              <el-radio-group v-model="cyForm.from_mailbox">
                <el-radio-button :value="false">畅邮随机地址</el-radio-button><el-radio-button :value="true">业务员邮箱（显示代发）</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="cySaving" @click="saveChangyou">保存</el-button>
              <el-button :loading="cyTesting" :disabled="!cy.configured" @click="checkChangyou">测试连接</el-button>
            </el-form-item>
          </el-form>
          <div>
            <dl class="rule-list">
              <div><dt>余额</dt><dd>{{ cy.summary?.balance_count ?? '—' }}</dd></div>
              <div><dt>今日已用</dt><dd>{{ cy.summary?.today_count ?? '—' }}</dd></div>
              <div><dt>近 7 天</dt><dd>{{ cy.summary?.week_count ?? '—' }}</dd></div>
              <div><dt>白名单 IP</dt><dd>{{ cy.summary?.white_ips || '—' }}</dd></div>
              <div><dt>上次检查</dt><dd>{{ outreachDate(cy.checked_at) }}</dd></div>
            </dl>
            <p v-if="cy.check_error" class="imap-error check-error">{{ cy.check_error }}</p>
          </div>
        </div>
        <h3>回调地址</h3>
        <div class="callback-list">
          <div v-for="item in cy.callback_urls" :key="item.kind" class="callback-row">
            <span class="callback-label">{{ item.label }}</span>
            <el-input :model-value="item.url" readonly />
            <el-button @click="copyText(item.url)">复制</el-button>
          </div>
        </div>
      </section>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar">
          <span>发件地址</span>
          <el-button v-if="canAddMailbox" type="primary" size="small" @click="openAdd">新增邮箱</el-button>
        </div>
        <div class="erp-list-table-frame">
          <el-table :data="page?.mailboxes || []" row-key="id" empty-text="还没有发件地址">
            <el-table-column label="发件地址" min-width="220" prop="email_address" />
            <el-table-column label="显示名" min-width="160" prop="display_name" />
            <el-table-column label="发信方式" width="130">
              <template #default="{ row }">
                <el-select v-if="isAdmin" :model-value="row.send_channel" size="small" :disabled="mailboxBusy === row.id"
                  @change="(value: SendChannel) => value !== row.send_channel && changeMailbox(row, { send_channel: value })">
                  <el-option v-for="item in CHANNELS" :key="item.value" :label="item.label" :value="item.value" />
                </el-select>
                <span v-else>{{ channelLabel(row.send_channel) }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="isAdmin" label="负责人" width="110"><template #default="{ row }">{{ row.owner_name || '—' }}</template></el-table-column>
            <el-table-column label="发信服务器" min-width="160" prop="smtp_host" />
            <el-table-column label="今天已发" width="100" align="right" prop="sent_today" />
            <el-table-column label="每天上限" width="170">
              <template #default="{ row }">
                <el-input-number :model-value="Math.min(row.daily_limit, mailboxCap)" :min="1" :max="mailboxCap" size="small" :disabled="!canEditMailbox || mailboxBusy === row.id"
                  @change="(value: number | undefined) => value && value !== row.daily_limit && changeMailbox(row, { daily_limit: value })" />
              </template>
            </el-table-column>
            <el-table-column label="状态" min-width="150">
              <template #default="{ row }">
                <template v-if="row.paused_at">
                  <el-tooltip :content="row.pause_reason" placement="top"><el-tag type="danger" size="small">已暂停</el-tag></el-tooltip>
                  <el-button v-if="canEditMailbox" link type="primary" :loading="mailboxBusy === row.id" @click="changeMailbox(row, { resume: true })">恢复</el-button>
                </template>
                <el-tag v-else-if="row.is_active" type="success" size="small">正常</el-tag>
                <span v-else class="muted">未启用</span>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="90">
              <template #default="{ row }">
                <el-switch :model-value="row.is_active" :loading="mailboxBusy === row.id" :disabled="!canEditMailbox"
                  @change="(value: string | number | boolean) => changeMailbox(row, { is_active: Boolean(value) })" />
              </template>
            </el-table-column>
            <el-table-column label="收信" min-width="230">
              <template #default="{ row }">
                <div class="imap-cell">
                  <span v-if="!row.imap_enabled" class="muted">没开</span>
                  <span v-else-if="row.imap_error_code" class="imap-error" :title="row.imap_error_detail">出错：{{ row.imap_error_code }}</span>
                  <span v-else-if="row.imap_checked_at">正常 · {{ outreachDate(row.imap_checked_at) }}</span>
                  <span v-else class="muted">等待第一次读信</span>
                  <el-button v-if="canEditMailbox" link type="primary" @click="openImap(row)">设置</el-button>
                </div>
                <div v-if="!row.use_for_sending" class="muted">只收信，不用来发信</div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>
      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>最近 14 天</span></div>
        <div class="erp-list-table-frame">
          <el-table :data="stats" empty-text="最近 14 天没有发信" max-height="420">
            <el-table-column label="日期" width="110" prop="date" />
            <el-table-column label="发件地址" min-width="200"><template #default="{ row }">{{ mailboxNames[row.mailbox_id] || '—' }}</template></el-table-column>
            <el-table-column label="发出" width="80" align="right" prop="sent" />
            <el-table-column label="硬退信" width="80" align="right" prop="bounced" />
            <el-table-column label="退信率" width="90" align="right">
              <template #default="{ row }"><span :class="{ 'imap-error': (row.bounce_rate ?? 0) > 0.05 }">{{ percent(row.bounce_rate) }}</span></template>
            </el-table-column>
            <el-table-column label="退订" width="70" align="right" prop="unsubscribed" />
            <el-table-column label="回信" width="70" align="right" prop="replied" />
            <el-table-column label="有兴趣" width="80" align="right" prop="interested" />
            <el-table-column label="投诉" width="70" align="right">
              <template #default="{ row }"><span :class="{ 'imap-error': row.complaints > 0 }">{{ row.complaints }}</span></template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <AppWindowDialog v-model="imapVisible" :title="`邮箱设置：${imapMailbox?.email_address || ''}`" :width="560">
        <el-form label-width="120px" @submit.prevent>
          <el-form-item label="发件人名字"><el-input v-model="imapForm.display_name" maxlength="150" /></el-form-item>
          <el-form-item label="登录用户名"><el-input v-model="imapForm.username" maxlength="254" /></el-form-item>
          <el-form-item label="新密码或授权码"><el-input v-model="newPassword" type="password" show-password autocomplete="new-password" maxlength="500" /></el-form-item>
          <el-form-item label="发信服务器"><el-input v-model="imapForm.smtp_host" /></el-form-item>
          <el-form-item label="发信加密">
            <el-radio-group v-model="imapForm.smtp_security">
              <el-radio-button value="SSL">SSL</el-radio-button><el-radio-button value="STARTTLS">STARTTLS</el-radio-button><el-radio-button value="NONE">不加密（仅开发）</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="发信端口"><el-input-number v-model="imapForm.smtp_port" :min="1" :max="65535" :controls="false" /></el-form-item>
          <el-form-item label="读这个邮箱"><el-switch v-model="imapForm.imap_enabled" /></el-form-item>
          <el-form-item label="收信服务器"><el-input v-model="imapForm.imap_host" placeholder="例如 imap.exmail.qq.com" /></el-form-item>
          <el-form-item label="收信加密">
            <el-radio-group v-model="imapForm.imap_security" @change="(value: string | number | boolean | undefined) => securityChanged(String(value))">
              <el-radio-button value="SSL">SSL</el-radio-button><el-radio-button value="STARTTLS">STARTTLS</el-radio-button><el-radio-button value="NONE">不加密（仅开发）</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="收信端口"><el-input-number v-model="imapForm.imap_port" :min="1" :max="65535" :controls="false" /></el-form-item>
          <el-form-item label="用来发信"><el-switch v-model="imapForm.use_for_sending" /></el-form-item>
          <el-form-item label="签名"><el-input v-model="imapForm.signature" type="textarea" :rows="6" maxlength="2000" /></el-form-item>
          <el-form-item label="测试收件地址"><el-input v-model="testTo" maxlength="254" /></el-form-item>
          <el-form-item v-if="imapMailbox?.imap_checked_at || imapMailbox?.imap_error_code" label="上次读信">
            <span>{{ outreachDate(imapMailbox?.imap_checked_at) }}</span>
            <span v-if="imapMailbox?.imap_error_code" class="imap-error">　{{ imapMailbox?.imap_error_code }}：{{ imapMailbox?.imap_error_detail }}</span>
          </el-form-item>
        </el-form>
        <el-alert v-if="testResult" :title="testResult.message" :type="testResult.ok ? 'success' : 'error'" :closable="false" show-icon />
        <template #footer>
          <el-button :loading="sendingTest" :disabled="!testTo.trim()" @click="testSend">测试发信</el-button>
          <el-button :loading="testing" :disabled="!imapMailbox?.imap_host" @click="testReceive">测试收信</el-button>
          <el-button type="primary" :loading="mailboxBusy === imapMailboxId" :disabled="!imapDirty" @click="saveImap">保存</el-button>
          <el-button @click="imapVisible = false">关闭</el-button>
        </template>
      </AppWindowDialog>
      <AppWindowDialog v-model="addVisible" title="新增邮箱" :width="560">
        <el-form label-width="120px" @submit.prevent>
          <el-form-item label="邮箱地址" required><el-input v-model="addForm.email_address" maxlength="254" @blur="fillPreset" /></el-form-item>
          <el-form-item label="发件人名字" required><el-input v-model="addForm.display_name" maxlength="150" /></el-form-item>
          <el-form-item label="登录用户名"><el-input v-model="addForm.username" :placeholder="addForm.email_address" maxlength="254" /></el-form-item>
          <el-form-item label="密码或授权码" required><el-input v-model="addForm.password" type="password" show-password autocomplete="new-password" maxlength="500" /></el-form-item>
          <el-form-item label="发信服务器" required><el-input v-model="addForm.smtp_host" /></el-form-item>
          <el-form-item label="发信加密">
            <el-radio-group v-model="addForm.smtp_security">
              <el-radio-button value="SSL">SSL</el-radio-button><el-radio-button value="STARTTLS">STARTTLS</el-radio-button><el-radio-button value="NONE">不加密（仅开发）</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="发信端口"><el-input-number v-model="addForm.smtp_port" :min="1" :max="65535" :controls="false" /></el-form-item>
          <el-form-item label="收信服务器"><el-input v-model="addForm.imap_host" /></el-form-item>
          <el-form-item label="收信加密">
            <el-radio-group v-model="addForm.imap_security">
              <el-radio-button value="SSL">SSL</el-radio-button><el-radio-button value="STARTTLS">STARTTLS</el-radio-button><el-radio-button value="NONE">不加密（仅开发）</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="收信端口"><el-input-number v-model="addForm.imap_port" :min="1" :max="65535" :controls="false" /></el-form-item>
        </el-form>
        <template #footer>
          <el-button type="primary" :loading="adding" @click="submitAdd">添加</el-button>
          <el-button @click="addVisible = false">取消</el-button>
        </template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.hint { margin: 0; font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
.unit { margin: 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
.imap-error { color: var(--el-color-danger); }
.outreach-page.send-settings.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; }
  .settings-grid { display: grid; flex: none; grid-template-columns: minmax(260px, 1fr) 2fr; gap: 14px; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; }
  .today-numbers { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }
  .today-numbers p { display: flex; flex-direction: column; margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .today-numbers strong { font-size: 24px; line-height: 32px; color: var(--el-text-color-primary); font-variant-numeric: tabular-nums; }
  .unit { margin: 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .timezone { width: 200px; }
  .table-card { flex: none; }
  .table-toolbar { font-size: 12px; display: flex; align-items: center; justify-content: space-between; }
  .imap-cell { display: flex; align-items: center; gap: 8px; }
  .muted { font-size: 12px; color: var(--erp-color-text-secondary); }
  .imap-error { color: var(--el-color-danger); }
  .changyou { flex: none; }
  .changyou h3 { margin: 6px 0 10px; font-size: 14px; }
  .changyou-grid { display: grid; grid-template-columns: minmax(360px, 1fr) minmax(280px, 1fr); gap: 24px; align-items: start; }
  .check-error { margin: 12px 0 0; font-size: 12px; line-height: 18px; word-break: break-all; }
  .callback-list { display: grid; gap: 8px; }
  .callback-row { display: grid; grid-template-columns: 130px minmax(0, 1fr) auto; gap: 10px; align-items: center; }
  .callback-label { font-size: 13px; color: var(--erp-color-text-secondary); }
  @media (max-width: 1100px) { .settings-grid, .changyou-grid { grid-template-columns: 1fr; } }
}
.rule-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 24px; margin: 0;
  dt { color: var(--erp-color-text-secondary); font-size: 12px; } dd { margin: 2px 0 0; font-size: 15px; font-weight: 600; font-variant-numeric: tabular-nums; } }
.unit--lead { margin-left: 0; }
</style>
