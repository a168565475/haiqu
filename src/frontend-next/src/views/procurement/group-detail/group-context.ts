import type { Ref } from 'vue';
import type { PurchaseGroup, VersionedPurchaseGroup } from '@/types/purchaseGroup';

/** 采购需求详情的共用状态，读取、完成、删除都在上面操作 */
export interface GroupContext {
  group: Ref<PurchaseGroup | null>;
  groupEtag: Ref<string>;
  packaging: Ref<boolean>;
  fetchGroup: (id: string) => Promise<VersionedPurchaseGroup>;
  /** 开始新的请求，返回它的序号 */
  startRequest: () => number;
  currentRequest: () => number;
  returnToList: () => void;
}

export function applyGroup({ group, groupEtag }: GroupContext, latest: VersionedPurchaseGroup) {
  group.value = latest.data;
  groupEtag.value = latest.etag;
}
