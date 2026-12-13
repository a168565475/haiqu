<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { addFoundContacts, fetchContactLookup, findContacts, findPersonEmail, outreachDate, outreachErrorMessage } from '@/api/outreach'
import type { ContactLookupPage, FoundPerson } from '@/types/outreach'

const props = defineProps<{ companyId: string; companyName: string }>()
const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ added: [] }>()

const page = ref<ContactLookupPage | null>(null)
const loading = ref(false)
const busy = ref(false)
const channel = ref('')
const selected = ref<string[]>([])
const emailBusy = ref<number | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined

const lookup = computed(() => page.value?.lookup || null)
const running = computed(() => ['QUEUED', 'RUNNING'].includes(lookup.value?.status || ''))
const people = computed(() => lookup.value?.people || [])
const STATUS: Record<string, { label: string; tone: string }> = {
  VALID: { label: '能收信', tone: 'good' }, RISKY: { label: '没法确认', tone: 'warn' },
  UNVERIFIED: { label: '没验证', tone: 'muted' }, INVALID: { label: '无效', tone: 'bad' },
}

function stop() {
  if (timer) clearTimeout(timer)
  timer = undefined
}

function apply(next: ContactLookupPage) {
  page.value = next
  if (!channel.value || !next.finders.some(f => f.code === channel.value)) channel.value = next.finders[0]?.code || ''
  selected.value = selected.value.filter(email => next.lookup?.people.some(p => p.email === email && !p.added))
  stop()
  if (['QUEUED', 'RUNNING'].includes(next.lookup?.status || '') && visible.value) timer = setTimeout(refresh, 2500)
}

async function refresh() {
  try {
    apply(await fetchContactLookup(props.companyId))
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  }
}

watch(visible, async open => {
  stop()
  if (!open) return
  page.value = null
  selected.value = []
  loading.value = true
  await refresh()
  loading.value = false
}, { immediate: true })
onBeforeUnmount(stop)

async function find(force = false) {
  busy.value = true
  try {
    apply(await findContacts(props.companyId, { channel: channel.value, force }))
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = false
  }
}

async function findEmail(index: number) {
  if (!lookup.value) return
  emailBusy.value = index
  try {
    apply(await findPersonEmail(props.companyId, lookup.value.id, index))
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    emailBusy.value = null
  }
}

function toggle(person: FoundPerson, on: boolean) {
  selected.value = on ? [...selected.value, person.email] : selected.value.filter(email => email !== person.email)
}

