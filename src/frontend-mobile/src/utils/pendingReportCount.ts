import { computed, shallowRef } from 'vue'
import { fetchPendingCount } from '@/api/pendingWorkReports'
import type { useAuthStore } from '@/stores/auth'

type Counter = { generation: number; count?: number; failed?: boolean }
const latest = shallowRef<Counter>()
let reading: Counter | undefined

// 页签和打开的侧栏共用当前身份的角标，同一时刻只读取一次。
export function usePendingReportCount(auth: ReturnType<typeof useAuthStore> | null) {
  const current = computed(() => auth && latest.value?.generation === auth.generation ? latest.value : undefined)
  async function refresh(afterChange = false) {
    if (!auth?.hasPermission('workshop_reporting.view_workreport')) return
    if (!afterChange && reading && reading.generation === auth.generation) return
    const request = { generation: auth.generation }
    reading = request
    try {
      const count = await fetchPendingCount()
      if (reading === request) latest.value = { ...request, count }
    } catch {
      if (reading === request) latest.value = { ...request, failed: true }
    } finally {
      if (reading === request) reading = undefined
    }
  }
  return { current, refresh }
}
