import { ref } from 'vue';
import { httpStatus, isUncertain, readFieldErrors, requestMessage } from './request-error';

/** 新增、修改窗口的提交状态：失败原因、字段错误、版本冲突，以及结果不明时用原键原内容重放 */
export function useSubmitState() {
  const submitting = ref(false);
  const uncertain = ref(false);
  const formError = ref('');
  const fieldErrors = ref<Record<string, string>>({});
  const conflict = ref(false);
  const creationKey = ref('');

  function clearErrors() {
    formError.value = '';
    fieldErrors.value = {};
    conflict.value = false;
  }

  function reset() {
    clearErrors();
    uncertain.value = false;
    creationKey.value = crypto.randomUUID();
  }

  function fail(error: unknown, creating: boolean) {
    formError.value = requestMessage(error);
    // 新增超时保留原键和原内容，只重放该请求，不因网络错误多建一条
    uncertain.value = creating && isUncertain(error);
    if (!uncertain.value) creationKey.value = crypto.randomUUID();
    conflict.value = [409, 412].includes(httpStatus(error) ?? 0);
    fieldErrors.value = readFieldErrors(error);
  }

  return { submitting, uncertain, formError, fieldErrors, conflict, creationKey, clearErrors, reset, fail };
}
