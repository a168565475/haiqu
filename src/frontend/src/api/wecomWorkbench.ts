import { isAxiosError } from 'axios'
import { getPurchaseWorkbench, getPurchaseWorkbenchItems } from './purchaseWorkbench'
import { getMerchandiserOverview, getMerchandiserItems } from './merchandiserWorkbench'
import { getSewingOverview, getSewingItems } from './sewingOutsourcingWorkbench'
import { getDirectorOverview, getDirectorItems } from './workshopDirectorWorkbench'
import { fetchProductionDashboard } from './productionDashboard'
import { fetchPurchasePayables } from './financePurchasePayables'
import { fetchFinanceStatements } from './financeStatements'
import { fetchPurchaseReceiptRecords } from './inventory'
import { fetchSamples } from './samples'
import { fetchTasks } from './tasks'
import { fetchBoms } from './boms'
import type { PowderCoatingReminderRow } from '@/types/wecomWorkbench'
import { getNotificationInbox, getNotificationUnreadCount } from './notifications'
import { apiClient } from './request'
import type { CardRecord, CardRecords, CardSnapshot } from '@/types/wecomWorkbench'
import type { DirectorWorkshop } from '@/types/workshopDirectorWorkbench'
import { roleCards, type CardKind } from '@/views/workbench/wecomCardRoles'

type Paged<T> = { data: T[]; meta: { total: number; total_pages: number; page: number } }

function pageOf<T>(result: Paged<T>, row: (item: T) => CardRecord): CardRecords {
  return { rows: result.data.map(row), total: result.meta.total, hasNext: result.meta.page < result.meta.total_pages }
}
const record = (title: string, ...details: (string | null | undefined)[]): CardRecord =>
  ({ title, detail: details.filter(Boolean).join(' · ') })
const purchaseKeys = ['shortage', 'due_today', 'overdue'] as const
const followKeys = ['need', 'late', 'owing'] as const
const sewingKeys = ['send', 'today', 'overdue'] as const
const directorKeys = ['late', 'today', 'planned'] as const
const productionKeys = ['overdue', 'due_soon', 'unscheduled'] as const
const productionFocus = ['OVERDUE', 'DUE_SOON', 'UNSCHEDULED'] as const
const payableStatus = ['WAITING_PRICE', 'WAITING_FINANCE_CONFIRM', 'WAITING_PAYMENT'] as const

// 清单查询和统计共用同一条件；没有专门汇总接口时只取第一页的总条数。
async function modulePage(role: CardKind, index: number, page: number, signal: AbortSignal, size = 20): Promise<CardRecords> {
  const key = roleCards[role].metrics[index][0]
  if (key === 'unread') {
    if (size === 1) return { total: await getNotificationUnreadCount(signal), rows: [], hasNext: false }
    const inbox = await getNotificationInbox(page, signal, true)
    return { rows: inbox.data.map(i => record(i.title, i.event_name, i.created_at.slice(0, 10))), total: inbox.count, hasNext: page * inbox.page_size < inbox.count }
  }
  if (role === 'finance') {
    const result = await fetchPurchasePayables({ status: payableStatus[index], page, page_size: size }, signal)
    return pageOf(result, item => record(item.number, item.supplier_name, item.status_display))
  }
  if (role === 'receivables') {
    const settlement_status = index === 0 ? 'UNSETTLED' : 'PARTIAL'
    const result = await fetchFinanceStatements({ status: 'ACTIVE', settlement_status, page, page_size: size }, signal)
    return pageOf(result, i => record(i.task_number, i.number, i.salesperson.name))
  }
  if (role === 'quality') {
    const result = await fetchPurchaseReceiptRecords({ quality: 'PENDING', page, page_size: size }, signal)
    return { rows: result.data.map(i => record(i.production_task_number || i.inbound_number, i.inbound_number, i.supplier_names.join('、'))),
      total: result.total, hasNext: page * size < result.total }
  }
  if (role === 'worker') {
    const { data } = await apiClient.get<{ data: { assignments: { task_number: string; display_name: string; operation_name: string; unit: string }[] } }>(
      '/api/v1/workshop-reporting/my-punch-assignments/', { signal })
    const items = data.data.assignments
    return { rows: items.map(i => record(i.task_number, i.display_name, i.operation_name)), total: items.length, hasNext: false }
  }
  if (role === 'technical') {
    const result = await fetchBoms({ status: 'PENDING_CONFIRMATION', page, page_size: size })
    return pageOf(result, i => record(i.production_task_number || i.bom_number, i.bom_number, i.product_name_snapshot))
  }
  if (role === 'metalSample' || role === 'fabricSample') {
    const result = await fetchSamples({ status: key, page, page_size: size }, signal)
    return pageOf(result, i => record(i.request_number, i.item_summary.text, i.status_display))
  }
  if (role === 'coating') {
    const { data } = await apiClient.get<Paged<PowderCoatingReminderRow>>('/api/v1/powder-coating-reminders/', {
      params: { follow_up: key, page, page_size: size }, signal,
    })
    return pageOf(data, i => record(i.task_number, i.factory_name, i.part_name, i.reminder.due))
  }
  if (role === 'sales' || role === 'administration' || role === 'support') {
    const result = await fetchTasks({ scope: 'ME', status: key, page, page_size: size })
    return pageOf(result, i => record(i.title, i.task_number, i.display_status))
  }
  throw new Error('当前岗位没有这项待办')
}

