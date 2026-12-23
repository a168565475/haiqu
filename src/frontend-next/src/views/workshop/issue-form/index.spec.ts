import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import MaterialIssuePartitions from '@/components/workshop/MaterialIssuePartitions.vue';
import { carton, detail, metalPipe, product, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, dialogStub, formState, formView, pickerDialog, resetForm, track } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);

beforeEach(resetForm);
afterEach(cleanupForm);

describe('选料和提交内容', () => {
  it('装配原料、包材和共用管材同一弹窗选择，包材保留实领数，只提交一单', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' };
    api.requirements.mockResolvedValue({
      items: [
        {
          ...semi,
          line_type: 'RAW',
          requirement_id: 'rivets',
          stock_item_id: 'raw',
          material_name: '铆钉',
          section_code: 'HARDWARE',
          unit: '个',
          quantity_per_set: '4'
        },
        { ...carton, quantity_per_set: '1' },
        { ...semi, part_names: ['前脚管'], quantity_per_set: '2', color: '银灰' },
        { ...semi, part_names: ['前脚管'], requirement_id: 'white', stock_item_id: 'white', color: '白色' },
        {
          ...semi,
          part_names: ['前脚管'],
          requirement_id: 'long',
          stock_item_id: 'long',
          specification: '圆管 16 × 0.7 · 990 mm',
          color: '银灰',
          conversion_snapshot: {
            kind: 'PUBLIC_SEMI',
            public_identity: { identity_key: 'long', identity_snapshot: { semi_kind: 'PIPE' } }
          },
          bom_attributes: [{ key: 'specification', label: '规格', value: '16' }]
        }
      ],
      blockers: [],
      products: [product, { ...product, id: 'blue', color: '蓝色' }]
    });
    api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' });
    api.submit.mockResolvedValue({ data: { id: 'draft' }, etag: 'v2' });
    const view = await formView(true);
    expect(view.text()).not.toContain('合并领管材');
    expect(api.products).not.toHaveBeenCalled();
    expect(pickerDialog(view).props('modelValue')).toBe(true);
    await view.get('[data-material-name="铆钉"]').trigger('click');
    await view.get('[data-material-name="外箱"]').trigger('click');
    const types = view.findAll('[aria-label="领料类别"] input[type="radio"]');
    await types[1]!.setValue(true);
    const pipeTable = view.get('.selector-content [data-section="PIPE"]');
    expect(pipeTable.text()).toContain('规格 / 壁厚 / 下料长');
    expect(pipeTable.text()).toContain('喷塑颜色');
    expect(view.find('.color-filter').exists()).toBe(false);
    const rows = pipeTable.findAll('.candidate-table tbody tr');
    expect(rows).toHaveLength(3);
    expect(rows[0]!.text()).toContain('银灰');
    expect(rows[1]!.text()).toContain('白色');
    expect(rows[2]!.text()).toContain('990 mm');
    await rows[0]!.get('button').trigger('click');
    expect(view.get('.picker-tip').text()).toContain('已选 3 项');
    await view
      .findAll('button')
      .find(b => b.text() === '加入本次领料')!
      .trigger('click');
    await view.get('input[aria-label="外箱申请数量"]').setValue('2');
    await view.get('input[aria-label="按订单"]').setValue('3');
    const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(el => el.element.value);
    expect(values()).toEqual(['12', '2', '']);
    await view.get('#issue-pipe-sets').setValue('4');
    expect(values()).toEqual(['12', '2', '8']);
    await view.get('.form-action-footer .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        issue_scope: 'TASK_ASSEMBLY',
        reference_set_count: 3,
        assembly_set_counts: { pipe: 4, sewing: [] },
        lines: [
          { requirement_id: 'rivets', requested_quantity: '12' },
          { requirement_id: 'actual-carton', requested_quantity: '2' },
          { requirement_id: 'receiving-bom-line', requested_quantity: '8' }
        ]
      })
    );
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('draft', 'v1');
  });

  it('旧管材链接进入装配生产领料，只有管材时直接打开半成品，不能超库存', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', assembly_tubes: '1' };
    api.requirements.mockResolvedValue({
      items: [{ ...semi, part_names: ['前脚管'], quantity_per_set: '2' }],
      blockers: []
    });
    const view = await formView(true);
    expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY');
    expect(pickerDialog(view).props('modelValue')).toBe(true);
    expect(view.text()).not.toContain('合并领管材');
    await view.get('.candidate-table tbody tr button').trigger('click');
    await view
      .findAll('button')
      .find(b => b.text() === '加入本次领料')!
      .trigger('click');
    expect(view.find('#issue-reference-sets').exists()).toBe(false);
    await view.get('#issue-pipe-sets').setValue('36');
    expect(view.get<HTMLInputElement>('.quantity-input input').element.value).toBe('72');
    await view.get('.form-action-footer .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.create).not.toHaveBeenCalled();
  });

  it('产品图片使用领料图片接口，不依赖排产查看权限', async () => {
    api.products.mockResolvedValue([{ ...product, image_file_id: 'image-1' }]);
    const form = await formView();
    expect(form.get('.product-preview img').attributes('src')).toBe('blob:server-image.png');
    expect(apiClient.get).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/material-issues/product-images/task-1/image-1/'),
      expect.objectContaining({ responseType: 'blob', signal: expect.any(AbortSignal) })
    );
  });

  it('五金缺用量时明示被排除的材料，复核后只提交填写的合格原料', async () => {
    const reason = '五金件第4行 长铁片 450*15*1.5，缺少用量。';
    api.requirements.mockResolvedValue({
      items: [
        {
          ...semi,
          material_name: '三角铁片',
          requirement_id: 'valid',
          line_type: 'RAW',
          section_code: 'HARDWARE',
          unit: '个'
        }
      ],
      blockers: [
        { code: 'CATALOG_SOURCE_INVALID', section_code: 'HARDWARE', excluded_from_issue: true, detail: reason }
      ]
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    vm.selected.valid = '4';
    expect(wrapper.get('.requirement-warning').text()).toContain(reason);
    expect(wrapper.text()).toContain('其他材料可正常申请');
    expect(await vm.confirmOrderQuantities()).toBe(true);
    expect(vm.payload().lines).toEqual([{ requirement_id: 'valid', requested_quantity: '4' }]);
    api.requirements.mockResolvedValue({ items: [], blockers: [] });
    expect(await vm.confirmOrderQuantities()).toBe(false);
  });
  it.each([
    { section: 'SEMI', allowed: true, title: '仅半成品属性缺漏仍允许合格原材料提交' },
    { section: 'ACCESSORY', allowed: false, title: '原材料未解析继续阻止原材料提交' }
  ])('$title', async ({ section, allowed }) => {
    api.requirements.mockResolvedValue({
      items: [{ ...semi, requirement_id: 'raw-accessory', line_type: 'RAW', section_code: 'ACCESSORY', unit: '件' }],
      blockers: [{ code: 'INVALID_BOM', section_code: section, detail: 'BOM 属性缺漏' }]
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    vm.selected['raw-accessory'] = '5';
    if (allowed) expect(vm.validate()).toBe('');
    else expect(vm.validate()).toContain('未解析原材料');
  });

  it('PUBLIC_V2半成品只提交接收BOM需求行，不拆来源余额', async () => {
    api.requirements.mockResolvedValue({
      items: [
        {
          ...semi,
          semi_balance_allocations: [
            { balance_id: 'other-order-source-a', max_issue_quantity: '2' },
            { balance_id: 'other-order-source-b', max_issue_quantity: '3' }
          ]
        }
      ],
      blockers: []
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    vm.selected['receiving-bom-line'] = '5';
    expect(vm.payload().lines).toEqual([{ requirement_id: 'receiving-bom-line', requested_quantity: '5' }]);
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', undefined, 'ASSEMBLY');
    expect(api.create).not.toHaveBeenCalled();
  });

  it('裁剪申请数量为零或空白时保留选择但不生成领料明细', async () => {
    route.query.plan_category = 'CUTTING';
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: []
    });
    const fabric = { ...semi, line_type: 'RAW', section_code: 'FABRIC', material_name: '靠背面料', unit: '米' };
    api.requirements.mockResolvedValue({
      items: [
        fabric,
        { ...fabric, requirement_id: 'receiving-bom-line-2', material_name: '座面面料' },
        { ...fabric, requirement_id: 'receiving-bom-line-3', material_name: '侧袋面料' }
      ],
      blockers: []
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    vm.selected['receiving-bom-line'] = '0';
    vm.selected['receiving-bom-line-2'] = '';
    vm.selected['receiving-bom-line-3'] = '5';

    expect(vm.payload().lines).toEqual([{ requirement_id: 'receiving-bom-line-3', requested_quantity: '5' }]);
    expect(vm.validate()).toBe('');

    vm.selected['receiving-bom-line-3'] = '0';
    expect(vm.payload().lines).toEqual([]);
    expect(vm.validate()).toContain('至少填写一项大于 0 的领料数量');
  });

  it('缺少stock_mode的旧候选仍按既有余额分配提交', async () => {
    api.requirements.mockResolvedValue({
      items: [
        {
          ...semi,
          stock_mode: undefined,
          semi_balance_allocations: [
            { balance_id: 'legacy-a', max_issue_quantity: '2' },
            { balance_id: 'legacy-b', max_issue_quantity: '8' }
          ]
        }
      ],
      blockers: []
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    vm.selected['receiving-bom-line'] = '5';
    expect(vm.payload().lines).toEqual([
      { requirement_id: 'legacy-a', requested_quantity: '2' },
      { requirement_id: 'legacy-b', requested_quantity: '3' }
    ]);
  });

  it('旧库存草稿无法拆分全部申请时保留输入并提示缺口', async () => {
    const legacy = {
      ...semi,
      stock_mode: undefined,
      quantity_per_set: '2',
      max_issue_quantity: '750',
      semi_balance_allocations: [{ balance_id: 'legacy-a', max_issue_quantity: '750' }]
    };
    api.requirements.mockResolvedValue({ items: [legacy], blockers: [] });
    const wrapper = await formView(true);
    const vm = formState(wrapper);
    vm.selected[legacy.requirement_id] = '';
    await wrapper.get('input[aria-label="按订单"]').setValue('400');
    const warning = vi.spyOn(ElMessage, 'warning');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存草稿')!
      .trigger('click');
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('还差 50 支'));
    expect(vm.selected[legacy.requirement_id]).toBe('800');
    expect(api.create).not.toHaveBeenCalled();
  });

  it('编辑公共库存单加载需求携带已读取的issue_id并按接收行回填', async () => {
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: detail(), etag: '"issue-1"' });
    const wrapper = await formView();
    const vm = formState(wrapper);
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', 'issue-1', 'ASSEMBLY');
    expect(vm.selected['receiving-bom-line']).toBe('5');
    expect(vm.editLoadComplete.value).toBe(true);
  });

  it('旧单编辑仍按旧余额映射回聚合行，不转换为公共领料', async () => {
    route.params = { issueId: 'issue-1' };
    const old = detail(null);
    old.lines[0]!.requirement_id = 'legacy-a';
    api.detail.mockResolvedValue({ data: old, etag: '"issue-1"' });
    api.requirements.mockResolvedValue({
      items: [
        {
          ...semi,
          stock_mode: undefined,
          semi_balance_allocations: [{ balance_id: 'legacy-a', max_issue_quantity: '8' }]
        }
      ],
      blockers: []
    });
    const wrapper = await formView();
    const vm = formState(wrapper);
    expect(vm.selected['receiving-bom-line']).toBe('5');
    expect(vm.payload().lines).toEqual([{ requirement_id: 'legacy-a', requested_quantity: '5' }]);
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', 'issue-1', 'ASSEMBLY');
  });

  it('非片单位的裁片可从车间直交，显示行单位并原样提交数量', async () => {
    const direct = {
      ...semi,
      component_kind: 'CUT_PIECE' as const,
      unit: '件',
      available_stock: '0',
      max_issue_quantity: '0',
      direct_available_quantity: '20',
      source_kind: 'CUTTING_DIRECT' as const
    };
    api.requirements.mockResolvedValue({ items: [direct], blockers: [] });
    const view = await formView();
    const vm = formState(view);
    vm.selected[direct.requirement_id] = '10';
    expect(vm.payload().lines).toEqual([
      { requirement_id: direct.requirement_id, requested_quantity: '10', source_kind: 'CUTTING_DIRECT' }
    ]);
    const partition = mount(MaterialIssuePartitions, {
      props: { requirements: [direct], selected: { [direct.requirement_id]: '10' }, allocations: {} },
      global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } }
    });
    track(partition);
    await flushPromises();
    expect(partition.get('[data-testid="semi-partition"]').text()).toContain('各行单位');
    expect(partition.get('[data-testid="semi-partition"]').text()).not.toContain('裁片按片');
    expect(
      partition.get('input[aria-label="前脚管半成品申请数量"]').element.closest('.el-input')?.textContent
    ).toContain('件');
    expect(partition.text()).toContain('裁剪车间直交');
    expect(partition.text()).toContain('20 件');
    expect(partition.text()).not.toContain('库存不足');
  });

  it('领料选择区不展示本订单剩余和公共可用量，空白数量仍保留已选物料', async () => {
    const wrapper = mount(MaterialIssuePartitions, {
      props: { requirements: [semi], selected: { 'receiving-bom-line': '5' }, allocations: {} },
      global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } }
    });
    track(wrapper);
    await flushPromises();
    const partition = wrapper.get('[data-testid="semi-partition"]');
    expect(partition.text()).toContain('本订单需求');
    expect(partition.text()).toContain('本订单已领取');
    expect(partition.text()).toContain('本订单待审核');
    expect(partition.text()).not.toContain('本订单剩余');
    expect(partition.text()).not.toContain('公共可用量');
    expect(partition.text()).toContain('195 支');
    expect(partition.text()).not.toContain('不受来源订单限制');
    expect(partition.text()).not.toContain('批次');

    await wrapper.setProps({ selected: { 'receiving-bom-line': '' } });
    expect(wrapper.get('[data-testid="semi-partition"]').text()).toContain('前脚管');
  });
});

