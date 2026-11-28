<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getWarehouseDetail, getWarehouseOverview } from '@/api/warehouseWorkbench'
import { useAuthStore } from '@/stores/auth'
import type { WarehouseDrill, WarehouseOverview, WarehouseQueue, WarehouseReference } from '@/types/warehouseWorkbench'
import { isWeComBrowser } from '@/utils/wecom'
import { workbenchErrorMessage } from '@/utils/workbench'
import WarehouseWorkbenchDialog from './WarehouseWorkbenchDialog.vue'
import { quantity, queueLabels, rowIdentity } from './WarehouseWorkbenchDisplay'

const props = defineProps<{ queue?: WarehouseQueue }>()
const route = useRoute(), router = useRouter(), auth = useAuthStore()
const queues = [
  { key: 'purchase', label: '采购待收货', unit: '张采购单' },
  { key: 'issue', label: '生产待发料', unit: '个生产任务' },
  { key: 'inbound', label: '交仓待入库', unit: '张入库单' },
] as const
const overview = ref<WarehouseOverview | null>(null)
const error = ref(''), retry = ref(0)
const priority = computed(() => overview.value?.priority[0])
const material = ref(''), materialError = ref('')
const inWeCom = isWeComBrowser()
const home = { name: 'warehouse-webview', params: { queue: '' } }
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', timeZone: 'Asia/Shanghai' })
const drill = computed<WarehouseDrill | null>(() => {
  if (!props.queue) return null
  const { kind, id } = route.query
  return typeof kind === 'string' && typeof id === 'string'
    ? { type: 'detail', queue: props.queue, kind, id }
    : { type: 'items', queue: props.queue }
})

function entryUrl(queue: WarehouseQueue, document?: WarehouseReference) {
  const path = router.resolve({ name: 'warehouse-webview', params: { queue },
    query: document ? { kind: document.kind, id: document.id } : {} }).href
  return inWeCom ? 'wxwork://openurl?url=' + encodeURIComponent(new URL(path, window.location.origin).href) : path
}

watch([() => auth.identityGeneration, () => !props.queue, retry], async ([, showCard], _, cleanup) => {
  overview.value = null
  error.value = ''
  if (!showCard) return
  const request = new AbortController()
  cleanup(() => request.abort())
  try {
    const data = await getWarehouseOverview(request.signal)
    if (!request.signal.aborted) overview.value = data
  } catch (cause) {
    if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, '加载仓库待办')
  }
}, { immediate: true })

watch([priority, drill], async ([row, openDrill], _, cleanup) => {
  material.value = ''
  materialError.value = ''
  if (!row || openDrill) return
  const request = new AbortController()
  cleanup(() => request.abort())
  try {
    const doc = await getWarehouseDetail(row, request.signal)
    // 同一采购单可分多次到货，只提示触发这张优先单的到货日所欠的物料。
    const line = doc.lines.find(item => item.remaining !== null && Number(item.remaining) > 0
      && (row.queue !== 'purchase' || item.date === row.date))
    if (!request.signal.aborted && line) material.value = line.name + ' · ' + queueLabels[row.queue].remaining + ' ' + quantity(line.remaining, line.unit)
  } catch (cause) {
    if (!request.signal.aborted) materialError.value = workbenchErrorMessage(cause, '加载优先单物料')
  }
}, { immediate: true })

function refreshVisibleCard() {
  if (!props.queue && document.visibilityState === 'visible') retry.value++
}
onMounted(() => document.addEventListener('visibilitychange', refreshVisibleCard))
onUnmounted(() => document.removeEventListener('visibilitychange', refreshVisibleCard))
</script>

<template>
  <main v-if="drill" class="warehouse-webview-detail">
    <RouterLink :to="home" class="return-link">‹ 仓库待办</RouterLink>
    <WarehouseWorkbenchDialog :key="auth.identityGeneration + route.fullPath" :initial="drill"
      embedded @close="router.push(home)" />
  </main>
  <div v-else class="warehouse-webview-stage" :class="{ 'local-preview': !inWeCom }">
    <main class="warehouse-webview-card" aria-label="仓库待办">
      <header><h1>仓库待办</h1><time v-if="overview" :datetime="overview.as_of">{{ dateFormat.format(new Date(overview.as_of)) }}</time></header>
      <p v-if="error" class="state" role="alert">{{ error }} <button type="button" @click="retry++">重试</button></p>
      <p v-else-if="!overview" class="state" role="status">正在加载仓库待办…</p>
      <template v-else>
        <div class="metrics">
          <a v-for="{ key, label, unit } in queues" :key="key" :data-queue="key"
            :href="overview.queues[key].available ? entryUrl(key) : undefined"
            :aria-disabled="!overview.queues[key].available"
            :aria-label="label + '，' + (overview.queues[key].available ? (overview.queues[key].count ?? '—') + ' ' + unit : '无查看权限')">
            <strong>{{ overview.queues[key].count ?? '—' }}</strong><span>{{ label }}</span>
            <small v-if="!overview.queues[key].available">无查看权限</small>
          </a>
        </div>
        <a v-if="priority" class="priority" :href="entryUrl(priority.queue, priority)">
          <b>先处理</b><span><strong>{{ material || [queueLabels[priority.queue].title, priority.party].filter(Boolean).join(' · ') }}</strong>
            <small :title="materialError || undefined">{{ rowIdentity(priority) }}<template v-if="materialError"> · 明细需重试</template></small></span><i aria-hidden="true">›</i>
        </a>
        <p v-else class="no-priority">暂无需要优先跟进的到期单据</p>
      </template>
    </main>
  </div>
