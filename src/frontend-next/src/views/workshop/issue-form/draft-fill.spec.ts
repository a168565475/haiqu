import { flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as assistantApi from '@/api/assistant';
import type { AssistantDraftContent } from '@/types/assistant';
import { metalPipe } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, formState, formView, pickerDialog, resetForm } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);
vi.mock('@/api/assistant');

const draft = (values: Partial<AssistantDraftContent> = {}): AssistantDraftContent => ({
  id: 'd1',
  form: 'ISSUE',
  task_number: '生产001',
  group_id: null,
  bom_ids: [],
  path: '',
  lines: [{ key: 'pipe', name: '方管', unit: '根', quantity: '8', delivery_date: null }],
  skipped: [],
  notes: [],
  problem: '',
  ...values
});

beforeEach(() => {
  resetForm();
  route.query = { ...route.query, plan_category: 'METAL', assistant_draft: 'd1' };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
    workshops: [{ id: 'workshop-1', name: '金工车间' }],
    recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }]
  });
  api.requirements.mockResolvedValue({ items: [structuredClone(metalPipe)], blockers: [] });
});
afterEach(cleanupForm);

describe('智能体备好的领料内容', () => {
  it('填好料和整根数，不弹选料窗口，改过就去掉底色', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    const view = await formView(true);
    const form = formState(view);
    expect(form.selected).toEqual({ pipe: '8' });
    expect(pickerDialog(view).props('modelValue')).toBe(false);
    expect(view.get('[data-testid="assistant-draft-notice"]').text()).toContain('请逐项核对');
    expect(view.findAll('.quantity-input.is-assistant-filled')).toHaveLength(1);
    await view.get('.quantity-input input').setValue('5');
    expect(view.find('.quantity-input.is-assistant-filled').exists()).toBe(false);
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
  });

  it('保存后报一声', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    vi.mocked(assistantApi.reportDraftSaved).mockResolvedValue({} as never);
    api.create.mockResolvedValue({ data: { id: 'issue-1' }, etag: 'v1' });
    const view = await formView();
    await formState(view).save(false);
    expect(api.create.mock.calls[0]![0].lines).toEqual([expect.objectContaining({ requested_quantity: '48' })]);
    expect(assistantApi.reportDraftSaved).toHaveBeenCalledWith('d1');
  });

  it.each([
    ['过期', draft({ lines: [], problem: '这份草稿过了 30 分钟，没有填。' }), '30 分钟'],
    ['没有可填的', draft({ lines: [], notes: ['车缝和装配按套数领'] }), '料要你自己选']
  ])('%s时照常弹出选料窗口', async (_, content, text) => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(content);
    const view = await formView(true);
    expect(formState(view).selected).toEqual({});
    expect(pickerDialog(view).props('modelValue')).toBe(true);
    expect(view.get('[data-testid="assistant-draft-notice"]').text()).toContain(text);
  });

  it('取草稿时他已经选好的料不动', async () => {
    let give: (content: AssistantDraftContent) => void = () => {};
    vi.mocked(assistantApi.fetchDraft).mockReturnValue(
      new Promise(resolve => {
        give = resolve;
      })
    );
    const view = await formView();
    formState(view).selected.pipe = '3';
    give(draft());
    await flushPromises();
    expect(formState(view).selected).toEqual({ pipe: '3' });
  });

  it('没有草稿编号时和原来一样', async () => {
    delete route.query.assistant_draft;
    const view = await formView(true);
    expect(assistantApi.fetchDraft).not.toHaveBeenCalled();
    expect(pickerDialog(view).props('modelValue')).toBe(true);
    expect(view.find('[data-testid="assistant-draft-notice"]').exists()).toBe(false);
  });
});