export async function getRoleCard(role: CardKind, signal: AbortSignal, workshop?: DirectorWorkshop): Promise<CardSnapshot> {
  switch (role) {
    case 'purchase': { const data = await getPurchaseWorkbench(signal); return { counts: purchaseKeys.map(k => data.counts[k]) } }
    case 'merchandising': { const data = await getMerchandiserOverview(signal); return { counts: followKeys.map(k => data.counts[k]) } }
    case 'sewing': { const data = await getSewingOverview(signal); return { counts: sewingKeys.map(k => data.counts[k]) } }
    case 'director': { const data = await getDirectorOverview(workshop, signal); return { counts: directorKeys.map(k => data.counts[k]) } }
    case 'production': {
      const { sections } = await fetchProductionDashboard({}, signal)
      return { counts: productionKeys.map(k => sections.tasks.data?.counts[k] ?? null) }
    }
    default: return { counts: await Promise.all(roleCards[role].metrics.map(async (_, index) => {
      try { return (await modulePage(role, index, 1, signal, 1)).total }
      catch (cause) {
        if (isAxiosError(cause) && cause.response?.status === 403) return null
        throw cause
      }
    })) }
  }
}

export async function getRoleCardRecords(role: CardKind, key: string, page: number, signal: AbortSignal, workshop?: DirectorWorkshop): Promise<CardRecords> {
  const index = roleCards[role].metrics.findIndex(([id]) => id === key)
  if (index < 0) throw new Error('当前岗位没有这项待办')
  switch (role) {
    case 'purchase': {
      const data = await getPurchaseWorkbenchItems(purchaseKeys[index], page, signal)
      return pageOf(data, i => record(i.task_number || i.material_name, i.material_name, i.specification, 'supplier_name' in i ? i.supplier_name : ''))
    }
    case 'merchandising': {
      const data = await getMerchandiserItems({ category: followKeys[index] }, page, signal)
      return pageOf({ data: data.data.rows, meta: data.meta }, i => record(i.task_number, ...data.data.columns.filter(c => c.key !== 'task_number').map(c => i.cells[c.key]).filter(Boolean).slice(0, 4)))
    }
    case 'sewing': {
      const data = await getSewingItems(sewingKeys[index], page, undefined, signal)
      return pageOf(data, i => record(i.task_number || i.order_number, i.order_number, i.product_name, i.factories.join('、')))
    }
    case 'director': {
      const own = workshop ?? (await getDirectorOverview(undefined, signal)).workshop
      const data = await getDirectorItems(own, directorKeys[index], undefined, page, signal)
      return pageOf(data, i => record(i.task_number, i.product_name, i.craft_name, i.due_date))
    }
    case 'production': {
      const { sections } = await fetchProductionDashboard({ focus: productionFocus[index], task_page: page }, signal)
      const data = sections.tasks.data
      if (!data) throw new Error(sections.tasks.reason || '无法读取生产任务')
      return { rows: data.items.map(i => record(i.task_number, i.customer_name, i.delivery_date, i.status_display)), total: data.total, hasNext: page * 20 < data.total }
    }
    default: return modulePage(role, index, page, signal)
  }
}
