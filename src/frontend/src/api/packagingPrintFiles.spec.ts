import { afterEach, expect, it, vi } from 'vitest'
import type { PurchaseBatchInput } from '@/types/purchaseGroup'
import { writePackagingPurchasePage } from './purchaseGroups'
import { apiClient } from './request'

afterEach(() => vi.restoreAllMocks())

it('保存草稿只发送本次真实采购行的印刷附件，其他供应商的待选文件留在页面', async () => {
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: [] }, headers: { etag: 'v2' } })
  const batch: PurchaseBatchInput = {
    request_id: 'request', currency_id: 'cny', batch_type: 'NORMAL',
    lines: ['a', 'b'].map(id => ({ purchase_group_line_id: id })),
  }
  const png = new File(['print'], 'mark.png', { type: 'image/png' })
  const pdf = new File(['print'], 'proof.pdf', { type: 'application/pdf' })
  const files = new Map([['a', [png, pdf]], ['b', [png, pdf]], ['other-supplier', [pdf]]])
  await writePackagingPurchasePage('save', ['group'], 'session', 'v1', batch, files)
  const body = post.mock.calls[0]![1] as FormData
  expect(JSON.parse(String(body.get('payload'))).batch).toEqual(batch)
  expect(body.getAll('print_a')).toEqual([png, pdf])
  expect(body.getAll('print_b')).toEqual([png, pdf])
  expect(body.has('print_other-supplier')).toBe(false)
  await writePackagingPurchasePage('confirm', ['group'], 'session', 'v2')
  expect(post.mock.calls[1]![1]).toEqual({ group_ids: ['group'], batch_session_id: 'session', publish_sheets: true })
  await writePackagingPurchasePage('confirm', ['group'], 'session', 'v2', batch, files, false)
  const confirmFiles = post.mock.calls[2]![1] as FormData
  expect(JSON.parse(String(confirmFiles.get('payload'))).publish_sheets).toBe(false)
  expect(confirmFiles.getAll('print_a')).toEqual([png, pdf])
})
