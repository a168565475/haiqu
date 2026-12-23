import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/materialCatalog';
import { useAuthStore } from '@/stores/auth';
import type {
  MaterialScope,
  PublicMaterialFields,
  PublicMaterialRecord,
  PublicMaterialRecordInput,
  PublicMaterialResource,
  PublicTubeOptions
} from '@/types/materialCatalog';
import type { ReferenceStatus } from '@/types/referenceData';
import { askReason } from '../shared/ask-reason';

export interface OptionPlace {
  categoryKey: string;
  templateKey: string;
  scope: MaterialScope;
  fieldKey: string;
}

const error = api.materialCatalogError;
const emptyForm = () => ({ value: '', shape: '', diameter: '', sort_order: 0, description: '' });

export const isSpecificationSource = (row: PublicMaterialRecord) =>
  'source_kind' in row && row.source_kind === 'SPECIFICATION';
export const recordEditable = (row: PublicMaterialRecord) =>
  !isSpecificationSource(row) && (!('editable' in row) || row.editable !== false);

/** 原料属性的公共选项：普通属性一列值，管材是“形状 + 规格”的对应关系 */
export function usePublicOptions(props: OptionPlace) {
  const auth = useAuthStore();
  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
  const canView = computed(() => can('material_catalog.view_materialcatalog'));
  const canMaintain = computed(
    () =>
      can('material_catalog.change_materialcatalog') || (canView.value && can('products.add_rawmaterialinformation'))
  );
  const canChangeStatus = computed(() => can('material_catalog.change_materialcatalog'));

  const metadata = ref<PublicMaterialFields>({ categories: [], spray_fields: [] });
  const metadataLoading = ref(false);
  const metadataError = ref('');
  /** 当前正在维护的属性；窗口开着时不跟着外面切换 */
  const place = ref<OptionPlace>({ ...props });
  const records = ref<PublicMaterialRecord[]>([]);
  const loading = ref(false);
  const loadError = ref('');
  const keyword = ref('');
  const statusFilter = ref<ReferenceStatus | ''>('');
  const page = ref(1);
  const pageSize = ref(50);
  const total = ref(0);
  const dialogVisible = ref(false);
  const editing = ref<PublicMaterialRecord>();
  const saving = ref(false);
  const opening = ref(false);
  const statusBusy = ref(false);
  const saveError = ref('');
  const tubeOptions = ref<PublicTubeOptions>({ shapes: [], diameters: [] });
  const form = reactive(emptyForm());
  let currentEtag = '';
  let requestId = 0;
  let mounted = true;

  const field = computed(() => {
    const { categoryKey, templateKey, scope, fieldKey } = place.value;
    const template = metadata.value.categories
      .find(item => item.key === categoryKey)
      ?.templates.find(item => item.key === templateKey);
    const sprayFields = template?.supports_spray ? metadata.value.spray_fields : [];
    return (scope === 'SPRAY' ? sprayFields : (template?.fields ?? [])).find(item => item.key === fieldKey);
  });
  const resource = computed<PublicMaterialResource | undefined>(() => {
    const source = field.value?.source;
    return source === 'material-attribute-values' || source === 'tube-shape-dimensions' ? source : undefined;
  });
  const isDimension = computed(() => resource.value === 'tube-shape-dimensions');
  const isAggregatedWeight = computed(() => {
    const { categoryKey, templateKey, scope, fieldKey } = place.value;
    return [categoryKey, templateKey, scope, fieldKey].join(':') === 'AUXILIARY:COTTON:BASE:gram_weight';
  });
  const busy = computed(() => saving.value || opening.value || statusBusy.value);
  const locked = computed(() => busy.value || dialogVisible.value);

  function canClose(): boolean {
    if (busy.value) ElMessage.warning('原料属性操作进行中，请稍候。');
    else if (dialogVisible.value) ElMessage.warning('请先保存或取消当前原料属性编辑。');
    return !locked.value;
  }

  function placeQuery() {
    const { categoryKey, templateKey, scope, fieldKey } = place.value;
    return { category_key: categoryKey, template_key: templateKey, scope, field_key: fieldKey };
  }

  async function loadRecords() {
    requestId += 1;
    const current = requestId;
    const requested = resource.value;
    records.value = [];
    total.value = 0;
    loadError.value = '';
    loading.value = Boolean(requested && canView.value);
    if (!requested || !canView.value) return;
    try {
      const response = await api.fetchPublicMaterialRecords(requested, {
        q: keyword.value.trim() || undefined,
        status: statusFilter.value || undefined,
        page: page.value,
        page_size: pageSize.value,
        ...(isDimension.value ? {} : placeQuery())
      });
      if (current !== requestId) return;
      records.value = response.data;
      total.value = response.meta.total;
    } catch (cause) {
      if (current === requestId) loadError.value = error(cause);
    } finally {
      if (current === requestId) loading.value = false;
    }
  }

  async function applyParentSelection() {
    if (!metadata.value.categories.length || !canClose()) return;
    place.value = { ...props };
    keyword.value = '';
    statusFilter.value = '';
    page.value = 1;
    await loadRecords();
  }

  async function loadMetadata() {
    if (metadataLoading.value || !canClose()) return;
    metadataLoading.value = true;
    metadataError.value = '';
    try {
      const response = await api.fetchPublicMaterialFields();
      if (!mounted) return;
      metadata.value = response;
      await applyParentSelection();
    } catch (cause) {
      metadataError.value = error(cause);
    } finally {
      metadataLoading.value = false;
    }
  }

  async function search() {
    if (!canClose()) return;
    page.value = 1;
    await loadRecords();
  }

  function resetFilters() {
    keyword.value = '';
    statusFilter.value = '';
    return search();
  }

  function changePage(value: number) {
    page.value = value;
    return loadRecords();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    page.value = 1;
    return loadRecords();
  }

  async function open(prepare: () => Promise<boolean>) {
    opening.value = true;
    saveError.value = '';
    try {
      if ((await prepare()) && mounted) dialogVisible.value = true;
    } catch (cause) {
      ElMessage.error(error(cause));
    } finally {
      opening.value = false;
    }
  }

  async function openCreate() {
    if (!resource.value || !canMaintain.value || !canClose()) return;
    editing.value = undefined;
    currentEtag = '';
    Object.assign(form, emptyForm());
    await open(async () => {
      if (isDimension.value) tubeOptions.value = await api.fetchPublicTubeOptions();
      return true;
    });
  }

  async function openEdit(row: PublicMaterialRecord) {
    const requested = resource.value;
    if (!requested || !recordEditable(row) || !canMaintain.value || !canClose()) return;
    await open(async () => {
      const { data, etag } = await api.fetchPublicMaterialRecord(requested, row.id);
      if (!etag) {
        ElMessage.error('未取得配置版本，请刷新后重试。');
        return false;
      }
      editing.value = data;
      currentEtag = etag;
      Object.assign(form, {
        value: 'value' in data ? data.value : '',
        shape: 'shape' in data ? data.shape : '',
        diameter: 'diameter' in data ? data.diameter : '',
        sort_order: data.sort_order,
        description: data.description
      });
      return true;
    });
  }

  function validate() {
    if (isDimension.value && (!form.shape || !form.diameter)) return '请选择形状和规格。';
    if (!isDimension.value && !form.value.trim()) return `请填写${field.value?.label || '属性值'}。`;
    return Number.isInteger(form.sort_order) && form.sort_order >= 0 ? '' : '排序须为零或正整数。';
  }

  async function submit(target: PublicMaterialResource) {
    const common = { sort_order: form.sort_order, description: form.description.trim() };
    const value = form.value.trim();
    if (editing.value) {
      const patch = isDimension.value ? common : { ...common, value };
      await api.updatePublicMaterialRecord(target, editing.value.id, patch, currentEtag);
      return;
    }
    const payload: PublicMaterialRecordInput = isDimension.value
      ? { ...common, shape: form.shape, diameter: form.diameter }
      : { ...common, ...placeQuery(), value };
    await api.createPublicMaterialRecord(target, payload);
  }

  async function save() {
    if (!resource.value || !canMaintain.value || saving.value) return;
    saveError.value = validate();
    if (saveError.value) return;
    saving.value = true;
    try {
      await submit(resource.value);
      dialogVisible.value = false;
      ElMessage.success('公共配置已保存。');
      await loadRecords();
    } catch (cause) {
      saveError.value = [412, 428].includes(api.materialCatalogErrorStatus(cause) ?? 0)
        ? '配置版本已变化，本次输入已保留。请取消后重新编辑，核对最新配置再保存。'
        : error(cause);
    } finally {
      saving.value = false;
    }
  }

  async function submitStatus(target: PublicMaterialResource, row: PublicMaterialRecord) {
    const deactivating = row.status === 'ACTIVE';
    const label = deactivating ? '停用' : '启用';
    const { etag } = await api.fetchPublicMaterialRecord(target, row.id);
    if (!etag) {
      ElMessage.error('未取得配置版本，请刷新后重试。');
      return;
    }
    const reason = await askReason({
      message: `请输入${label}原因`,
      title: `${label}${field.value?.label || '公共配置'}`,
      confirmText: `确认${label}`
    });
    if (!reason) return;
    await api.changePublicMaterialRecordStatus(target, row.id, deactivating ? 'deactivate' : 'activate', etag, reason);
    ElMessage.success(`${label}成功。`);
    await loadRecords();
  }

  async function changeStatus(row: PublicMaterialRecord) {
    if (!resource.value || !recordEditable(row) || !canChangeStatus.value || !canClose()) return;
    statusBusy.value = true;
    try {
      await submitStatus(resource.value, row);
    } catch (cause) {
      ElMessage.error(error(cause));
    } finally {
      statusBusy.value = false;
    }
  }

  watch(() => [props.categoryKey, props.templateKey, props.scope, props.fieldKey], applyParentSelection);
  onMounted(loadMetadata);
  onBeforeUnmount(() => {
    mounted = false;
    requestId += 1;
  });

  return {
    canView,
    canMaintain,
    canChangeStatus,
    metadataLoading,
    metadataError,
    field,
    resource,
    isDimension,
    isAggregatedWeight,
    records,
    loading,
    loadError,
    keyword,
    statusFilter,
    page,
    pageSize,
    total,
    dialogVisible,
    editing,
    saving,
    opening,
    locked,
    saveError,
    tubeOptions,
    form,
    canClose,
    loadMetadata,
    loadRecords,
    search,
    resetFilters,
    changePage,
    changePageSize,
    openCreate,
    openEdit,
    save,
    changeStatus
  };
}

export type PublicOptions = ReturnType<typeof usePublicOptions>;
