import { reactive, ref } from 'vue'

import { outreachErrorMessage } from '@/api/outreach'
import type { OutreachPage, OutreachQuery } from '@/types/outreach'

/** 获客列表页通用状态：筛选、分页、加载和错误。 */
export function useOutreachList<T, F extends Record<string, string>>(
  fetcher: (query: OutreachQuery) => Promise<OutreachPage<T>>,
  initialFilters: F,
) {
  const rows = ref<T[]>([]) as { value: T[] }
  const total = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  const loading = ref(false)
  const errorMessage = ref('')
  const filters = reactive({ ...initialFilters })
  let requestId = 0

  async function load() {
    const current = ++requestId
    loading.value = true
    errorMessage.value = ''
    const query: OutreachQuery = { page: page.value, page_size: pageSize.value }
    for (const [key, value] of Object.entries(filters)) if (String(value).trim()) query[key] = String(value).trim()
    try {
      const result = await fetcher(query)
      if (current !== requestId) return
      rows.value = result.data
      total.value = result.meta.total
    } catch (error) {
      if (current !== requestId) return
      rows.value = []
      total.value = 0
      errorMessage.value = outreachErrorMessage(error)
    } finally {
      if (current === requestId) loading.value = false
    }
  }

  function search() {
    page.value = 1
    void load()
  }

  function reset() {
    Object.assign(filters, initialFilters)
    search()
  }

  /** 从网址带过来的筛选（工作台点进来时用）：只认已有的筛选项。 */
  function applyQuery(query: Record<string, unknown>) {
    for (const key of Object.keys(filters)) {
      const value = query[key]
      if (typeof value === 'string') (filters as Record<string, string>)[key] = value
    }
  }

  return { rows, total, page, pageSize, loading, errorMessage, filters, load, search, reset, applyQuery }
}