it('旧包材新建链接进入装配，单独领取一种包材可不填套数，也不绑定单一产品', async () => {
  route.query = { production_task_id: 'task-1', issue_scope: 'TASK_PACKAGING' };
  api.requirements.mockResolvedValue({
    items: [carton, { ...carton, requirement_id: 'other', material_name: '内袋' }],
    blockers: []
  });
  api.create.mockResolvedValue({ data: { id: 'pkg-draft' }, etag: 'v1' });
  const wrapper = await formView(true);
  expect(api.options).toHaveBeenCalledWith('task-1');
  expect(wrapper.get('h1').text()).toBe('装配整单领料');
  expect(pickerDialog(wrapper).props('modelValue')).toBe(true);
  expect(api.products).not.toHaveBeenCalled();
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY');
  expect(wrapper.find('[aria-label="选择产品"]').exists()).toBe(false);
  await wrapper.get('[data-material-name="外箱"]').trigger('click');
  await wrapper
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  expect(wrapper.get('[data-testid="raw-partition"]').text()).toContain('30 × 40');
  expect(wrapper.find('#issue-reference-sets').exists()).toBe(false);
  await wrapper.get('input[aria-label="外箱申请数量"]').setValue('2');
  await wrapper
    .findAll('button')
    .find(b => b.text() === '保存草稿')!
    .trigger('click');
  await flushPromises();
  const payload = api.create.mock.calls[0]![0];
  expect(payload).toMatchObject({
    issue_scope: 'TASK_ASSEMBLY',
    production_task_id: 'task-1',
    workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }]
  });
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category'])
    expect(payload).not.toHaveProperty(key);
});

