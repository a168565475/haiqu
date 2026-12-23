import { computed, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { fetchInquiryHandlingSettings, saveInquiryHandlingSettings } from '@/api/inquiryHandlingSettings';
import type { InquiryHandlingSettings } from '@/api/inquiryHandlingSettings';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import { checkSettings, toPeriods, toWorkTimes } from './work-calendar';
import type { WorkTimes } from './work-calendar';

function errorText(value: unknown) {
  if (value instanceof AxiosError) {
    if (value.response?.status === 412) return '规则已被其他人修改，请重新加载后再保存。';
    if (value.response?.status === 403) return '当前账号没有查看或修改询盘时限规则的权限。';
    const data = value.response?.data;
    return data?.error?.message || data?.detail || '操作失败，请检查输入或稍后重试。';
  }
  return value instanceof Error ? value.message : '操作失败，请稍后重试。';
}

export function useHandlingSettings() {
  const auth = useAuthStore();
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const etag = ref('');
  const settings = ref<InquiryHandlingSettings | null>(null);
  const times = reactive<WorkTimes>({ morningStart: '', morningEnd: '', afternoonStart: '', afternoonEnd: '' });
  const savedSnapshot = ref('');
  const canEdit = computed(() => auth.hasPermission('workflow.manage_sla_policy'));
  const formSnapshot = () => JSON.stringify({ settings: settings.value, times });
  const dirty = computed(() => Boolean(settings.value) && formSnapshot() !== savedSnapshot.value);
  useUnsavedChanges(() => dirty.value || saving.value);

  async function load() {
    loading.value = true;
    error.value = '';
    try {
      const result = await fetchInquiryHandlingSettings();
      const { periods } = result.data.work_calendar;
      if (!periods[0] || !periods[1]) throw new Error('工作日历不完整，请联系管理员。');
      settings.value = result.data;
      etag.value = result.etag;
      Object.assign(times, toWorkTimes(periods));
      savedSnapshot.value = formSnapshot();
    } catch (value) {
      settings.value = null;
      error.value = errorText(value);
    } finally {
      loading.value = false;
    }
  }

  async function save() {
    if (!settings.value || !canEdit.value || saving.value) return;
    const periods = toPeriods(times);
    error.value = checkSettings(settings.value, periods);
    if (error.value) return;
    saving.value = true;
    try {
      const payload = { ...settings.value, work_calendar: { ...settings.value.work_calendar, periods } };
      const result = await saveInquiryHandlingSettings(payload, etag.value);
      settings.value = result.data;
      etag.value = result.etag;
      savedSnapshot.value = formSnapshot();
      ElMessage.success('规则已保存，之后新开始的环节使用新规则。');
    } catch (value) {
      error.value = errorText(value);
    } finally {
      saving.value = false;
    }
  }

  async function canClose(): Promise<boolean> {
    if (saving.value) {
      ElMessage.warning('询盘时限规则正在保存，请稍候再关闭。');
      return false;
    }
    if (!dirty.value) return true;
    try {
      await ElMessageBox.confirm('询盘时限规则有未保存的修改，关闭后将丢弃这些修改。', '确认关闭', {
        type: 'warning',
        confirmButtonText: '放弃修改',
        cancelButtonText: '继续编辑'
      });
      return true;
    } catch (value) {
      if (value === 'cancel' || value === 'close') return false;
      throw value;
    }
  }

  return { loading, saving, error, settings, times, canEdit, load, save, canClose };
}