</template>

<style lang="scss" src="./WarehouseWorkbench.scss"></style>
<style scoped lang="scss">
.warehouse-webview-stage { --warehouse-scene: url('@/assets/warehouse-workbench-aisle.webp'); }
.warehouse-webview-card, .warehouse-webview-detail { font-family: var(--erp-font-body); }
.warehouse-webview-card {
  box-sizing: border-box; width: 100%; height: 171px; padding: 10px 14px;
  display: grid; grid-template-rows: 25px minmax(0,1fr) 45px; gap: 5px;
  color: #18374a; background: linear-gradient(90deg, #f5f9fbee 0%, #f5f9fbdc 48%, #f5f9fbad 68%, transparent 90%),
    var(--warehouse-scene) center / cover no-repeat, #e1ebef;
  header { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  h1, p { margin: 0; } h1 { font-size: 18px; line-height: 1.25; }
  time { font-size: 12px; color: #3e5562; padding: 2px 7px; border-radius: 4px; background: #f6fafbec; }
  a { color: inherit; text-decoration: none; } a:focus-visible { outline: 2px solid #226d91; outline-offset: -2px; }
  .metrics { width: min(80%, 360px); display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); }
  .metrics a { display: flex; flex-direction: column; justify-content: center; align-items: flex-start; gap: 1px;
    width: fit-content; min-width: 44px; font-size: 13px; line-height: 18px; }
  .metrics strong { color: #163c54; font: 650 30px/1.1 'Segoe UI', var(--erp-font-body); font-variant-numeric: tabular-nums; }
  .metrics small, .priority small { font-size: 12px; color: #4b606d; }
  .metrics [aria-disabled=true] strong { color: #607582; }
  .priority { display: grid; grid-template-columns: auto minmax(0,1fr) auto; align-items: center; gap: 9px; padding: 3px 10px; border-radius: 6px;
    background: #fafdfbf2; box-shadow: 0 1px 4px #19394b20; }
  .priority b { border-radius: 4px; padding: 2px 6px; background: #ffedcc; color: #78470d; font-size: 12px; }
  .priority strong, .priority small { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 18px; }
  .priority strong { font-size: 13px; font-weight: 600; } .priority i { color: #496776; font: 20px/1 sans-serif; }
  .state, .no-priority { align-self: center; justify-self: start; margin: 0; padding: 6px 8px; border-radius: 4px; background: #f6fafbed; color: #405965; font-size: 13px; }
  .state { grid-row: 2 / 4; }
}
.warehouse-webview-detail {
  width: 100%; max-width: 760px; margin: 0 auto; padding: 0 12px 16px; overflow-wrap: anywhere; color: var(--erp-color-text-primary);
  .return-link { display: inline-flex; min-height: 44px; align-items: center; color: var(--erp-menu-accent); text-decoration: none; }
  :deep(.webview-title) { font-size: 19px; margin: 0 0 12px; }
  :deep(.webview-records) { display: grid; gap: 8px; }
  :deep(.webview-record) { display: grid; gap: 3px; min-height: 48px; padding: 10px; text-align: left; font: inherit; color: inherit;
    border: 1px solid var(--erp-color-border); border-radius: 6px; background: var(--erp-table-body-fill); }
  :deep(.webview-record b) { color: var(--erp-menu-accent); } :deep(.webview-record small) { color: var(--erp-color-text-secondary); }
  :deep(.file-meta) { grid-template-columns: repeat(2, minmax(0,1fr)); }
}
@media (min-width: 680px) and (min-height: 360px) {
  .local-preview {
    box-sizing: border-box; min-height: 100vh; min-height: 100dvh; padding: 32px clamp(32px, 8vw, 160px);
    display: grid; align-items: center; justify-items: start;
    background: var(--warehouse-scene) center / cover no-repeat, #e1ebef;

    .warehouse-webview-card {
      width: min(100%, 460px); height: auto; padding: 28px; grid-template-rows: auto minmax(85px,auto) minmax(54px,auto); gap: 20px;
      border: 1px solid #ffffffe0; border-radius: 14px; background: linear-gradient(120deg, #f8fcfcee, #f3f8fae6);
      box-shadow: 0 12px 45px #1a3a4c26;
    }
    h1 { font-size: 28px; } time { font-size: 13px; background: transparent; }
    .metrics { width: 100%; } .metrics strong { font-size: 44px; } .metrics a { font-size: 14px; gap: 5px; }
    .priority { padding: 7px 12px; } .priority strong { font-size: 14px; }
  }
}
</style>