it.each(['TASK_PACKAGING', 'TASK_ASSEMBLY'])(
  '历史或合并后的 %s 草稿均按原单还原实际包材，修改不另建单据',
  async scope => {
    route.query = {};
    route.params = { issueId: 'issue-1' };
    const saved = {
      ...detail(),
      issue_scope: scope,
      plan_category: scope === 'TASK_ASSEMBLY' ? 'ASSEMBLY' : '',
      lines: [{ ...carton, id: 'line-1', requested_quantity: '5', issued_quantity: null }]
    };
    api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' });
    api.requirements.mockResolvedValue({ items: [carton], blockers: [] });
    api.update.mockResolvedValue({ data: saved, etag: '"issue-2"' });
    const view = await formView(true);
    if (scope === 'TASK_PACKAGING') expect(api.options).toHaveBeenCalledWith('task-1', 'TASK_PACKAGING');
    expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', 'issue-1', undefined, scope);
    expect(pickerDialog(view).props('modelValue')).toBe(false);
    const quantity = view.get<HTMLInputElement>('input[aria-label="外箱申请数量"]');
    expect(quantity.element.value).toBe('5');
    await quantity.setValue('2');
    await view
      .findAll('button')
      .find(b => b.text() === '保存草稿')!
      .trigger('click');
    await flushPromises();
    expect(api.update).toHaveBeenCalledExactlyOnceWith(
      'issue-1',
      expect.objectContaining({
        issue_scope: scope,
        lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }]
      }),
      '"issue-1"'
    );
    expect(api.create).not.toHaveBeenCalled();
  }
);

