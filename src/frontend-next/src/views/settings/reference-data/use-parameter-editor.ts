import { reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { SystemParameter } from '@/types/referenceData';
import { useReferenceOptionsStore } from '@/stores/referenceOptions';
import type { ReferenceData } from './use-reference-data';
import { errorStatus, writeErrorText } from './write-error';

/** 业务参数编辑，以及把所有待发布变更发布成新版本 */
export function useParameterEditor(data: ReferenceData) {
  const optionsStore = useReferenceOptionsStore();
  const parameterDialogVisible = ref(false);
  const parameterSaving = ref(false);
  const parameterError = ref('');
  const parameterEditor = ref<SystemParameter | null>(null);
  const parameterForm = reactive({ stringValue: '', numberValue: null as number | null, booleanValue: false });
  let parameterEtag = '';

  async function openParameterEditor(row: SystemParameter) {
    try {
      const response = await api.fetchSystemParameter(row.id);
      const value = response.data.draft_value ?? response.data.default_value ?? null;
      parameterEditor.value = response.data;
      parameterEtag = response.etag;
      parameterForm.stringValue = value === null ? '' : String(value);
      parameterForm.numberValue = value === null ? null : Number(value);
      parameterForm.booleanValue = Boolean(value);
      parameterError.value = '';
      parameterDialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '业务参数加载失败' }));
    }
  }

  function parameterValue(parameter: SystemParameter) {
    if (parameter.value_type === 'INTEGER') return parameterForm.numberValue;
    if (parameter.value_type === 'BOOLEAN') return parameterForm.booleanValue;
    return parameterForm.stringValue.trim() || null;
  }

  async function saveParameter() {
    const parameter = parameterEditor.value;
    if (!parameter) return;
    parameterSaving.value = true;
    parameterError.value = '';
    try {
      await api.updateSystemParameter(parameter.id, parameterValue(parameter), parameterEtag);
      parameterDialogVisible.value = false;
      ElMessage.success('业务参数已保存为待发布变更');
      await data.loadPage();
    } catch (error) {
      const fallback = errorStatus(error) === 400 ? '参数值不符合风险校验规则，请检查后重试。' : '业务参数保存失败';
      parameterError.value = await writeErrorText(error, fallback, data.loadPage);
    } finally {
      parameterSaving.value = false;
    }
  }

  const publishDialogVisible = ref(false);
  const publishSaving = ref(false);
  const publishError = ref('');
  const publishNotes = ref('');
  let releaseEtag = '';

  async function openPublishDialog() {
    if (!data.latestRelease.value) {
      ElMessage.warning('尚未找到可发布的配置基线');
      return;
    }
    try {
      releaseEtag = (await api.fetchConfigRelease(data.latestRelease.value.id)).etag;
      publishNotes.value = '';
      publishError.value = '';
      publishDialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '发布基线加载失败' }));
    }
  }

  async function publishFailed(error: unknown) {
    if (errorStatus(error) !== 412) return writeErrorText(error, '配置发布失败', data.loadPage);
    await ElMessageBox.alert('其他管理员已发布了更新版本，请刷新页面核对差异后重新操作。', '并发发布冲突', {
      type: 'warning',
      confirmButtonText: '刷新配置'
    });
    await data.loadPage();
    return '';
  }

  async function confirmPublish() {
    if (!publishNotes.value.trim()) {
      publishError.value = '请填写发布说明';
      return;
    }
    publishSaving.value = true;
    publishError.value = '';
    try {
      await api.publishReferenceData(publishNotes.value.trim(), releaseEtag);
      optionsStore.invalidate();
      publishDialogVisible.value = false;
      ElMessage.success('配置发布成功，业务选项版本已更新');
      await data.loadPage();
    } catch (error) {
      publishError.value = await publishFailed(error);
    } finally {
      publishSaving.value = false;
    }
  }

  return {
    parameterDialogVisible,
    parameterSaving,
    parameterError,
    parameterEditor,
    parameterForm,
    openParameterEditor,
    saveParameter,
    publishDialogVisible,
    publishSaving,
    publishError,
    publishNotes,
    openPublishDialog,
    confirmPublish
  };
}

export type ParameterEditor = ReturnType<typeof useParameterEditor>;
