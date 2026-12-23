import { computed, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { CodedMasterData, MasterDataInput, MasterDataRecord } from '@/types/referenceData';
import { fieldsOf } from './master-fields';
import type { MasterField } from './master-fields';
import type { MasterList } from './use-master-list';

type Lookup = 'countries' | 'currencies';

const lookupPermission: Record<Lookup, string> = {
  countries: 'reference_data.view_country',
  currencies: 'reference_data.view_currency'
};

/** 新增、编辑资料；汇率只能追加更正，不能改原记录 */
export function useMasterEditor(list: MasterList) {
  const { selectedKey, selectedCategory, isExchangeRate, can } = list;
  const dialogVisible = ref(false);
  const saving = ref(false);
  const saveError = ref('');
  const editingId = ref('');
  const correctionMode = ref(false);
  const formData = ref<Record<string, unknown>>({});
  const choices = reactive<Record<Lookup, CodedMasterData[]>>({ countries: [], currencies: [] });
  let currentEtag = '';

  const formFields = computed(() => fieldsOf(selectedKey.value, correctionMode.value));
  const dialogTitle = computed(() => {
    if (correctionMode.value) return '追加汇率更正';
    return `${editingId.value ? '编辑' : '新增'}${selectedCategory.value.label}`;
  });

  function prepareForm(id: string, etag: string) {
    editingId.value = id;
    currentEtag = etag;
    correctionMode.value = Boolean(id) && isExchangeRate.value;
    saveError.value = '';
    formData.value = {
      sort_order: 0,
      decimal_places: selectedKey.value === 'currency' ? 2 : 0,
      effective_date: new Date().toISOString().slice(0, 10)
    };
  }

  async function loadLookup(resource: Lookup, query = '') {
    if (!can(lookupPermission[resource])) return;
    const response = await api.fetchMasterDataList<CodedMasterData>(resource, {
      page_size: 100,
      q: query || undefined,
      status: 'ACTIVE'
    });
    choices[resource] = response.data;
  }

  /** 汇率要选币种，港口要选国家；港口编辑时先查出当前国家 */
  async function prepareLookup(countryCode = '') {
    if (isExchangeRate.value) await loadLookup('currencies');
    if (selectedKey.value === 'port') await loadLookup('countries', countryCode);
  }

  function fieldOptions(field: MasterField) {
    if (field.options || !field.lookup) return field.options ?? [];
    return choices[field.lookup].map(item => ({
      value: item.id,
      label: `${item.code} · ${item.chinese_name || item.english_name}`
    }));
  }

  async function openCreate() {
    if (!list.canAddSelected.value) return;
    if (isExchangeRate.value && !can(lookupPermission.currencies)) {
      ElMessage.warning('新增汇率前需要币种查看权限');
      return;
    }
    if (selectedKey.value === 'port' && !can(lookupPermission.countries)) {
      ElMessage.warning('新增港口前需要国家 / 地区查看权限');
      return;
    }
    prepareForm('', '');
    try {
      await prepareLookup();
      dialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '关联基础资料加载失败' }));
    }
  }

  async function openEdit(row: MasterDataRecord) {
    if (!list.canChangeSelected.value) return;
    try {
      const response = await api.fetchMasterDataRecord(selectedCategory.value.resource, row.id);
      const data = response.data as unknown as Record<string, unknown>;
      prepareForm(row.id, response.etag);
      await prepareLookup(String(data.country_code ?? ''));
      formFields.value.forEach(field => {
        if (data[field.key] !== undefined) formData.value[field.key] = data[field.key];
      });
      dialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '记录详情加载失败' }));
    }
  }

  function normalizePayload(): MasterDataInput {
    return Object.fromEntries(
      formFields.value.map(({ key }) => {
        const value = formData.value[key];
        const isCode = ['code', 'alpha3_code'].includes(key) && typeof value === 'string';
        return [key, isCode ? value.trim().toUpperCase() : (value ?? '')];
      })
    );
  }

  /** 返回成功提示 */
  async function submit(payload: MasterDataInput) {
    const { resource } = selectedCategory.value;
    if (correctionMode.value) {
      await api.correctExchangeRate(editingId.value, payload, currentEtag);
      return '汇率更正已追加，原记录已保留并停用';
    }
    if (editingId.value) {
      await api.updateMasterDataRecord(resource, editingId.value, payload, currentEtag);
      return '基础资料已更新';
    }
    await api.createMasterDataRecord(resource, payload);
    return isExchangeRate.value ? '汇率记录已新增' : '基础资料已新增';
  }

  async function handleSaveFailure(error: unknown) {
    const status = isAxiosError(error) ? error.response?.status : undefined;
    if (status === 412) {
      dialogVisible.value = false;
      await ElMessageBox.alert('该记录已被其他用户更新，请重新加载后再编辑。', '并发编辑冲突', { type: 'warning' });
      await list.loadRecords();
      return;
    }
    saveError.value =
      status === 428
        ? '缺少记录版本，请关闭窗口后重新编辑'
        : apiErrorMessage(error, { fallback: '保存失败，请检查填写内容' });
  }

  async function saveRecord() {
    if (saving.value) return;
    const payload = normalizePayload();
    if (isExchangeRate.value && payload.base_currency && payload.base_currency === payload.quote_currency) {
      saveError.value = '基础币种和目标币种不能相同';
      return;
    }
    saving.value = true;
    saveError.value = '';
    try {
      const message = await submit(payload);
      ElMessage.success(message);
      dialogVisible.value = false;
      await list.reload();
    } catch (error) {
      await handleSaveFailure(error);
    } finally {
      saving.value = false;
    }
  }

  return {
    dialogVisible,
    dialogTitle,
    saving,
    saveError,
    editingId,
    correctionMode,
    formData,
    formFields,
    fieldOptions,
    loadLookup,
    openCreate,
    openEdit,
    saveRecord
  };
}

export type MasterEditor = ReturnType<typeof useMasterEditor>;