async function add() {
  if (!lookup.value || !selected.value.length) return
  busy.value = true
  try {
    const result = await addFoundContacts(props.companyId, lookup.value.id, selected.value)
    ElMessage.success(`已加 ${result.added ?? 0} 个联系人`)
    selected.value = []
    apply(result)
    emit('added')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="`查联系人：${companyName}`" :width="900">
    <div v-loading="loading" class="finder">
      <div class="finder-bar">
        <span class="domain">{{ page?.domain || '—' }}</span>
        <el-radio-group v-if="(page?.finders.length || 0) > 1" v-model="channel" size="small">
          <el-radio-button v-for="item in page?.finders" :key="item.code" :value="item.code">{{ item.name }}</el-radio-button>
        </el-radio-group>
        <span v-else-if="page?.finders.length" class="muted">{{ page.finders[0].name }}</span>
        <span class="spacer" />
        <template v-if="lookup && !running">
          <span class="muted">{{ lookup.channel }} · {{ outreachDate(lookup.finished_at || lookup.created_at) }} · 用了 {{ lookup.credits_used }} 点</span>
          <el-button size="small" :loading="busy" :disabled="!page?.finders.length" @click="find(true)">重新查</el-button>
        </template>
        <el-button v-else-if="!lookup" type="primary" size="small" :loading="busy" :disabled="!page?.finders.length || !page?.domain" @click="find()">查联系人</el-button>
      </div>

      <el-empty v-if="page && !page.finders.length && !lookup" description="没有能用的查联系人渠道" :image-size="64" />
      <div v-else-if="running" class="running"><span class="dot" />{{ lookup?.status_label }}</div>
      <el-alert v-else-if="lookup?.status === 'FAILED'" :title="lookup.error || '查询失败'" type="error" show-icon :closable="false" />

      <el-table v-if="lookup?.status === 'DONE'" :data="people" size="small" empty-text="没查到人">
        <el-table-column width="44">
          <template #default="{ row }">
            <el-checkbox v-if="row.email" :model-value="row.added || selected.includes(row.email)" :disabled="row.added"
              @change="(value: string | number | boolean) => toggle(row, Boolean(value))" />
          </template>
        </el-table-column>
        <el-table-column label="姓名" min-width="190">
          <template #default="{ row }">
            <a v-if="row.linkedin_url" :href="row.linkedin_url" target="_blank" rel="noopener noreferrer">{{ row.full_name || '—' }}</a>
            <span v-else>{{ row.full_name || '—' }}</span>
            <span v-if="row.decision_maker" class="pill pill--key">关键人</span>
          </template>
        </el-table-column>
        <el-table-column label="职位" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <a v-if="row.source_url && !row.linkedin_url" :href="row.source_url" target="_blank" rel="noopener noreferrer">{{ row.title || '—' }}</a>
            <span v-else>{{ row.title || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="邮箱" min-width="210" show-overflow-tooltip>
          <template #default="{ row, $index }">
            <span v-if="row.email">{{ row.email }}</span>
            <span v-else-if="row.email_missing" class="muted">{{ row.email_lookup }} 没查到</span>
            <el-button v-else-if="page?.email_finder" link type="primary" size="small" :loading="emailBusy === $index"
                       :disabled="emailBusy !== null" @click="findEmail($index)">查邮箱</el-button>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="邮箱状态" width="140">
          <template #default="{ row }">
            <span v-if="row.email" :class="['pill', `pill--${STATUS[row.email_status]?.tone || 'muted'}`]">{{ STATUS[row.email_status]?.label || row.email_status }}</span>
            <span v-if="row.confidence" class="muted conf">{{ row.confidence }}</span>
          </template>
        </el-table-column>
        <el-table-column label="" width="80">
          <template #default="{ row }"><span v-if="row.added" class="muted">已加</span></template>
        </el-table-column>
      </el-table>
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="busy" :disabled="!selected.length" @click="add">加进联系人{{ selected.length ? `（${selected.length}）` : '' }}</el-button>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.finder { min-height: 160px; display: flex; flex-direction: column; gap: 12px; }
.finder-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.domain { font-weight: 600; font-variant-numeric: tabular-nums; }
.spacer { flex: 1; }
.muted { color: var(--erp-color-text-muted); font-size: 12px; }
.conf { margin-left: 6px; font-variant-numeric: tabular-nums; }
.running { display: flex; align-items: center; gap: 8px; padding: 32px 0; justify-content: center; color: var(--erp-color-text-secondary); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--erp-color-primary); animation: pulse 1.2s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: .3; } }
.pill { display: inline-block; margin-left: 6px; padding: 0 7px; border-radius: 9px; font-size: 12px; line-height: 18px; white-space: nowrap;
  background: color-mix(in srgb, var(--erp-color-text-muted) 14%, transparent); color: var(--erp-color-text-secondary); }
td .pill:first-child { margin-left: 0; }
.pill--key { background: color-mix(in srgb, #c84e28 14%, transparent); color: #a63f1f; }
.pill--good { background: color-mix(in srgb, #2b8a3e 14%, transparent); color: #2b8a3e; }
.pill--warn { background: color-mix(in srgb, #d9822b 16%, transparent); color: #a8601a; }
.pill--bad { background: color-mix(in srgb, #c92a2a 14%, transparent); color: #c92a2a; }
</style>