it.each(['HARDWARE', 'PACKAGING'])('装配中 %s 的来源问题只拦截相应物料', async section => {
  route.query = { production_task_id: 'task-1', issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' };
  api.requirements.mockResolvedValue({
    items: [carton, { ...carton, requirement_id: 'metal', section_code: 'HARDWARE', stock_item_id: 'hardware' }],
    blockers: [{ code: 'INVALID', detail: '来源待核对', section_code: section }]
  });
  const view = await formView();
  const vm = formState(view);
  vm.selected[section === 'PACKAGING' ? 'metal' : carton.requirement_id] = '2';
  expect(vm.validate()).toBe('');
  vm.selected[section === 'PACKAGING' ? carton.requirement_id : 'metal'] = '2';
  expect(vm.validate()).not.toBe('');
});

it.each(['SEWING', 'ASSEMBLY'])('%s 整单自动选原料，保留半成品入口，按共有单耗带量并仅保存所选材料', async category => {
  const scope = `TASK_${category}`;
  route.query = { production_task_id: 'task-1', plan_category: category, issue_scope: scope };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: category === 'SEWING' ? '车缝车间' : '装配车间' }],
    recipients: []
  });
  api.requirements.mockResolvedValue({
    items: [
      {
        ...semi,
        line_type: 'RAW',
        section_code: 'AUXILIARY',
        requirement_id: 'tape',
        stock_item_id: 'tape-stock',
        material_name: '包边带',
        quantity_per_set: '2',
        unit: '米'
      },
      { ...semi, material_name: category === 'SEWING' ? '座面裁片' : '前脚管', color: '红色款 · 黑色' }
    ],
    blockers: [],
    products: [
      { ...product, color: '红色', quantity: '1000' },
      { ...product, id: 'product-2', color: '蓝色', quantity: '1000' }
    ]
  });
  api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' });
  const view = await formView(true);
  expect(api.products).not.toHaveBeenCalled();
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, scope);
  expect(view.get('.product-preview').text()).toContain('订单数量2,000 套');
  expect(pickerDialog(view).props()).toMatchObject({
    modelValue: true,
    title: category === 'SEWING' ? '添加辅料' : '添加原材料'
  });
  expect(view.text()).toContain(category === 'SEWING' ? '添加裁片' : '添加半成品');
  expect(view.findAll('[data-material-name]')).toHaveLength(1);
  await view.get('[data-material-name]').trigger('click');
  await view
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  await view.get('input[aria-label="按订单"]').setValue('12');
  expect(view.get<HTMLInputElement>('input[aria-label="包边带申请数量"]').element.value).toBe('24');
  await view
    .findAll('button')
    .find(b => b.text() === '保存草稿')!
    .trigger('click');
  await flushPromises();
  const payload = api.create.mock.calls[0]![0];
  expect(payload).toMatchObject({
    issue_scope: scope,
    production_task_id: 'task-1',
    workshop_id: 'workshop-1',
    reference_set_count: 12,
    lines: [{ requirement_id: 'tape', requested_quantity: '24' }]
  });
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category'])
    expect(payload).not.toHaveProperty(key);
});

