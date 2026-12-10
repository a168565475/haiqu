<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchInboundMail, handleInboundMail, outreachDate, outreachErrorMessage, reclassifyInboundMail } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { InboundMailDetail, OutreachChoice } from '@/types/outreach'

import { classifiedByLabel, inboundCategoryTone, reclassifyOptions } from './inboundDisplay'

const props = defineProps<{ linkId: string | null; categories: OutreachChoice[] }>()
const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ changed: [] }>()

const authStore = useAuthStore()
const canChange = computed(() => authStore.hasPermission('outreach.change_inboundlink'))
const canAssist = computed(() => authStore.hasPermission('outreach.add_assistantthread'))
const router = useRouter()
const loading = ref(false)
const busy = ref(false)
const detail = ref<InboundMailDetail | null>(null)
const etag = ref<string | null>(null)
const newCategory = ref('')
const options = computed(() => reclassifyOptions(props.categories, detail.value?.category || ''))

async function load() {
  if (!props.linkId) return
  loading.value = true
  detail.value = null
  newCategory.value = ''
  try {
    const result = await fetchInboundMail(props.linkId)
    detail.value = result.data
    etag.value = result.etag
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    visible.value = false
  } finally {
    loading.value = false
  }
}

watch(() => [visible.value, props.linkId], () => { if (visible.value) void load() }, { immediate: true })

async function run(action: () => Promise<{ data: InboundMailDetail; etag: string | null }>, done: string) {
  busy.value = true
  try {
    const result = await action()
    detail.value = result.data
    etag.value = result.etag
    newCategory.value = ''
    ElMessage.success(done)
    emit('changed')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = false
  }
}

function toggleHandled() {
  if (!detail.value || !etag.value) return
  const handled = !detail.value.handled
  const id = detail.value.id
  const version = etag.value
  void run(() => handleInboundMail(id, handled, version), handled ? '已标为处理完' : '已改回待处理')
}

async function reclassify() {
  if (!detail.value || !etag.value || !newCategory.value) return
  const label = options.value.find(item => item.value === newCategory.value)?.label || newCategory.value
  const strong = ['UNSUBSCRIBE', 'BOUNCE', 'COMPLAINT'].includes(newCategory.value)
  const stops = newCategory.value === 'REPLY'
  try {
    await ElMessageBox.confirm(
      `把这封信改为「${label}」？${strong ? `${detail.value.counterpart_email || detail.value.from_address} 会加入禁止发送名单。` : ''}`
        + `${stops ? '这个联系人正在发的开发信会停发。' : ''}已经做过的处理不会撤销。`,
      '改分类', { confirmButtonText: '确定', cancelButtonText: '取消', type: strong || stops ? 'warning' : 'info' })
  } catch {
    return
  }
  const id = detail.value.id
  const version = etag.value
  const category = newCategory.value
  void run(() => reclassifyInboundMail(id, category, version), '已改分类')
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="detail?.subject || '收到的邮件'" :width="760">
    <div v-loading="loading" class="inbound-detail">
      <template v-if="detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="分类">
            <span :class="['erp-list-tag', `erp-list-tag--${inboundCategoryTone[detail.category] || 'neutral'}`]">{{ detail.category_label }}</span>
            <span class="muted">（{{ classifiedByLabel[detail.classified_by] || '—' }}：{{ detail.classify_reason || '—' }}）</span>
          </el-descriptions-item>
          <el-descriptions-item label="收到时间">{{ outreachDate(detail.received_at) }}</el-descriptions-item>
          <el-descriptions-item label="发件人">{{ detail.from_name }} &lt;{{ detail.from_address }}&gt;</el-descriptions-item>
          <el-descriptions-item label="收件邮箱">{{ detail.mailbox_address }}</el-descriptions-item>
          <el-descriptions-item label="线索公司">{{ detail.company_name || '对不上' }}</el-descriptions-item>
          <el-descriptions-item label="联系人">{{ detail.contact_name || '对不上' }}<span v-if="detail.counterpart_email" class="muted">（{{ detail.counterpart_email }}）</span></el-descriptions-item>
          <el-descriptions-item label="回的是哪封" :span="2">
            <template v-if="detail.outbound_subject">{{ detail.outbound_subject }}<span class="muted">（{{ outreachDate(detail.outbound_sent_at) }} 发出）</span></template>
            <template v-else>对不上我们发的信</template>
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.bounce_status || detail.bounce_diagnostic" label="退信原因" :span="2">{{ detail.bounce_status }} {{ detail.bounce_diagnostic }}</el-descriptions-item>
          <el-descriptions-item label="系统处理" :span="2">{{ detail.action_taken || '没有自动处理' }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ detail.owner_name || '—' }}</el-descriptions-item>
          <el-descriptions-item label="处理状态">{{ detail.handled ? `已处理${detail.handled_by_name ? `（${detail.handled_by_name}）` : '（自动）'}` : '待处理' }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.attachment_names.length" label="附件（未保存）" :span="2">{{ detail.attachment_names.join('、') }}</el-descriptions-item>
        </el-descriptions>
        <template v-if="detail.ai_summary_zh">
          <h3 class="section-title">AI 摘要 <span class="muted">{{ detail.ai_label_text }}</span></h3>
          <p class="summary">{{ detail.ai_summary_zh }}</p>
        </template>
        <h3 class="section-title">正文</h3>
        <pre class="mail-body">{{ detail.text_body || '（没有文字内容）' }}</pre>
      </template>
    </div>
    <template #footer>
      <div class="footer">
        <div v-if="canChange && detail" class="reclassify">
          <el-select v-model="newCategory" placeholder="改分类为…" size="default" clearable>
            <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
          <el-button :disabled="!newCategory" :loading="busy" @click="reclassify">改分类</el-button>
        </div>
        <span class="spacer" />
        <el-button v-if="canAssist && detail && props.linkId" @click="router.push({ name: 'outreach-assistant', query: { inbound: props.linkId } })">回复建议</el-button>
        <el-button v-if="canChange && detail" :type="detail.handled ? 'default' : 'primary'" :loading="busy" @click="toggleHandled">
          {{ detail.handled ? '改回待处理' : '标为处理完' }}
        </el-button>
        <el-button @click="visible = false">关闭</el-button>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.inbound-detail { display: flex; flex-direction: column; gap: 12px; }
.muted { margin-left: 4px; font-size: 12px; color: var(--erp-color-text-secondary); }
.section-title { margin: 8px 0 0; font-size: 15px; }
.summary { margin: 0; padding: 10px 12px; font-size: 13px; background: var(--el-color-success-light-9); border-radius: var(--erp-radius-control); }
.mail-body { max-height: 340px; overflow: auto; margin: 0; padding: 12px; white-space: pre-wrap; word-break: break-word; font: inherit; color: var(--el-text-color-primary); font-size: 13px; background: var(--erp-table-header-background); border-radius: var(--erp-radius-control); }
.footer { display: flex; align-items: center; gap: 8px; }
.reclassify { display: flex; gap: 8px; }
.reclassify :deep(.el-select) { width: 160px; }
.spacer { flex: 1; }
</style>
