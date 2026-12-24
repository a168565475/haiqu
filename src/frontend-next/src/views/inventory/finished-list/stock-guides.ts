import type { LocationQueryRaw } from 'vue-router';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { placementGuide } from '../finished-inbound-records/placement-docs';
import { outboundGuide } from './outbound-docs';

/** 成品汇总里有两种引导：确认入库选的是入库单，出库选的是有货的任务单 */
export type StockGuideValue = FinishedRecord | LocationQueryRaw;

export const stockGuides = (allowed: { confirm: boolean; outbound: boolean }): DocGuide<StockGuideValue>[] => [
  ...(allowed.confirm ? [placementGuide] : []),
  ...(allowed.outbound ? [outboundGuide] : [])
];

export const isPlacement = (key: string) => key === placementGuide.key;
