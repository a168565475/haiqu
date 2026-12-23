import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchTubeFormula, fetchTubeFormulas, updateTubeFormula } from '@/api/tubeFormulas';
import type { TubeCalculationFormula, TubeFormulaGroup } from '@/types/tubeFormulas';
import { fieldErrorMessage, responseStatus } from '@/views/products/shared/field-error';

export const formulaGroups: Array<{ key: TubeFormulaGroup; label: string; variables: string }> = [
  { key: 'ROUND', label: '圆管', variables: '直径、壁厚、管材长度' },
  { key: 'RECTANGULAR', label: '方管 / 矩形管', variables: '截面长、截面宽、壁厚、管材长度' },
  { key: 'OVAL', label: '椭圆管 / 扁圆管', variables: '截面长、截面宽、壁厚、管材长度' }
];

/** 三组管材的面积和重量公式 */
export function useTubeFormulas(props: { canEdit: boolean }) {
  const records = ref<TubeCalculationFormula[]>([]);
  const loading = ref(false);
  const loadError = ref('');
  const openingId = ref('');
  const editing = ref<TubeCalculationFormula>();
  const dialogVisible = ref(false);
  const saving = ref(false);
  const saveError = ref('');
  const form = reactive({ area_expression: '', weight_expression: '' });
  const editingGroup = computed(() => formulaGroups.find(group => group.key === editing.value?.group_key));
  let etag = '';

  function canClose(): boolean {
    if (saving.value || openingId.value) {
      ElMessage.warning('公式操作进行中，请稍候。');
      return false;
    }
    if (dialogVisible.value) {
      ElMessage.warning('请先保存或取消当前公式编辑。');
      return false;
    }
    return true;
  }

  async function loadRecords() {
    loading.value = true;
    loadError.value = '';
    try {
      const response = await fetchTubeFormulas();
      const groups = formulaGroups.map(group => response.filter(row => row.group_key === group.key));
      const complete = groups.every(rows => rows.length === 1);
      // 缺一组时不能拿默认公式顶上，否则会按错的公式算料
      records.value = complete ? groups.flat() : [];
      if (!complete) loadError.value = '管材公式配置不完整，请联系管理员检查三组公式配置。';
    } catch (error) {
      records.value = [];
      loadError.value = fieldErrorMessage(error, '计算公式加载失败，请重试。');
    } finally {
      loading.value = false;
    }
  }

  async function openEdit(row: TubeCalculationFormula) {
    if (!props.canEdit || openingId.value || saving.value) return;
    openingId.value = row.id;
    saveError.value = '';
    try {
      const response = await fetchTubeFormula(row.id);
      if (!response.etag) {
        ElMessage.error('未取得公式版本，请刷新后重试。');
        return;
      }
      editing.value = response.data;
      etag = response.etag;
      form.area_expression = response.data.area_expression;
      form.weight_expression = response.data.weight_expression;
      dialogVisible.value = true;
    } catch (error) {
      ElMessage.error(fieldErrorMessage(error, '公式详情加载失败，请重试。'));
    } finally {
      openingId.value = '';
    }
  }

  async function save() {
    if (!props.canEdit || !editing.value || saving.value) return;
    const area = form.area_expression.trim();
    const weight = form.weight_expression.trim();
    saveError.value = area && weight ? '' : '喷塑面积公式和重量公式都不能为空。';
    if (saveError.value) return;
    saving.value = true;
    try {
      const response = await updateTubeFormula(
        editing.value.id,
        { area_expression: area, weight_expression: weight },
        etag
      );
      records.value = records.value.map(row => (row.id === response.data.id ? response.data : row));
      dialogVisible.value = false;
      ElMessage.success('公式已保存，后续新计算使用新公式。');
    } catch (error) {
      saveError.value =
        responseStatus(error) === 412
          ? '公式已被其他人修改。本次输入已保留，请取消后重新编辑以获取最新版本。'
          : fieldErrorMessage(error, '公式保存失败，请检查后重试。');
    } finally {
      saving.value = false;
    }
  }

  onMounted(loadRecords);

  return {
    records,
    loading,
    loadError,
    openingId,
    dialogVisible,
    saving,
    saveError,
    form,
    editingGroup,
    canClose,
    loadRecords,
    openEdit,
    save
  };
}
