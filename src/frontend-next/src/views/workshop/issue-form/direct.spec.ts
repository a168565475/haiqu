import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { carton, metalPipe, product, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, formState, formView, resetForm } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);

beforeEach(resetForm);
afterEach(cleanupForm);

describe('仓库直接领料', () => {
  const directQuery = { production_task_id: 'task-1', workshop_id: 'workshop-1' };

  async function click(view: VueWrapper, text: string) {
    await view
      .findAll('button')
      .find(button => button.text() === text)!
      .trigger('click');
    await flushPromises();
  }

  it('沿用金工选料页，不默认仓管为领料人。预览只读，取消不出库，确认一次按根换算提交', async () => {
    route.name = 'material-issue-direct-new';
    route.query = { ...directQuery, plan_category: 'METAL', issue_scope: 'TASK_METAL' };
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: '生产001' }],
      workshops: [{ id: 'workshop-1', name: '金工车间' }],
      recipients: [{ id: 'recipient-1', name: '领取人', workshop_id: 'workshop-1' }]
    });
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [], products: [product] });
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } });
    const view = await formView(true);
    expect(view.text()).not.toContain('提交仓库审核');
    expect(view.text()).not.toContain('保存草稿');
    const vm = formState(view);
    expect(vm.form.recipient_workshop_employee_id).toBe('');
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    await view.get('[data-material-name]').trigger('click');
    await click(view, '完成选择');
    await view.get('input[aria-label="方管申请数量"]').setValue('2');
    await click(view, '出库预览');
    expect(api.requirements).toHaveBeenCalledTimes(2);
    expect(view.get('[data-testid="issue-live-preview"]').text()).toContain('2 根');
    const dialog = view.getComponent({ name: 'MaterialIssueConfirmation' });
    await dialog
      .findAll('button')
      .find(button => button.text() === '取消')!
      .trigger('click');
    expect(api.direct).not.toHaveBeenCalled();
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false);
    await click(view, '出库预览');
    const confirm = view.findAll('button').find(button => button.text() === '确认出库')!;
    await Promise.all([confirm.trigger('click'), confirm.trigger('click')]);
    await flushPromises();
    expect(api.direct).toHaveBeenCalledTimes(1);
    expect(api.direct.mock.calls[0]![0]).toMatchObject({
      ...directQuery,
      issue_scope: 'TASK_METAL',
      recipient_workshop_employee_id: 'recipient-1',
      client_request_id: expect.any(String),
      lines: [{ requirement_id: 'pipe', requested_quantity: '12' }]
    });
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
    expect(api.replace).toHaveBeenCalledWith({ name: 'material-issue-detail', params: { issueId: 'direct-id' } });
  });

  it('旧的直接包材链接合入装配，锁定任务与车间，预览前库存变化则不出库', async () => {
    route.name = 'material-issue-direct-new';
    route.query = { ...directQuery, issue_scope: 'TASK_PACKAGING', plan_category: 'PACKAGING' };
    const colorBox = { ...semi, line_type: 'RAW', section_code: 'PACKAGING', unit: '个', material_name: '彩盒' };
    api.requirements
      .mockResolvedValueOnce({ items: [colorBox], blockers: [] })
      .mockResolvedValueOnce({ items: [{ ...colorBox, max_issue_quantity: '2' }], blockers: [] });
    const view = await formView();
    const vm = formState(view);
    expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY');
    // 任务和车间不能改：只作为文字显示，页面上能选的只有领料人
    expect(view.findAllComponents(ElSelect).map(item => item.props('ariaLabel'))).toEqual(['领料人']);
    expect(view.get('header').text()).toContain('生产001');
    expect(view.get('header').text()).toContain('装配车间');
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    vm.selected[colorBox.requirement_id] = '5';
    await click(view, '出库预览');
    expect(api.requirements).toHaveBeenCalledTimes(2);
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false);
    expect(api.direct).not.toHaveBeenCalled();
  });

  it('仓库选装配可只领包材，校验待审占用后的剩余需求，预览和确认只提交一次', async () => {
    route.name = 'material-issue-direct-new';
    route.query = { ...directQuery, issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' };
    api.requirements.mockResolvedValue({
      items: [{ ...carton, order_remaining: '2', max_issue_quantity: '2' }],
      blockers: [],
      products: []
    });
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } });
    const view = await formView(true);
    const vm = formState(view);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    await view.get('[data-material-name="外箱"]').trigger('click');
    await click(view, '完成选择');
    const input = view.get('input[aria-label="外箱申请数量"]');
    await input.setValue('3');
    expect(vm.validate()).toContain('超过本任务包材剩余需求');
    await click(view, '出库预览');
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false);
    await input.setValue('2');
    await click(view, '出库预览');
    const preview = view.get('[data-testid="issue-live-preview"]');
    expect(preview.text()).toContain('外箱');
    expect(preview.text()).toContain('30 × 40');
    expect(preview.text()).toContain('2 个');
    await click(view, '确认出库');
    expect(api.direct).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        ...directQuery,
        issue_scope: 'TASK_ASSEMBLY',
        reference_set_count: null,
        lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }]
      })
    );
    expect(api.create).not.toHaveBeenCalled();
  });
});
