import { isAxiosError, isCancel } from 'axios'
import { getCurrentInstance, onBeforeUnmount, ref, type Ref } from 'vue'
import { errorMessage } from '@/utils/errors'

export interface PaginatedMeta {
  page: number
  page_size?: number
  total: number
  total_pages: number
}

export interface PaginatedResult<T> {
  data: T[]
  meta: PaginatedMeta
}

export interface MobileListQuery {
  page: number
  page_size: number
  search?: string
}

export interface UseMobileListOptions<T> {
  pageSize?: number
  fallbackError?: string
  temporaryErrorText?: string
  fetcher: (query: MobileListQuery, signal: AbortSignal) => Promise<PaginatedResult<T>>
}

export function isTemporaryUpstreamError(error: unknown): boolean {
  if (!isAxiosError(error)) return false
  const status = error.response?.status
  return status === 502 || status === 503 || status === 504 || error.code === 'ECONNABORTED' || !error.response
}

export function useMobileList<T>(options: UseMobileListOptions<T>) {
  const pageSize = options.pageSize ?? 12
  const items = ref<T[]>([]) as Ref<T[]>
  const keyword = ref('')
  const searchedKeyword = ref('')
  const page = ref(1)
  const total = ref(0)
  const loading = ref(false)
  const refreshing = ref(false)
  const finished = ref(false)
  const error = ref('')
  const isTemporaryError = ref(false)
  let controller: AbortController | undefined

  async function load(reset = false) {
    if (!reset && (finished.value || controller)) return
    if (reset) {
      controller?.abort()
      page.value = 1
      items.value = []
      finished.value = false
      searchedKeyword.value = keyword.value.trim()
    }
    const current = new AbortController()
    controller = current
    loading.value = true
    error.value = ''
    isTemporaryError.value = false
    try {
      const response = await options.fetcher(
        {
          page: page.value,
          page_size: pageSize,
          search: searchedKeyword.value || undefined,
        },
        current.signal,
      )
      if (controller !== current || current.signal.aborted) return
      items.value.push(...response.data)
      total.value = response.meta.total
      finished.value = response.meta.page >= response.meta.total_pages || response.data.length === 0
      page.value += 1
    } catch (cause) {
      if (controller !== current || current.signal.aborted || isCancel(cause)) return
      const temporary = isTemporaryUpstreamError(cause)
      isTemporaryError.value = temporary
      error.value = temporary
        ? (options.temporaryErrorText ?? '资料暂时无法读取，请稍后重试')
        : errorMessage(cause, options.fallbackError ?? '列表读取失败，请重试')
    } finally {
      if (controller === current) {
        controller = undefined
        loading.value = false
        refreshing.value = false
      }
    }
  }

  function search() {
    return load(true)
  }

  function clearSearch() {
    keyword.value = ''
    return load(true)
  }

  function abort() {
    controller?.abort()
    controller = undefined
  }

  if (getCurrentInstance()) onBeforeUnmount(abort)

  return {
    items,
    keyword,
    searchedKeyword,
    page,
    total,
    loading,
    refreshing,
    finished,
    error,
    isTemporaryError,
    load,
    search,
    clearSearch,
    abort,
  }
}
