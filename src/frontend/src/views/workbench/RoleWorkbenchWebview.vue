<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { getRoleCard, getRoleCardRecords } from '@/api/wecomWorkbench'
import { cardClock, useWorkbenchCardCache } from '@/composables/useWorkbenchCardCache'
import { roleCards, wecomCardHref, workbenchRole } from './wecomCardRoles'
import type { CardRecords } from '@/types/wecomWorkbench'
import type { DirectorWorkshop } from '@/types/workshopDirectorWorkbench'
import { isWeComBrowser } from '@/utils/wecom'
import { workbenchErrorMessage } from '@/utils/workbench'
import WarehouseWebview from './WarehouseWebview.vue'

const props = defineProps<{ metric?: string }>()
const auth = useAuthStore(), router = useRouter()
const kind = computed(() => workbenchRole(auth.user))
const card = computed(() => roleCards[kind.value])
const workshop = computed<DirectorWorkshop | undefined>(() => {
  const roles = auth.user?.effective_access?.roles
  for (const [code, area] of [['METAL_DIRECTOR', 'METAL'], ['SEWING_DIRECTOR', 'SEWING'], ['ASSEMBLY_DIRECTOR', 'ASSEMBLY']] as const) {
    if (roles?.some(r => r.code === code)) return area
  }
})
const { snapshot, savedAt, refreshing, error, retry } = useWorkbenchCardCache(
  () => !props.metric && kind.value !== 'warehouse' ? kind.value : '',
  signal => getRoleCard(kind.value, signal, workshop.value),
)
const visibleMetrics = computed(() => card.value.metrics.flatMap(([key, label], index) => {
  const count = snapshot.value?.counts[index]
  return count == null ? [] : [{ key, label, count }]
}))
const selected = computed(() => card.value.metrics.find(([key]) => key === props.metric))
const page = ref(1), reload = ref(0), records = ref<CardRecords | null>(null), failure = ref('')
watch([() => props.metric, kind], () => { page.value = 1 })
watch([selected, kind, () => auth.identityGeneration, () => auth.identityReady, page, reload], async (_, __, cleanup) => {
  records.value = null
  failure.value = ''
  if (!props.metric || !auth.identityReady) return
  if (!selected.value || kind.value === 'warehouse') { failure.value = '当前岗位没有这项待办。'; return }
  const controller = new AbortController()
  cleanup(() => controller.abort())
  try {
    const result = await getRoleCardRecords(kind.value, selected.value[0], page.value, controller.signal, workshop.value)
    if (!controller.signal.aborted) records.value = result
  } catch (cause) { if (!controller.signal.aborted) failure.value = workbenchErrorMessage(cause, '加载待办清单') }
}, { immediate: true })
function recordLink(key: string) {
  return wecomCardHref(router.resolve({ name: 'role-workbench-webview', params: { metric: key } }).href, isWeComBrowser())
}
</script>

<template>
  <WarehouseWebview v-if="kind === 'warehouse' && !metric" />
  <main v-else-if="metric" class="card-list">
    <RouterLink :to="{ name: 'role-workbench-webview', params: { metric: '' } }">‹ 返回工作台</RouterLink>
    <h1>{{ selected?.[1] ?? '待办清单' }}</h1>
    <p v-if="failure" role="alert">{{ failure }} <button v-if="selected" @click="reload++">重试</button></p>
    <p v-else-if="!records" role="status">正在读取明细…</p>
    <template v-else>
      <p v-if="!records.rows.length">暂无记录</p>
      <ul v-else><li v-for="(row, i) in records.rows" :key="i"><strong>{{ row.title }}</strong><span>{{ row.detail }}</span></li></ul>
      <nav v-if="page > 1 || records.hasNext"><button :disabled="page === 1" @click="page--">上一页</button><span>第 {{ page }} 页</span><button :disabled="!records.hasNext" @click="page++">下一页</button></nav>
      <a v-if="kind === 'worker' && metric === 'assignments'" href="/m/attendance/punch">去打卡报工 ›</a>
    </template>
  </main>
  <main v-else class="role-card">
    <header><h1>{{ card.title }}</h1><time v-if="savedAt" :datetime="new Date(savedAt).toISOString()">{{ cardClock(savedAt) }} 更新</time></header>
    <div v-if="visibleMetrics.length" class="metrics">
      <a v-for="{ key, label, count } in visibleMetrics" :key="key" :href="recordLink(key)">
        <strong>{{ count }}</strong><span>{{ label }}</span>
      </a>
    </div>
    <p v-else-if="snapshot">当前账号暂无可查看的岗位待办。</p>
    <p v-if="error" role="alert">{{ error }} <button @click="retry">重试</button></p>
    <p v-else-if="!snapshot || refreshing" role="status">{{ snapshot ? '正在更新…' : '正在读取待办…' }}</p>
  </main>
</template>

<style scoped>
.role-card,.card-list { box-sizing:border-box; color:#18374a; font:14px/1.45 system-ui,sans-serif; }
.role-card { height:171px; padding:12px 16px; background:linear-gradient(110deg,#f3f8fb 10%,#e0eef3 75%,#cbdfe8); }
header,.metrics,nav { display:flex; align-items:center; }
header { justify-content:space-between; }
h1 { margin:0; font-size:18px; line-height:25px; }
time,small { color:#496373; font-size:12px; }
.metrics { gap:clamp(12px,5vw,35px); margin:10px 0 3px; align-items:flex-start; }
.metrics a { display:grid; min-height:45px; gap:1px; color:inherit; text-decoration:none; }
.metrics strong { font-size:28px; line-height:34px; font-variant-numeric:tabular-nums; }
.metrics span { font-size:13px; }
p { margin:8px 0 0; }
button,.card-list a { color:#225f82; }
button { font:inherit; background:none; border:0; text-decoration:underline; cursor:pointer; }
.card-list { max-width:720px; margin:auto; padding:12px 16px; overflow-wrap:anywhere; }
.card-list a,.card-list nav button { display:inline-flex; align-items:center; min-height:44px; }
.card-list ul { list-style:none; margin:12px 0; padding:0; }
.card-list li { display:grid; gap:3px; padding:10px 0; border-bottom:1px solid #dde7ed; }
.card-list li span { color:#496373; }.card-list nav { gap:16px; }
</style>
