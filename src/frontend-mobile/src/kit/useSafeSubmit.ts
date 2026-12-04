import { isAxiosError } from 'axios'
import { ref } from 'vue'
import { errorMessage } from '@/utils/errors'
import { createRequestId } from '@/utils/requestId'

export function isDefinitiveHttpFailure(error: unknown): boolean {
  if (!isAxiosError(error)) return false
  const status = error.response?.status
  return Boolean(status && status >= 400 && status < 500 && status !== 408 && status !== 429)
}

export function useSafeSubmit(fallbackMessage = '提交失败，请核对后重试') {
  const submitting = ref(false)
  const submitError = ref('')
  const uncertain = ref(false)
  const conflict = ref(false)
  let currentRequestId: string | null = null

  function requestId() {
    if (!currentRequestId) currentRequestId = createRequestId()
    return currentRequestId
  }

  function resetAttempt() {
    currentRequestId = null
    uncertain.value = false
    conflict.value = false
    submitError.value = ''
  }

  async function execute<R>(runner: (clientRequestId: string) => Promise<R>): Promise<R | undefined> {
    if (submitting.value) return undefined
    const id = requestId()
    submitting.value = true
    submitError.value = ''
    conflict.value = false
    try {
      const result = await runner(id)
      resetAttempt()
      return result
    } catch (error) {
      const status = isAxiosError(error) ? error.response?.status : undefined
      if (status === 409 || status === 412) {
        conflict.value = true
        currentRequestId = null
        uncertain.value = false
      } else if (isDefinitiveHttpFailure(error)) {
        currentRequestId = null
        uncertain.value = false
      } else {
        // 网络中断、超时或 502 时保留同一 client_request_id，重试不会重复扣减。
        uncertain.value = true
      }
      submitError.value = errorMessage(error, fallbackMessage)
      return undefined
    } finally {
      submitting.value = false
    }
  }

  return {
    submitting,
    submitError,
    uncertain,
    conflict,
    requestId,
    resetAttempt,
    execute,
  }
}
