<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { usePendingReportCount } from '@/utils/pendingReportCount'

const props = defineProps<{ section: 'issue' | 'report'; records: boolean; today?: boolean; refreshVersion?: number }>()
const emit = defineEmits<{ refreshVisible: [] }>()
const auth = props.section === 'report' ? useAuthStore() : null
const { current: pendingCount, refresh: refreshCount } = usePendingReportCount(auth)
const visibleRefresh = ref(0)
let interval: number | undefined
function refreshVisible() {
  if (document.visibilityState !== 'visible' || !auth?.hasPermission('workshop_reporting.view_workreport')) return
  visibleRefresh.value++
  emit('refreshVisible')
}
onMounted(() => {
  if (props.section !== 'report') return
  document.addEventListener('visibilitychange', refreshVisible)
  interval = window.setInterval(refreshVisible, 60_000)
})
onBeforeUnmount(() => {
  window.clearInterval(interval)
  document.removeEventListener('visibilitychange', refreshVisible)
})
watch(() => [auth?.hasPermission('workshop_reporting.view_workreport'), auth?.generation, props.refreshVersion, visibleRefresh.value], ([allowed, , version], previous) => {
  if (allowed) void refreshCount(!!previous && previous[2] !== version)
}, { immediate: true })
</script>

<template>
  <nav class="production-section-tabs" :aria-label="section === 'issue' ? '生产领料页面' : '生产报工页面'">
    <RouterLink :to="section === 'issue' ? '/production-issue' : '/production-report'" :aria-current="!records && !today ? 'page' : undefined">{{ section === 'issue' ? '生产领料' : '生产报工' }}</RouterLink>
    <RouterLink :to="section === 'issue' ? '/issue-records' : '/production-report?view=records'" :aria-current="records ? 'page' : undefined">{{ section === 'issue' ? '领料记录' : '报工记录' }}</RouterLink>
    <RouterLink v-if="auth?.hasPermission('workshop_reporting.view_workreport')" to="/production-report?view=today" :aria-current="today ? 'page' : undefined">
      今日报工记录<span v-if="pendingCount?.count" class="pending-count" :aria-label="'今天未核实 ' + pendingCount.count + ' 条'">{{ pendingCount.count }}</span><span v-else-if="pendingCount?.failed" class="count-error" aria-label="今日未核实数量读取失败">?</span>
    </RouterLink>
  </nav>
</template>

<style scoped>
.production-section-tabs { display: flex; flex-wrap: wrap; gap: 0 clamp(8px, 2.5vw, 24px); margin-bottom: 12px; border-bottom: 1px solid var(--mobile-border); }
.production-section-tabs a { display: inline-flex; align-items: center; gap: 3px; min-height: 48px; padding: 0 2px; border-bottom: 2px solid transparent; color: var(--mobile-muted); font-size: 15px; text-decoration: none; }
.pending-count { padding: 1px 5px; border-radius: 12px; background: #b83430; color: white; font-size: 11px; font-variant-numeric: tabular-nums; }
.count-error { color: var(--mobile-muted); font-size: 12px; }
.production-section-tabs a[aria-current="page"] { border-bottom-color: var(--mobile-primary); color: var(--mobile-primary); font-weight: 600; }
.production-section-tabs a:focus-visible { outline: 2px solid var(--mobile-primary); outline-offset: -2px; }
</style>