it('裁剪整单直接选原材料，显示两色订单总数且只保存选中的网布米数', async () => {
  route.query = { production_task_id: 'task-1', plan_category: 'CUTTING', issue_scope: 'TASK_CUTTING' };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '车缝车间' }],
    recipients: []
  });
  const mesh = {
    ...semi,
    requirement_id: 'mesh',
    line_type: 'RAW',
    section_code: 'FABRIC',
    material_name: '网布',
    material_catalog_id: 'mesh-catalog',
    color: '测试色卡 / 22 / 黑色',
    part_names: ['座面', '靠背'],
    material_selection_snapshot: {
      schema_version: 1,
      name: '网布',
      template_key: 'FABRIC',
      unit_name: '米',
      color_card: '测试色卡',
      color_code: '22',
      attributes: { material: '尼龙', color: '黑色', width: '1.5', fabric_spec: '420D' }
    },
    specification: '1.5门幅',
    material: '尼龙',
    unit: '米',
    required_quantity: '18.4',
    internal_issued_quantity: '0',
    pending_issue_quantity: '9.2',
    order_remaining: '9.2',
    product_order_remaining: '9.2',
    available_stock: '18.4',
    max_issue_quantity: '9.2'
  };
  api.requirements.mockResolvedValue({
    items: [mesh],
    blockers: [],
    products: [
      { ...product, color: '红色', quantity: '1000' },
      { ...product, id: 'product-2', color: '蓝色', quantity: '1000' }
    ]
  });
  api.create.mockResolvedValue({ data: { id: 'cut-draft' }, etag: 'v1' });
  const view = await formView(true);
  expect(api.products).not.toHaveBeenCalled();
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_CUTTING');
  expect(view.find('[aria-label="选择产品"]').exists()).toBe(false);
  expect(view.get('.product-preview').text()).toContain('订单数量2,000 套');
  expect(pickerDialog(view).props()).toMatchObject({ modelValue: true, title: '添加原材料' });
  expect(view.findAll('[data-material-name]')).toHaveLength(1);
  const choices = view.get('.candidate-table').text();
  expect(choices).toContain('测试色卡 / 22 / 黑色');
  expect(choices).toContain('门幅1.5 / 420D');
  expect(choices).toContain('座面、靠背');
  await view.get('[data-material-name]').trigger('click');
  await view
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  await view.get('input[aria-label="网布申请数量"]').setValue('9.2');
  await view
    .findAll('button')
    .find(b => b.text() === '保存草稿')!
    .trigger('click');
  await flushPromises();
  const payload = api.create.mock.calls[0]![0];
  expect(payload).toMatchObject({
    issue_scope: 'TASK_CUTTING',
    production_task_id: 'task-1',
    workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'mesh', requested_quantity: '9.2' }]
  });
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category'])
    expect(payload).not.toHaveProperty(key);
});

