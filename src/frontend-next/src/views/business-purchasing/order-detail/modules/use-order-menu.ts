import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { changeBizOrder, fetchContractFile } from '@/api/businessPurchasing';
import { downloadBlob } from '@/utils/download';
import type { OrderDetail, Versioned } from '@/types/businessPurchasing';
import { bizError, isStale } from '../../shared/biz-access';

export interface MenuItem {
  key: string;
  label: string;
  run: () => void;
  danger?: boolean;
}
interface Source {
  order: () => OrderDetail | undefined;
  etag: () => string;
  /** 流程上现在能办的、能下载的 */
  flow: Ref<{ actions: MenuItem[]; downloads: MenuItem[] } | null | undefined>;
  accept: (result: Versioned<OrderDetail>) => unknown;
  stale: () => unknown;
  /** 合同上有没保存的修改 */
  dirty?: () => boolean;
}

const CHANGES = [
  { key: 'complete', label: '完成订单' },
  { key: 'reopen', label: '重新打开' },
  { key: 'cancel', label: '取消订单' }
] as const;
type Change = (typeof CHANGES)[number];

/** 一张订单的“操作”下拉，详情页和列表共用：先是流程上能办的，再是下载，最后是完成、取消 */
export function useOrderMenu(source: Source) {
  const working = ref('');
  async function run(name: string, action: () => Promise<unknown>) {
    if (working.value) return;
    working.value = name;
    try {
      await action();
    } catch (error) {
      if (isStale(error)) await source.stale();
      else ElMessage.error(bizError(error, '操作失败，请重试。'));
    } finally {
      working.value = '';
    }
  }

  const download = (version: number, kind: 'pdf' | 'xlsx') =>
    run(`${kind}${version}`, async () => {
      const { blob, filename } = await fetchContractFile(source.order()!.id, version, kind);
      downloadBlob(blob, filename ?? `合同.${kind}`);
    });

  function ask(change: Change) {
    const buttons = { confirmButtonText: change.label, cancelButtonText: '返回' };
    if (change.key === 'complete') {
      const left = source.order()?.unfinished ?? [];
      const tail = '完成后不能再改，需要改时可以重新打开。';
      const text = left.length ? `${left.join('；')}。还要完成吗？${tail}` : tail;
      return ElMessageBox.confirm(text, change.label, buttons).catch(() => null);
    }
    return ElMessageBox.prompt('原因', change.label, {
      ...buttons,
      inputValidator: value => Boolean(value?.trim()) || '请填写原因。'
    }).catch(() => null);
  }
  async function choose(change: Change) {
    if (source.dirty?.()) {
      ElMessage.warning('合同上有没保存的修改，先保存或放弃。');
      return;
    }
    const answer = await ask(change);
    if (!answer) return;
    await run(change.key, async () => {
      const reason = String((answer as { value?: string }).value ?? '');
      source.accept(await changeBizOrder(source.order()!.id, change.key, { reason, etag: source.etag() }));
    });
  }

  const groups = computed<MenuItem[][]>(() => {
    const allowed = source.order()?.allowed_actions ?? [];
    const changes = CHANGES.filter(change => allowed.includes(change.key));
    return [
      source.flow.value?.actions ?? [],
      source.flow.value?.downloads ?? [],
      changes.map(change => ({ ...change, run: () => choose(change) }))
    ].filter(rows => rows.length);
  });
  return { working, run, download, groups };
}
