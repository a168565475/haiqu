import { computed, nextTick, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchOperationScheme, saveOperationScheme } from '@/api/operationSchemes';
import { apiErrorMessage } from '@/utils/api-error';
import { sumWageAmounts } from '@/utils/wageMoney';
import { isBlank, newRow, parseRows, rowTotal, rowsInput, rowsProblem, savedRow } from './scheme-rows';
import type { EditorRow } from './scheme-rows';

export interface EditorTarget {
  craftId: string;
  craftName: string;
  /** 要改的方案；不填是新建 */
  name?: string;
  /** 新建时先填上的名称 */
  suggestedName?: string;
  /** 从这个方案复制一份 */
  copyFrom?: string;
  /** 管材工序不分方案、没有单价 */
  tube?: boolean;
}

/** 编辑、新建、复制方案共用的一张表，填完一次保存 */
export function useSchemeEditor(onSaved: (name: string, created: boolean) => void, names: () => string[] = () => []) {
  const visible = ref(false);
  const target = ref<EditorTarget>();
  const form = reactive({ name: '', rows: [] as EditorRow[] });
  const version = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  /** 读不出来时不能保存，免得把原来的工序当成删掉了 */
  const unreadable = ref(false);
  const saved = ref(false);
  let baseline = '';
  let latest = 0;

  const priced = computed(() => !target.value?.tube);
  const existing = computed(() => target.value?.name !== undefined || Boolean(target.value?.tube));
  const title = computed(() => {
    if (target.value?.tube) return '管理管材工序';
    if (existing.value) return `编辑方案：${target.value?.name}`;
    return target.value?.copyFrom ? `复制方案：${target.value.copyFrom}` : '新建方案';
  });
  /** 新建、复制时名称和已有的方案重了 */
  const duplicated = computed(() => !existing.value && names().includes(form.name.trim()));
  const total = computed(() => sumWageAmounts(form.rows.map(rowTotal)));
  const count = computed(() => form.rows.filter(row => !isBlank(row)).length);
  const content = () => JSON.stringify([form.name, form.rows.map(({ key: _key, ...row }) => row)]);

  async function read(current: number, { craftId, name, copyFrom, tube }: EditorTarget) {
    const source = tube ? '' : (name ?? copyFrom);
    if (source === undefined) return;
    const scheme = await fetchOperationScheme(craftId, source);
    if (current !== latest) return;
    const keep = copyFrom === undefined;
    form.rows = scheme.rows.map(row => savedRow(row, keep));
    version.value = keep ? scheme.version : '';
  }

  async function open(next: EditorTarget) {
    latest += 1;
    const current = latest;
    target.value = next;
    Object.assign(form, { name: next.name ?? next.suggestedName ?? '', rows: [] });
    version.value = '';
    error.value = '';
    unreadable.value = false;
    saved.value = false;
    visible.value = true;
    loading.value = true;
    try {
      await read(current, next);
    } catch (cause) {
      if (current !== latest) return;
      unreadable.value = true;
      error.value = apiErrorMessage(cause, { fallback: '工序没有读出来，请关掉窗口再打开。' });
    } finally {
      if (current === latest) loading.value = false;
    }
    if (current !== latest) return;
    if (!unreadable.value) form.rows.push(newRow());
    baseline = content();
  }

  async function focusRow(index: number) {
    await nextTick();
    document.querySelectorAll<HTMLInputElement>('.scheme-editor [data-testid="scheme-row-name"] input')[index]?.focus();
  }

  function addRow() {
    form.rows.push(newRow());
    return focusRow(form.rows.length - 1);
  }

  /** 插到当前行；当前行是空的就占掉它，最后总留一行空的接着填 */
  function insertRows(text: string, at = form.rows.length - 1) {
    const rows = parseRows(text);
    if (!rows.length) return 0;
    const current = form.rows[at];
    const replace = current && isBlank(current) && !current.id;
    form.rows.splice(replace ? at : at + 1, replace ? 1 : 0, ...rows);
    if (!isBlank(form.rows.at(-1)!)) form.rows.push(newRow());
    return rows.length;
  }

  function pasteRows(event: ClipboardEvent, index: number) {
    const text = event.clipboardData?.getData('text/plain') ?? '';
    // 只粘一个词时照常粘进格子里
    if (!/[\t\n]/.test(text.trim())) return;
    event.preventDefault();
    const added = insertRows(text, index);
    ElMessage.success(`已加上 ${added} 道工序，核对后保存。`);
  }

  function removeRow(index: number) {
    form.rows.splice(index, 1);
    if (!form.rows.length) form.rows.push(newRow());
  }

  async function save() {
    if (saving.value || loading.value || unreadable.value || !target.value) return;
    const name = target.value.tube ? '' : form.name.trim();
    error.value = !target.value.tube && !name ? '请先填方案名称。' : rowsProblem(form.rows, priced.value);
    if (error.value || duplicated.value) return;
    saving.value = true;
    try {
      const { craftId } = target.value;
      await saveOperationScheme({
        craft: craftId,
        name,
        version: version.value,
        rows: rowsInput(form.rows, priced.value)
      });
      saved.value = true;
      visible.value = false;
      ElMessage.success(target.value.tube ? '管材工序已保存。' : `方案“${name}”已保存。`);
      onSaved(name, !existing.value);
    } catch (cause) {
      error.value = apiErrorMessage(cause, { fallback: '没有保存成功，请核对后重试。' });
    } finally {
      saving.value = false;
    }
  }

  /** 名称重了，改去编辑原来那个；已经填了工序的先问一句 */
  async function openDuplicated() {
    const next = { ...target.value!, name: form.name.trim(), copyFrom: undefined, suggestedName: undefined };
    if (count.value) await beforeClose(() => open(next));
    else await open(next);
  }

  async function beforeClose(done: () => void) {
    if (saving.value) return;
    if (!loading.value && !unreadable.value && content() !== baseline) {
      try {
        await ElMessageBox.confirm('改动还没保存，关掉就没有了。', '确定关闭？', {
          type: 'warning',
          confirmButtonText: '关闭',
          cancelButtonText: '继续填'
        });
      } catch {
        return;
      }
    }
    done();
  }

  return {
    visible,
    target,
    form,
    loading,
    saving,
    saved,
    error,
    unreadable,
    priced,
    existing,
    duplicated,
    openDuplicated,
    title,
    total,
    count,
    open,
    addRow,
    insertRows,
    pasteRows,
    removeRow,
    save,
    beforeClose
  };
}

export type SchemeEditor = ReturnType<typeof useSchemeEditor>;
