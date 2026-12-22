import { beforeEach, expect, it, vi } from 'vitest'

import { closeP4Source, fetchP4Source, fetchP4SourceClosurePreview, fetchP4Sources, registerP4SourceCompletion } from './metalProcessingP4'

const client = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('./request', () => ({ apiClient: client }))

beforeEach(() => vi.resetAllMocks())

it('金工来源列表和详情只读取本模块来源接口，不附加仓库范围', async () => {
  client.get.mockResolvedValue({ data: { data: [], meta: { total_pages: 1 } } })
  await fetchP4Sources({ issue_id: 'issue-1', page: 1 })
  expect(client.get).toHaveBeenLastCalledWith('/api/v1/metal-processing-sources/', { params: { issue_id: 'issue-1', page: 1 } })
  client.get.mockResolvedValue({ data: { data: { issue_line_id: 'line/1' } } })
  expect(await fetchP4Source('line/1')).toEqual({ issue_line_id: 'line/1' })
  expect(client.get).toHaveBeenLastCalledWith('/api/v1/metal-processing-sources/line%2F1/')
})

it('原始完成与来源结清使用各自接口和同来源版本', async () => {
  const source = { etag: '"source-2"' }
  client.get.mockResolvedValue({ data: { data: source } })
  expect(await fetchP4SourceClosurePreview('line/1')).toEqual(source)
  expect(client.get).toHaveBeenCalledWith('/api/v1/metal-processing-sources/line%2F1/closure-preview/')
  client.post.mockResolvedValue({ data: { data: source } })
  const completed = { request_id: 'completion', good_pieces: 10, completion_date: '2026-09-23' }
  await registerP4SourceCompletion('line/1', completed, '"source-1"')
  expect(client.post).toHaveBeenLastCalledWith('/api/v1/metal-processing-sources/line%2F1/completions/', completed, { headers: { 'If-Match': '"source-1"' } })
  const closed = { request_id: 'closure', remark: '本条来源加工已结束' }
  await closeP4Source('line/1', closed, '"source-2"')
  expect(client.post).toHaveBeenLastCalledWith('/api/v1/metal-processing-sources/line%2F1/close/', closed, { headers: { 'If-Match': '"source-2"' } })
})
