import { computed, nextTick, provide, ref, useTemplateRef, type InjectionKey, type Ref } from 'vue'

export const activeReceiptTip: InjectionKey<Ref<string>> = Symbol('activeReceiptTip')

// 套数仅用于填写本次明细。超出额度时保留实算数量，交由员工按实物修正。
export function useReceiptSets<T extends { bom_line_id: string; usage: string }>(
  lines: Readonly<Ref<T[]>>,
  available: (row: T) => boolean,
  read: (row: T) => string | number | undefined,
  write: (row: T, value: string) => void,
) {
  const fields = receiptSetFields(lines, available, read, write)
  return { ...fields, ...useReceiptFocus() }
}

// 每个排产产品单独计算套数，多个颜色共用同一个表格和焦点。
export function receiptSetFields<T extends { bom_line_id: string; usage: string }>(
  lines: Readonly<Ref<T[]>>,
  available: (row: T) => boolean,
  read: (row: T) => string | number | undefined,
  write: (row: T, value: string) => void,
) {
  const setCount = ref('')
  const setError = computed(() => setCount.value && !(/^\d{1,10}$/.test(setCount.value)
    && Number(setCount.value) > 0 && Number(setCount.value) <= 2147483647)
    ? '请输入 1 至 2147483647 的整数' : '')
  const fillable = computed(() => lines.value.filter(row => available(row)
    && /^\d+(?:\.0+)?$/.test(row.usage) && Number(row.usage) > 0))
  const canFillSets = computed(() => fillable.value.length > 0)
  function quantity(row: T, count: string) {
    return String(BigInt(row.usage.split('.')[0]!) * BigInt(count))
  }
  function changeSets(value: string) {
    const previous = setError.value ? '' : setCount.value
    setCount.value = value.trim()
    if (previous === setCount.value) return
    for (const row of fillable.value) {
      if (setCount.value && !setError.value) write(row, quantity(row, setCount.value))
      else if (previous && String(read(row)) === quantity(row, previous)) write(row, '')
    }
  }
  function fillAddedRows(previousIds: Set<string>) {
    if (!setCount.value || setError.value) return
    for (const row of fillable.value) {
      if (!previousIds.has(row.bom_line_id)) write(row, quantity(row, setCount.value))
    }
  }
  return { setCount, setError, canFillSets, changeSets, fillAddedRows }
}

export function useReceiptFocus() {
  // 鼠标与键盘停在不同行时，只提示最近操作的输入框。
  provide(activeReceiptTip, ref(''))
  const workspace = useTemplateRef<HTMLElement>('workspace')
  async function focusEntry() {
    await nextTick()
    const root = workspace.value
    if (!root?.isConnected) return
    const inputs = Array.from(root.querySelectorAll<HTMLInputElement>('.d1-lines tbody input:enabled:not([type="checkbox"])'))
    const sets = root.querySelector<HTMLInputElement>('.d1-set-input input:enabled')
    // 首次填单先输套数。中途增选时回到明细，避免把已核对的行重新带一遍。
    const next = sets && !sets.value && !inputs.some(input => input.value)
      ? sets : inputs.find(input => !input.value) || inputs[0]
    next?.focus()
    // 浏览器只保证光标可见。窄屏还要露出套数框右侧的单位和边框。
    next?.closest('th, td')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
    next?.select()
  }
  return { workspace, focusEntry }
}
