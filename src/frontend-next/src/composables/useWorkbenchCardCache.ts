import { isAxiosError } from 'axios'
import { computed, onScopeDispose, ref, watch } from 'vue'
import { clearWorkbenchCardCache, readEntry, storageKey, type Entry } from '@/utils/wecomCardStorage'
import { useAuthStore } from '@/stores/auth'
import type { CardSnapshot } from '@/types/wecomWorkbench'
import { workbenchErrorMessage } from '@/utils/workbench'

export const cardCacheMs = 30 * 60 * 1000
type Load = (signal: AbortSignal, show: (value: CardSnapshot) => void) => Promise<CardSnapshot>

async function ownerHash(signature: string) {
  if (!window.crypto?.subtle) return ''
  const bytes = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(signature))
  return Array.from(new Uint8Array(bytes), n => n.toString(16).padStart(2, '0')).join('')
}

export function useWorkbenchCardCache(card: () => string, load: Load) {
  const auth = useAuthStore()
  const snapshot = ref<CardSnapshot | null>(null), savedAt = ref(0), error = ref(''), refreshing = ref(false)
  const retry = ref(0), checkingIdentity = ref(false)
  watch([card, () => auth.identityGeneration, () => auth.identityReady, retry], ([kind], previous, cleanup) => {
    snapshot.value = null
    savedAt.value = 0
    error.value = ''
    refreshing.value = false
    checkingIdentity.value = false
    if (!kind || !auth.identityReady || !auth.user || auth.user.employee?.status !== 'ACTIVE') return
    const controller = new AbortController()
    const { signal } = controller
    let timer: ReturnType<typeof setTimeout>
    let active = false
    let started = false
    const forced = previous.length > 0 && retry.value !== previous[3]
    const signature = auth.identitySignature
    const context = [signature, auth.user.employee.primary_department_code, auth.user.employee.in_workshop]
    let owner = ''
    function schedule() {
      clearTimeout(timer)
      timer = setTimeout(() => { if (document.visibilityState !== 'hidden') void refresh() }, Math.max(1, savedAt.value + cardCacheMs - Date.now()))
    }
    async function refresh() {
      if (active || signal.aborted) return
      if (snapshot.value && Date.now() - savedAt.value < cardCacheMs) { schedule(); return }
      active = true
      refreshing.value = true
      error.value = ''
      try {
        const value = await load(signal, partial => { if (!signal.aborted) snapshot.value = partial })
        if (signal.aborted) return
        const at = Date.now()
        snapshot.value = value
        savedAt.value = at
        if (owner) {
          try { localStorage.setItem(storageKey, JSON.stringify({ owner, card: kind, at, value } satisfies Entry)) }
          catch (cause) { if (!(cause instanceof DOMException)) throw cause }
        }
        schedule()
      } catch (cause) {
        if (signal.aborted) return
        if (isAxiosError(cause) && [401, 403, 409].includes(cause.response?.status ?? 0)) {
          snapshot.value = null
          savedAt.value = 0
          clearWorkbenchCardCache()
        }
        error.value = workbenchErrorMessage(cause, '更新工作台')
      } finally { if (!signal.aborted) refreshing.value = false; active = false }
    }
    async function start() {
      owner = await ownerHash(JSON.stringify(context))
      if (signal.aborted) return
      const entry = owner ? readEntry() : null
      if (entry && entry.owner === owner && entry.card === kind) {
        snapshot.value = entry.value
        savedAt.value = entry.at
        if (forced || Date.now() - entry.at >= cardCacheMs) clearWorkbenchCardCache()
        if (forced) savedAt.value = 0
      } else if (entry) clearWorkbenchCardCache()
      started = true
      await refresh()
    }
    async function visible() {
      if (document.visibilityState === 'hidden') { checkingIdentity.value = true; return }
      checkingIdentity.value = true
      try {
        await auth.initialize(true)
        if (!signal.aborted) {
          checkingIdentity.value = false
          error.value = ''
          if (started) await refresh()
        }
      } catch (cause) {
        if (!signal.aborted) error.value = workbenchErrorMessage(cause, '核对当前账号')
      }
    }
    document.addEventListener('visibilitychange', visible)
    void start()
    cleanup(() => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visible)
    })
  }, { immediate: true, flush: 'sync' })
  onScopeDispose(() => { snapshot.value = null })
  async function retryNow() {
    if (checkingIdentity.value) {
      try { await auth.initialize(true) }
      catch (cause) { error.value = workbenchErrorMessage(cause, '核对当前账号'); return }
    }
    retry.value++
  }
  return { snapshot: computed(() => checkingIdentity.value ? null : snapshot.value), savedAt, refreshing, error, retry: retryNow }
}

export const cardClock = (at: number) => new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hour12: false,
}).format(at)