it('两色的金工领料按任务保存，根数只换算一次', async () => {
  route.query = { production_task_id: 'task-1', plan_category: 'METAL', issue_scope: 'TASK_METAL' };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '金工车间' }],
    recipients: []
  });
  api.requirements.mockResolvedValue({
    items: [metalPipe],
    blockers: [],
    products: [
      { ...product, color: '红色', quantity: '1000', image_file_id: 'red-image' },
      { ...product, id: 'product-2', color: '蓝色', quantity: '1000' }
    ]
  });
  api.create.mockResolvedValue({ data: { id: 'metal-draft' }, etag: 'v1' });
  const view = await formView(true);
  expect(api.products).not.toHaveBeenCalled();
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_METAL');
  expect(view.find('[aria-label="选择产品"]').exists()).toBe(false);
  const preview = view.get('.product-preview');
  expect(preview.get('img').attributes('src')).toBe('blob:server-image.png');
  expect(preview.text()).toContain('折叠椅');
  expect(preview.get('.product-list-summary__label').text()).toBe('红色');
  expect(preview.get('.product-list-summary__count').text()).toBe('+1');
  expect(preview.text()).toContain('订单数量2,000 套');
  expect(pickerDialog(view).props()).toMatchObject({ modelValue: true, title: '添加原材料' });
  await view.get('[data-material-name]').trigger('click');
  await view
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  await view.get('input[aria-label="方管申请数量"]').setValue('2');
  expect(pickerDialog(view).props('modelValue')).toBe(false);
  await view
    .findAll('button')
    .find(b => b.text() === '保存草稿')!
    .trigger('click');
  await flushPromises();
  const payload = api.create.mock.calls[0]![0];
  expect(payload).toMatchObject({
    issue_scope: 'TASK_METAL',
    production_task_id: 'task-1',
    workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'pipe', requested_quantity: '12' }]
  });
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category'])
    expect(payload).not.toHaveProperty(key);
});
