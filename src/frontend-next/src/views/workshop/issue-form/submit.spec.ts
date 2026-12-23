import { DOMWrapper, flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MaterialRequirement } from '@/types/materialIssue';
import { detail, metalPipe, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, formState, formView, pickerDialog, resetForm } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);

beforeEach(resetForm);
afterEach(cleanupForm);

describe('提交仓库审核时核对本产品剩余需求', () => {
  const fabric = {
    ...semi,
    line_type: 'RAW' as const,
    section_code: 'FABRIC',
    material_name: '蓝色面料',
    unit: '米',
    order_remaining: '9',
    product_order_remaining: '1.2345',
    max_issue_quantity: '20'
  };
  const saved = { data: { id: 'issue-1' }, etag: '"saved"' };

  async function filledForm(rows: MaterialRequirement[], quantities: string[]) {
    api.requirements.mockResolvedValue({ items: rows, blockers: [] });
    api.create.mockResolvedValue(saved);
    api.update.mockResolvedValue(saved);
    api.submit.mockResolvedValue(saved);
    const wrapper = await formView(false, true);
    const vm = formState(wrapper);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    rows.forEach((row, i) => {
      vm.selected[row.requirement_id] = quantities[i];
    });
    return wrapper;
  }
  async function clickForm(wrapper: VueWrapper, text: string) {
    await wrapper
      .findAll('button')
      .find(button => button.text() === text)!
      .trigger('click');
    await flushPromises();
  }
  function currentDialog() {
    const boxes = document.body.querySelectorAll<HTMLElement>('.app-window-dialog[aria-label*="领料超出"]');
    expect(boxes).toHaveLength(1);
    return new DOMWrapper(boxes[0]!);
  }
  const expectNoReview = () =>
    expect(document.body.querySelector('.app-window-dialog[aria-label*="领料超出"], .el-message-box')).toBeNull();

  it('金工原管显示按根可领，零碎根数不写入，整根由系统换算提交', async () => {
    route.query.plan_category = 'METAL';
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
      workshops: [{ id: 'workshop-1', name: '金工车间' }],
      recipients: [
        { id: 'recipient-2', name: '其他员工', workshop_id: 'workshop-1' },
        { id: 'recipient-1', name: '登录员工', workshop_id: 'workshop-1' }
      ]
    });
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [] });
    api.create.mockResolvedValue(saved);
    api.submit.mockResolvedValue(saved);
    const wrapper = await formView(true);
    const vm = formState(wrapper);
    expect(vm.form.recipient_workshop_employee_id).toBe('recipient-1');
    expect(wrapper.find('[data-testid="semi-partition"]').exists()).toBe(false);
    vm.selected.pipe = '0';
    await flushPromises();
    const table = wrapper.get('[data-testid="raw-partition"]');
    const headers = table.findAll('thead th').map(cell => cell.text());
    const cells = table.get('tbody tr').findAll('td');
    expect(cells[headers.indexOf('单位')]!.text()).toBe('根');
    expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m');
    expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm');
    expect(cells[headers.indexOf('本次可领')]!.text()).toBe('8');
    const input = table.get('input[aria-label="方管申请数量"]');
    await input.setValue('1.5');
    expect(table.get('.quantity-input').classes()).toContain('is-rule-error');
    const warning = vi.spyOn(ElMessage, 'warning');
    await clickForm(wrapper, '保存草稿');
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('整根数'));
    expect(api.create).not.toHaveBeenCalled();
    await input.setValue('9');
    await clickForm(wrapper, '提交仓库审核');
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('超过当前可领上限'));
    expect(api.create).not.toHaveBeenCalled();
    await input.setValue('3');
    await clickForm(wrapper, '提交仓库审核');
    expect(api.create).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        recipient_workshop_employee_id: 'recipient-1',
        lines: [{ requirement_id: 'pipe', requested_quantity: '18' }]
      })
    );
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag);
  });

  it.each([
    { category: 'CUTTING', showSemi: false },
    { category: 'SEWING', showSemi: true }
  ])('$category 按计划类型展示半成品，领料人限定在当前车间', async ({ category, showSemi }) => {
    route.query.plan_category = category;
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: [
        { id: 'recipient-2', name: '本车间员工', workshop_id: 'workshop-1' },
        { id: 'recipient-1', name: '登录员工', workshop_id: 'other-workshop' }
      ]
    });
    const wrapper = await formView(true);
    expect(wrapper.find('[data-testid="raw-partition"]').exists()).toBe(true);
    expect(pickerDialog(wrapper).props('modelValue')).toBe(false);
    expect(wrapper.find('[data-testid="semi-partition"]').exists()).toBe(showSemi);
    expect(formState(wrapper).form.recipient_workshop_employee_id).toBe('');
  });

  it('金工旧草稿读取原单根数，保存时保留原单和待扣数量', async () => {
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({
      data: {
        ...detail(),
        workshop: { id: 'workshop-1', name: '金工车间' },
        lines: [{ ...metalPipe, id: 'line-1', requested_quantity: '12.0000', issued_quantity: null }]
      },
      etag: '"original"'
    });
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [] });
    api.update.mockResolvedValue(saved);
    const wrapper = await formView(true);
    expect(pickerDialog(wrapper).props('modelValue')).toBe(false);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="方管申请数量"]').element.value).toBe('2');
    await clickForm(wrapper, '保存草稿');
    expect(api.update).toHaveBeenCalledExactlyOnceWith(
      'issue-1',
      expect.objectContaining({
        lines: [{ requirement_id: 'pipe', requested_quantity: '12' }]
      }),
      '"original"'
    );
  });

  it.each([
    { requested: '1.2344', remaining: '1.2345' },
    { requested: '1.2345', remaining: '1.2345' },
    { requested: '10', remaining: null }
  ])('填 $requested、产品需求 $remaining 时直接提交一次', async ({ requested, remaining }) => {
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: remaining }], [requested]);
    await clickForm(wrapper, '提交仓库审核');
    expectNoReview();
    expect(api.create).toHaveBeenCalledOnce();
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag);
  });

  it('提交前按最新产品需求提示，返回保留输入，再次确认只提交一次', async () => {
    const pipe = {
      ...semi,
      line_type: 'RAW' as const,
      section_code: 'PIPE',
      requirement_id: 'pipe',
      material_name: '上下脚',
      unit: '支',
      order_remaining: '8',
      max_issue_quantity: '60',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3' }
    };
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: '5' }, pipe], ['1.2346', '12']);
    api.requirements.mockResolvedValue({ items: [pipe, fabric], blockers: [] });
    await clickForm(wrapper, '提交仓库审核');
    await clickForm(wrapper, '提交仓库审核');
    const box = currentDialog();
    expect(box.text()).toContain('领料超出本产品需求');
    expect(box.findAll('tbody tr.el-table__row')).toHaveLength(2);
    const content = box.text().replace(/\s/g, '');
    for (const value of ['蓝色面料', '1.2345', '1.2346', '0.0001', '上下脚', '12支', '8支', '4支'])
      expect(content).toContain(value);
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
    await box
      .findAll('button')
      .find(button => button.text() === '返回修改')!
      .trigger('click');
    await flushPromises();
    expect(formState(wrapper).selected).toMatchObject({ [fabric.requirement_id]: '1.2346', pipe: '12' });
    expect(api.create).not.toHaveBeenCalled();
    expect(api.update).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
    await clickForm(wrapper, '提交仓库审核');
    await currentDialog()
      .findAll('button')
      .find(button => button.text() === '确认提交')!
      .trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledOnce();
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag);
  });

  it('裁剪整单只列超领项，材质、规格、颜色和三列数量分别显示，关闭不提交', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'CUTTING', issue_scope: 'TASK_CUTTING' };
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: 'HT-001' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }]
    });
    const cloth: MaterialRequirement = {
      ...fabric,
      material_name: '布料',
      color: '测试色卡 / 3# / 藏青',
      specification: '藏青 / 1.5 / PE / 300*300D',
      material_catalog_id: 'fabric-1',
      material_selection_snapshot: {
        schema_version: 1,
        catalog_id: 'fabric-1',
        catalog_version: 'v1',
        name: '布料',
        category_key: 'FABRIC',
        template_key: 'FABRIC',
        scope: 'BASE',
        processing_state: 'RAW',
        processing_stage: 'RAW',
        unit_id: 'm',
        unit_name: '米',
        display_name: '布料',
        attributes: { color: '藏青', width: '1.5', material: 'PE', fabric_spec: '300*300D' }
      },
      product_order_remaining: '955.8',
      max_issue_quantity: '1200',
      available_stock: '1200'
    };
    const other = { ...cloth, requirement_id: 'other', stock_item_id: 'pool-2', material_name: '网布' };
    const wrapper = await filledForm([cloth, other], ['1000', '955.8']);
    await clickForm(wrapper, '提交仓库审核');
    const box = currentDialog();
    expect(box.attributes('aria-label')).toContain('HT-001');
    expect(box.findAll('th .cell').map(cell => cell.text())).toEqual([
      '品名',
      '材质',
      '规格',
      '颜色',
      '剩余需求',
      '本次领取',
      '超出数量'
    ]);
    expect(box.findAll('tbody tr.el-table__row td').map(cell => cell.text())).toEqual([
      '布料',
      'PE',
      '门幅1.5 / 300*300D',
      '测试色卡 / 3# / 藏青',
      '955.8 米',
      '1000 米',
      '44.2 米'
    ]);
    await box.get('button[aria-label="关闭"]').trigger('click');
    await flushPromises();
    expectNoReview();
    expect(formState(wrapper).selected[cloth.requirement_id]).toBe('1000');
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
  });

  it('仓库直接领料确认超量后进入出库预览，不自动扣库', async () => {
    route.name = 'material-issue-direct-new';
    route.query = {
      production_task_id: 'task-1',
      workshop_id: 'workshop-1',
      plan_category: 'ASSEMBLY',
      issue_scope: 'TASK_ASSEMBLY'
    };
    const wrapper = await filledForm([fabric], ['2']);
    await clickForm(wrapper, '出库预览');
    await currentDialog()
      .findAll('button')
      .find(button => button.text() === '继续核对')!
      .trigger('click');
    await flushPromises();
    expectNoReview();
    expect(document.body.querySelector('.app-window-dialog[aria-label="仓库确认出库"]')).not.toBeNull();
    expect(api.direct).not.toHaveBeenCalled();
  });

  it('编辑超量时返回修改，再保存草稿直接更新同一张单', async () => {
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: detail(), etag: '"original"' });
    const wrapper = await filledForm([fabric], ['2']);
    await clickForm(wrapper, '重新提交审核');
    const box = currentDialog();
    expect(api.update).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
    await box
      .findAll('button')
      .find(button => button.text() === '返回修改')!
      .trigger('click');
    await flushPromises();
    const reads = api.requirements.mock.calls.length;
    await clickForm(wrapper, '保存草稿');
    expectNoReview();
    expect(api.requirements).toHaveBeenCalledTimes(reads);
    expect(api.create).not.toHaveBeenCalled();
    expect(api.update).toHaveBeenCalledExactlyOnceWith(
      'issue-1',
      expect.objectContaining({
        lines: [{ requirement_id: fabric.requirement_id, requested_quantity: '2' }]
      }),
      '"original"'
    );
    expect(api.submit).not.toHaveBeenCalled();
  });

  it('同一半成品两个工艺行合计超量，编辑确认后只更新和提交原单一次', async () => {
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: detail(), etag: '"original"' });
    const cut = {
      ...semi,
      conversion_snapshot: { kind: 'SEMI_PIPE', component_identity: 'front-leg' },
      order_remaining: '40',
      component_order_remaining: '10'
    };
    const wrapper = await filledForm([cut, { ...cut, completed_craft: '弯管', requirement_id: 'bent' }], ['7', '5']);
    await clickForm(wrapper, '重新提交审核');
    const box = currentDialog();
    const text = box.text().replace(/\s/g, '');
    expect(text).toContain('12支');
    expect(box.findAll('tbody tr.el-table__row')).toHaveLength(1);
    expect(box.get('tbody td:last-child').text()).toBe('2 支');
    expect(api.update).not.toHaveBeenCalled();
    await box
      .findAll('button')
      .find(button => button.text() === '确认提交')!
      .trigger('click');
    await flushPromises();
    expect(api.create).not.toHaveBeenCalled();
    expect(api.update).toHaveBeenCalledExactlyOnceWith(
      'issue-1',
      expect.objectContaining({
        lines: [
          { requirement_id: cut.requirement_id, requested_quantity: '7' },
          { requirement_id: 'bent', requested_quantity: '5' }
        ]
      }),
      '"original"'
    );
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag);
  });

  it.each([false, true])('库存不足先拦截（加载后库存变化 %s），无法用超量确认绕过校验', async changed => {
    const warning = vi.spyOn(ElMessage, 'warning');
    const wrapper = await filledForm([{ ...fabric, max_issue_quantity: changed ? '30' : '20' }], ['21']);
    api.requirements.mockResolvedValue({ items: [fabric], blockers: [] });
    await clickForm(wrapper, '提交仓库审核');
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('超过当前可领上限'));
    expectNoReview();
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
  });

  it('草稿已建好但提交失败时转到这张草稿，不再新建', async () => {
    const error = vi.spyOn(ElMessage, 'error');
    const wrapper = await filledForm([fabric], ['1']);
    api.submit.mockRejectedValue(new Error('submit'));
    await clickForm(wrapper, '提交仓库审核');
    expect(api.create).toHaveBeenCalledOnce();
    expect(error).toHaveBeenCalledWith('操作失败，请稍后重试。');
    expect(api.replace).toHaveBeenCalledExactlyOnceWith({
      name: 'material-issue-edit',
      params: { issueId: 'issue-1' }
    });
    await clickForm(wrapper, '提交仓库审核');
    expect(api.create).toHaveBeenCalledOnce();
    expect(api.update).toHaveBeenCalledExactlyOnceWith('issue-1', expect.any(Object), saved.etag);
  });

  it('原单明细已不在可领范围时停止修改，避免误删', async () => {
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: detail(), etag: '"original"' });
    api.requirements.mockResolvedValue({
      items: [fabric].map(row => ({ ...row, requirement_id: 'other' })),
      blockers: []
    });
    const wrapper = await formView();
    expect(wrapper.get('[role="alert"]').text()).toContain('1 项明细已不在当前可领范围');
    expect(wrapper.findAll('button').map(item => item.text())).toEqual(['重新加载', '返回']);
  });
});
