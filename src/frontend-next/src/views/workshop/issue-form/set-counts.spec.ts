import { flushPromises } from '@vue/test-utils';
import { ElMessage, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue';
import type { MaterialRequirement } from '@/types/materialIssue';
import { detail, product, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, formState, formView, pickerDialog, resetForm } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);

beforeEach(resetForm);
afterEach(cleanupForm);

describe('按套数推算申请数量', () => {
  it('装配草稿分别还原原料、管材和车缝参考数量，重开不覆盖人工调整', async () => {
    route.query = {};
    const navy = { id: 'navy', label: '藏青', quantity_per_set: '1' };
    const rows: MaterialRequirement[] = [
      { ...semi, line_type: 'RAW', requirement_id: 'raw', material_name: '铆钉', quantity_per_set: '4' },
      { ...semi, quantity_per_set: '2' },
      {
        ...semi,
        requirement_id: 'seat',
        material_name: '椅面',
        product_color_option: navy,
        product_color_options: [navy]
      }
    ];
    const saved = {
      ...detail(),
      issue_scope: 'TASK_ASSEMBLY',
      plan_category: 'ASSEMBLY',
      reference_set_count: 10,
      assembly_set_counts: { pipe: 8, sewing: [{ product_line_id: 'navy', label: '藏青', count: 6 }] },
      line_count: 3,
      lines: rows.map((row, i) => ({
        ...row,
        stock_mode: 'PUBLIC_V2' as const,
        id: row.requirement_id,
        requested_quantity: ['39', '14', '5'][i]!,
        issued_quantity: null
      }))
    };
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' });
    api.requirements.mockResolvedValue({ items: rows, blockers: [] });
    const view = await formView(true);
    expect(
      view.findAll<HTMLInputElement>('.reference-set-field input[inputmode=numeric]').map(i => i.element.value)
    ).toEqual(['10', '8', '6']);
    const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(i => i.element.value);
    expect(values()).toEqual(['39', '14', '5']);
    await view.get('#issue-pipe-sets').setValue('0');
    await view
      .findAll('button')
      .find(b => b.text() === '保存草稿')!
      .trigger('click');
    expect(api.update).not.toHaveBeenCalled();
    await view.get('#issue-pipe-sets').setValue('7');
    await view.get('#issue-reference-sets').setValue('12');
    expect(values()).toEqual(['48', '14', '5']);
    await view.get('input[aria-label="车缝按订单"]').setValue('9');
    expect(values()).toEqual(['48', '14', '9']);
  });

  it('装配混选两色专用辅料时只算共用项，不能用车缝数量推算辅料', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' };
    const colors = ['藏青', '深灰'].map((label, i) => ({ id: `p-${i}`, label, quantity_per_set: '5.95' }));
    const raw = { ...semi, line_type: 'RAW', section_code: 'AUXILIARY', unit: '米' };
    api.requirements.mockResolvedValue({
      blockers: [],
      items: [
        ...colors.map(o => ({ ...raw, material_name: '包边带', requirement_id: o.id, product_color_options: [o] })),
        { ...raw, requirement_id: 'rope', material_name: '袋口绳', quantity_per_set: '0.71' },
        { ...raw, requirement_id: 'unrated', material_name: '缺用量' }
      ]
    });
    const view = await formView(true);
    for (const row of view.findAll('[data-material-name]')) await row.trigger('click');
    await view
      .findAll('button')
      .find(b => b.text() === '完成选择')!
      .trigger('click');
    await view.get('#issue-reference-sets').setValue('10');
    expect(
      view.findAll<HTMLInputElement>('.quantity-input input').map(i => i.element.value || i.element.placeholder)
    ).toEqual(['单色专用，手填', '单色专用，手填', '7.1', '缺单套用量，手填']);
  });

  it.each([
    ['SEWING', '车缝车间'],
    ['ASSEMBLY', '装配车间']
  ])('%s 的套数换算只作用于选中行，保存时保留人工调整', async (category, workshop) => {
    route.query.plan_category = category!;
    api.products.mockResolvedValue([{ ...product, unit: '把' }]);
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1' }],
      workshops: [{ id: 'workshop-1', name: workshop }],
      recipients: []
    });
    const piece = { ...semi, material_name: '座面裁片', unit: '片', quantity_per_set: '2', max_issue_quantity: '750' };
    const zipper = {
      ...semi,
      line_type: 'RAW',
      requirement_id: 'zipper',
      material_name: '拉链',
      unit: '条',
      quantity_per_set: '1',
      max_issue_quantity: '500'
    };
    api.requirements.mockResolvedValue({ items: [piece, zipper], blockers: [] });
    api.create.mockResolvedValue({ data: { id: 'issue-1' }, etag: '"draft"' });
    const wrapper = await formView(true);
    expect(pickerDialog(wrapper).props()).toMatchObject({ modelValue: true, title: '添加原材料' });
    pickerDialog(wrapper).vm.$emit('update:modelValue', false);
    await flushPromises();
    expect(pickerDialog(wrapper).props('modelValue')).toBe(false);
    const pick = async (partition: string, confirm: string) => {
      await wrapper.get(`[data-testid="${partition}-partition"] header button`).trigger('click');
      await wrapper.get('.candidate-table tbody tr').trigger('click');
      await wrapper
        .findAll('button')
        .find(button => button.text() === confirm)!
        .trigger('click');
    };
    await pick('semi', '加入本次领料');
    const actions = wrapper.get('[data-testid="raw-partition"] .raw-actions');
    expect(actions.get('button').text()).toContain('添加原材料');
    expect(actions.get('.reference-set-field').text()).toBe('按订单把');
    await actions.get('input[aria-label="按订单"]').setValue('400');
    const pieceInput = wrapper.get<HTMLInputElement>('input[aria-label="座面裁片半成品申请数量"]');
    expect(pieceInput.element.value).toBe('800');
    expect(pieceInput.attributes('aria-invalid')).toBe('true');
    const tooltip = wrapper.get('[data-testid="semi-partition"] .quantity-input');
    await tooltip.trigger('mouseenter');
    await vi.waitFor(() => expect(document.body.textContent).toContain('需 800 片，当前可领 750 片，还差 50 片'));
    await pieceInput.setValue('750');
    expect(pieceInput.attributes('aria-invalid')).toBe('false');
    await pick('raw', '完成选择');
    expect(wrapper.get<HTMLInputElement>('input[aria-label="拉链申请数量"]').element.value).toBe('400');
    expect(pieceInput.element.value).toBe('750');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存草稿')!
      .trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        reference_set_count: 400,
        lines: [
          { requirement_id: piece.requirement_id, requested_quantity: '750' },
          { requirement_id: 'zipper', requested_quantity: '400' }
        ]
      })
    );
  });

  it('无计划参数编辑时用原单工序，显示参考套数和保存的人工数量', async () => {
    route.query = {};
    const saved = {
      ...detail(),
      product: { ...product, unit: '把' },
      plan_category: 'ASSEMBLY',
      reference_set_count: 400
    };
    saved.lines[0]!.requested_quantity = '750';
    route.params = { issueId: 'issue-1' };
    api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' });
    api.requirements.mockResolvedValue({ items: [{ ...semi, quantity_per_set: '2' }], blockers: [] });
    const wrapper = await formView(true);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="按订单"]').element.value).toBe('400');
    expect(wrapper.get<HTMLInputElement>('input[aria-label="前脚管半成品申请数量"]').element.value).toBe('750');
    await wrapper.get('input[aria-label="按订单"]').setValue('300');
    expect(wrapper.get<HTMLInputElement>('input[aria-label="前脚管半成品申请数量"]').element.value).toBe('600');
  });

  it('按套领料有一项缺单套用量时提示补填，防止保存或提交时漏掉所选材料', async () => {
    const manual = { ...semi, requirement_id: 'manual', material_name: '挂钩', quantity_per_set: null };
    api.requirements.mockResolvedValue({ items: [{ ...semi, quantity_per_set: '1' }, manual], blockers: [] });
    const wrapper = await formView(true);
    const vm = formState(wrapper);
    vm.selected[semi.requirement_id] = '';
    vm.selected.manual = '';
    await wrapper.get('input[aria-label="按订单"]').setValue('5');
    const input = wrapper.get('input[aria-label="挂钩半成品申请数量"]');
    expect(input.attributes('placeholder')).toContain('手填');
    const warning = vi.spyOn(ElMessage, 'warning');
    for (const [quantity, action] of [
      ['', '保存草稿'],
      ['0', '提交仓库审核']
    ]) {
      await input.setValue(quantity);
      await wrapper
        .findAll('button')
        .find(button => button.text() === action)!
        .trigger('click');
      expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('挂钩：请填写'));
      expect(api.create).not.toHaveBeenCalled();
    }
  });
});

it.each([
  ['material-issue-new', false],
  ['material-issue-new', true],
  ['material-issue-direct-new', true]
] as const)('%s 装配管材独立填写，车缝多色同屏按各色套数带量，保留手填数量（混选 %s）', async (name, mixed) => {
  route.name = name;
  route.query = {
    production_task_id: 'task-1',
    plan_category: 'ASSEMBLY',
    issue_scope: 'TASK_ASSEMBLY',
    workshop_id: 'workshop-1'
  };
  const colors = ['藏青', '深灰'].map((label, i) => ({ label, id: `product-${i}`, quantity_per_set: '1' }));
  api.requirements.mockResolvedValue({
    blockers: [],
    products: colors.map(({ id, label }) => ({
      ...product,
      id,
      color: label,
      quantity: id === 'product-0' ? '1800' : '3200'
    })),
    items: [
      { ...semi, part_names: ['前脚管'], quantity_per_set: '2' },
      ...colors.map(option => ({
        ...semi,
        material_name: '椅面',
        part_names: ['椅面'],
        unit: '个',
        color: option.label,
        requirement_id: option.id,
        stock_item_id: `stock-${option.id}`,
        component_kind: 'SEWN_PART',
        product_color_option: option,
        product_color_options: [option]
      }))
    ]
  });
  const view = await formView(true);
  const click = async (text: string) => {
    await view
      .findAll('button')
      .find(button => button.text() === text)!
      .trigger('click');
    await flushPromises();
  };
  const pipes = view.get('.selector-content [data-section="PIPE"]');
  const parts = view.get('.selector-content [data-section="SEWN_PART"]');
  expect(view.findAll('.candidate-table')).toHaveLength(2);
  expect(pipes.find('.color-filter').exists()).toBe(false);
  expect(parts.text()).not.toContain('前脚管');
  await pipes.get('tbody button').trigger('click');
  const picker = parts.getComponent(ElSelect);
  expect(picker.props('multiple')).toBe(true);
  expect(picker.props('modelValue')).toEqual([]);
  expect(parts.text()).toContain('请先选择产品颜色');
  picker.vm.$emit(
    'update:modelValue',
    colors.map(color => color.id)
  );
  await flushPromises();
  const rows = parts.findAll('tbody tr');
  expect(rows).toHaveLength(2);
  expect(rows[0]!.text()).toContain('藏青');
  expect(rows[1]!.text()).toContain('深灰');
  await rows[0]!.get('button').trigger('click');
  expect(pipes.get('tbody button').text()).toBe('已添加');
  if (mixed) await rows[1]!.get('button').trigger('click');
  await click('加入本次领料');
  await view.get('#issue-pipe-sets').setValue('10');
  const selected = view.get('[data-testid="semi-partition"]');
  expect(selected.findAll('.el-table')).toHaveLength(2);
  expect(selected.get('[data-section="PIPE"] tbody').text()).toContain('前脚管');
  expect(selected.get('[data-section="SEWN_PART"] tbody').text()).toContain('椅面');
  const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(input => input.element.value);
  expect(values()).toEqual(mixed ? ['20', '', ''] : ['20', '']);
  expect(selected.find('[aria-label="车缝填写颜色"]').exists()).toBe(false);
  const counts = selected.getComponent(SewingColorQuantities);
  if (mixed) {
    await counts.get('button').trigger('click');
    await flushPromises();
  }
  const inputs = counts.findAllComponents({ name: 'ElInput' }).map(item => item.get<HTMLInputElement>('input'));
  expect(inputs.map(input => input.attributes('aria-label'))).toEqual(
    mixed ? ['车缝藏青按订单数量', '车缝深灰按订单数量'] : ['车缝按订单']
  );
  if (mixed) {
    expect(inputs.map(field => field.element.closest('tr')!.cells[1]!.textContent?.trim())).toEqual(['1,800', '3,200']);
    expect(inputs[0]!.element.closest('.erp-table-editor')).not.toBeNull();
  }
  await inputs[0]!.setValue('7');
  expect(values()).toEqual(mixed ? ['20', '7', ''] : ['20', '7']);
  await selected.get('[data-section="SEWN_PART"] .quantity-input input').setValue('6');
  if (mixed) {
    expect(inputs[1]!.element.value).toBe('');
    await inputs[1]!.setValue('4');
    expect(inputs[0]!.element.value).toBe('7');
    expect(counts.text()).toContain('11 套');
  }
  await view.get('#issue-pipe-sets').setValue('8');
  expect(values()).toEqual(mixed ? ['16', '6', '4'] : ['16', '6']);
  const direct = name === 'material-issue-direct-new';
  if (direct) {
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } });
    const vm = formState(view);
    vm.form.recipient_workshop_employee_id = 'recipient-1';
    await click('出库预览');
    const preview = view.get('[data-testid="issue-live-preview"]');
    expect(preview.text()).toContain('藏青');
    expect(preview.text()).toContain('深灰');
    await click('确认出库');
    expect(api.create).not.toHaveBeenCalled();
  } else {
    api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' });
    await click('保存草稿');
    expect(api.direct).not.toHaveBeenCalled();
  }
  expect(direct ? api.direct : api.create).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({
      reference_set_count: null,
      assembly_set_counts: {
        pipe: 8,
        sewing: [
          { product_line_id: 'product-0', count: 7 },
          ...(mixed ? [{ product_line_id: 'product-1', count: 4 }] : [])
        ]
      },
      lines: [
        { requirement_id: semi.requirement_id, requested_quantity: '16' },
        { requirement_id: 'product-0', requested_quantity: '6' },
        ...(mixed ? [{ requirement_id: 'product-1', requested_quantity: '4' }] : [])
      ]
    })
  );
});

it.each(['SEWING', 'ASSEMBLY'])('%s 只按产品归属筛半成品，跨色勾选保留，管材不跟着切换', async category => {
  const sewing = category === 'SEWING';
  route.query = { production_task_id: 'task-1', plan_category: category, issue_scope: `TASK_${category}` };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: sewing ? '车缝车间' : '装配车间' }],
    recipients: []
  });
  const parts = ['红色', '蓝色'].map((label, i) => ({
    ...semi,
    requirement_id: `part-${i}`,
    product_color_option: { id: `p-${i}`, label },
    material_name: sewing ? '座面裁片' : '座面',
    color: `${label}款 · 黑色`,
    part_names: ['座面'],
    ...(sewing ? { available_stock: '0', max_issue_quantity: '0', direct_available_quantity: '50' } : {})
  }));
  const empty = {
    ...parts[0],
    requirement_id: 'empty',
    product_color_option: { id: 'empty', label: '白色' },
    available_stock: '0',
    max_issue_quantity: '0',
    direct_available_quantity: '0'
  };
  api.requirements.mockResolvedValue({
    blockers: [],
    items: sewing ? [empty, ...parts] : [...parts, { ...semi, part_names: ['前脚管'] }]
  });
  const view = await formView(true);
  if (sewing) {
    expect(pickerDialog(view).props('modelValue')).toBe(true);
    expect(view.get('[data-testid="raw-partition"]').text()).toContain('本任务暂无可选的车缝辅料');
  } else {
    await view.get('[data-testid="semi-partition"] header button').trigger('click');
  }
  const table = () =>
    view.get(sewing ? '.candidate-table tbody' : '.selector-content [data-section="SEWN_PART"] tbody');
  const colors = view.findAll('.color-filter input[type="radio"]');
  expect(colors).toHaveLength(sewing ? 3 : 0);
  const assemblyPicker = () =>
    view.get('.selector-content [data-section="SEWN_PART"] .color-filter').getComponent(ElSelect);
  if (!sewing) {
    assemblyPicker().vm.$emit('update:modelValue', ['p-0']);
    await flushPromises();
  }
  expect(table().text()).toContain('红色款 · 黑色');
  expect(table().text()).not.toContain('蓝色款');
  if (!sewing) {
    expect(table().text()).not.toContain('前脚管');
    expect(view.get('.selector-content [data-section="PIPE"]').text()).toContain('前脚管');
    expect(view.get('.selector-content [data-section="SEWN_PART"] .color-filter').text()).toContain('产品颜色');
  }
  await table().get('tr button').trigger('click');
  if (sewing) {
    await colors[0]!.setValue(true);
    expect(view.get('.candidate-table').text()).toContain('白色暂无可领的裁片');
    await colors.at(-1)!.setValue(true);
    expect(table().text()).not.toContain('红色款');
    expect(table().text()).toContain('蓝色款 · 黑色');
    await table().get('tr button').trigger('click');
    await colors.at(-2)!.setValue(true);
  } else {
    assemblyPicker().vm.$emit('update:modelValue', ['p-0', 'p-1']);
    await flushPromises();
    expect(table().text()).toContain('红色款 · 黑色');
    expect(table().text()).toContain('蓝色款 · 黑色');
    expect(view.get('.selector-content [data-section="PIPE"]').text()).toContain('前脚管');
    await table().findAll('tr button')[1]!.trigger('click');
  }
  expect(table().get('tr button').text()).toBe('已添加');
  await view
    .findAll('button')
    .find(b => b.text() === '加入本次领料')!
    .trigger('click');
  const chosen = view.findAll('[data-testid="semi-partition"] tbody tr');
  expect(chosen).toHaveLength(2);
  expect(chosen[0]!.text()).toContain('红色款 · 黑色');
  expect(chosen[1]!.text()).toContain('蓝色款 · 黑色');
  if (!sewing) {
    const open = () => view.get('[data-testid="semi-partition"] header button').trigger('click');
    await open();
    expect(assemblyPicker().props('modelValue')).toEqual(['p-0', 'p-1']);
    assemblyPicker().vm.$emit('update:modelValue', ['p-1']);
    await flushPromises();
    expect(table().text()).not.toContain('红色款');
    expect(table().get('tr button').text()).toBe('已添加');
    pickerDialog(view).vm.$emit('update:modelValue', false);
    await flushPromises();
    await open();
    expect(assemblyPicker().props('modelValue')).toEqual(['p-0', 'p-1']);
    assemblyPicker().vm.$emit('update:modelValue', ['p-1']);
    await flushPromises();
    await view
      .findAll('button')
      .find(b => b.text() === '加入本次领料')!
      .trigger('click');
    const remaining = view.get('[data-testid="semi-partition"]');
    expect(remaining.findAll('tbody tr')).toHaveLength(1);
    expect(remaining.get('tbody tr').text()).toContain('蓝色款 · 黑色');
  }
});

function setupSewingColors() {
  route.query = { production_task_id: 'task-1', plan_category: 'SEWING', issue_scope: 'TASK_SEWING' };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '车缝车间' }],
    recipients: []
  });
  const navy = { id: 'navy', label: '藏青', quantity_per_set: '5.95' };
  const grey = { id: 'grey', label: '深灰', quantity_per_set: '5.95' };
  const raw = {
    ...semi,
    line_type: 'RAW',
    section_code: 'AUXILIARY',
    unit: '米',
    quantity_per_set: null,
    available_stock: '3000',
    order_remaining: '3000',
    max_issue_quantity: '3000'
  };
  api.requirements.mockResolvedValue({
    blockers: [],
    products: [navy, grey].map(o => ({ ...product, id: o.id, color: o.label, unit: '张' })),
    items: [
      {
        ...raw,
        requirement_id: '29',
        stock_item_id: 'pool-29',
        material_name: '包边带',
        color: '#29',
        product_color_options: [navy]
      },
      {
        ...raw,
        requirement_id: '32',
        stock_item_id: 'pool-32',
        material_name: '包边带',
        color: '#32',
        product_color_options: [grey]
      },
      {
        ...raw,
        requirement_id: 'rope',
        material_name: '袋口绳',
        color: '黑色',
        product_color_options: [
          { ...navy, quantity_per_set: '0.71' },
          { ...grey, quantity_per_set: '0.82' }
        ]
      },
      ...[navy, grey].map(o => ({
        ...semi,
        requirement_id: o.id,
        stock_item_id: `pool-${o.id}`,
        material_name: '管套',
        part_names: ['管套'],
        unit: '片',
        available_stock: '500',
        order_remaining: '500',
        max_issue_quantity: '500',
        color: `${o.label}款 · 白色`,
        quantity_per_set: null,
        product_color_option: o,
        product_color_options: [{ ...o, quantity_per_set: '2' }]
      }))
    ]
  });
}

it('车缝按产品色选择辅料后直接选同色裁片，套数只使用当前产品单耗，取消不换色', async () => {
  setupSewingColors();
  const view = await formView(true);
  const choose = async (id: string) => {
    view.get('.color-filter').getComponent(ElSelect).vm.$emit('update:modelValue', [id]);
    await flushPromises();
  };
  expect(view.get('.candidate-table').text()).toContain('请先选择产品颜色');
  await choose('navy');
  expect(view.get('.candidate-table').text()).toContain('#29');
  expect(view.get('.candidate-table').text()).not.toContain('#32');
  for (const row of view.findAll('[data-material-name]')) await row.trigger('click');
  await view
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  expect(pickerDialog(view).props()).toMatchObject({ modelValue: true, title: '添加裁片' });
  expect(view.get('.picker-tip').text()).toBe('辅料 2 项 · 裁片 0 项');
  expect(view.get('.candidate-table').text()).toContain('藏青款 · 白色');
  expect(view.get('.candidate-table').text()).not.toContain('深灰款');
  await view.get('.candidate-table tbody tr button').trigger('click');
  expect(view.get('.picker-tip').text()).toBe('辅料 2 项 · 裁片 1 项');
  await view
    .findAll('button')
    .find(b => b.text() === '加入本次领料')!
    .trigger('click');
  await view.get('input[aria-label="按订单"]').setValue('100');
  const quantities = () => view.findAll<HTMLInputElement>('.quantity-input input').map(input => input.element.value);
  expect(quantities()).toEqual(['595', '71', '']);
  await view.get('input[aria-label="裁片按订单"]').setValue('100');
  expect(quantities()).toEqual(['595', '71', '200']);
  await view.get('[data-testid="raw-partition"] header button').trigger('click');
  await choose('grey');
  expect(view.get('.candidate-table').text()).toContain('#32');
  pickerDialog(view).vm.$emit('update:modelValue', false);
  await flushPromises();
  expect(quantities()).toEqual(['595', '71', '200']);
  expect(view.get('.reference-set-field').text()).toContain('藏青');
});

it.each(['material-issue-new', 'material-issue-direct-new'])(
  '%s 车缝多色同款裁片只选一行，辅料和裁片各自按颜色填张数',
  async name => {
    setupSewingColors();
    route.name = name;
    route.query.workshop_id = 'workshop-1';
    const view = await formView(true);
    const picker = view.get('.color-filter').getComponent(ElSelect);
    expect(picker.props('multiple')).toBe(true);
    expect(view.get('.selector-content').findComponent(SewingColorQuantities).exists()).toBe(false);
    picker.vm.$emit('update:modelValue', ['navy', 'grey']);
    await flushPromises();
    expect(view.findAll('[data-material-name]')).toHaveLength(3);
    for (const row of view.findAll('[data-material-name]')) await row.trigger('click');
    await view
      .findAll('button')
      .find(b => b.text() === '完成选择')!
      .trigger('click');
    expect(view.findAll('.candidate-table tbody tr')).toHaveLength(1);
    expect(view.get('.candidate-table .plan-colors').text()).toContain('+1');
    expect(view.get('.candidate-table .plan-colors').attributes('aria-label')).toContain('藏青款');
    expect(view.get('.candidate-table .plan-colors').attributes('aria-label')).toContain('深灰款');
    await view.get('.candidate-table tbody tr button').trigger('click');
    await view
      .findAll('button')
      .find(b => b.text() === '加入本次领料')!
      .trigger('click');
    const vm = formState(view);
    expect(vm.selected).toEqual({ '29': '', '32': '', rope: '', navy: '', grey: '' });
    const summary = view.get('[data-testid="raw-partition"]').getComponent(SewingColorQuantities);
    await summary.get('button').trigger('click');
    await flushPromises();
    const inputs = summary.findAllComponents({ name: 'ElInput' });
    expect(inputs.map(input => input.get('input').attributes('aria-label'))).toEqual([
      '辅料藏青按订单数量',
      '辅料深灰按订单数量'
    ]);
    await inputs[0]!.get('input').setValue('100');
    expect(vm.selected.rope).toBe('');
    await inputs[1]!.get('input').setValue('50');
    expect(vm.selected).toEqual({ '29': '595', '32': '297.5', rope: '112', navy: '', grey: '' });
    const pieces = view.get('[data-testid="semi-partition"]').getComponent(SewingColorQuantities);
    await pieces.get('button').trigger('click');
    await flushPromises();
    const pieceInputs = pieces.findAllComponents({ name: 'ElInput' });
    await pieceInputs[0]!.get('input').setValue('60');
    await pieceInputs[1]!.get('input').setValue('30');
    expect(vm.selected).toEqual({ '29': '595', '32': '297.5', rope: '112', navy: '120', grey: '60' });
    expect(vm.payload().sewing_piece_set_counts).toEqual([
      { product_line_id: 'navy', count: 60 },
      { product_line_id: 'grey', count: 30 }
    ]);
    expect(vm.payload().lines).toHaveLength(5);
    expect(vm.payload().sewing_set_counts).toEqual([
      { product_line_id: 'navy', count: 100 },
      { product_line_id: 'grey', count: 50 }
    ]);
    expect(vm.payload().reference_set_count).toBeNull();
    vm.selected.navy = '191';
    expect(summary.text()).toContain('150 张');
    await inputs[1]!.get('input').setValue('60');
    await flushPromises();
    expect(vm.selected).toEqual({ '29': '595', '32': '357', rope: '120.2', navy: '191', grey: '60' });
    await view.get('[data-testid="raw-partition"] header button').trigger('click');
    expect(picker.props('modelValue')).toEqual(['navy', 'grey']);
    picker.vm.$emit('update:modelValue', ['grey']);
    await flushPromises();
    await view
      .findAll('button')
      .find(b => b.text() === '完成选择')!
      .trigger('click');
    expect(vm.selected).toEqual({ '32': '357', rope: '49.2', navy: '191', grey: '60' });
    expect(vm.payload().sewing_set_counts).toEqual([{ product_line_id: 'grey', count: 60 }]);
    await view
      .findAll('button')
      .find(b => b.text() === '加入本次领料')!
      .trigger('click');
    await view.get('[data-testid="semi-partition"] tbody tr .el-button').trigger('click');
    expect(view.get<HTMLInputElement>('input[aria-label="裁片按订单"]').element.value).toBe('30');
    expect(vm.payload().sewing_piece_set_counts).toEqual([{ product_line_id: 'grey', count: 30 }]);
    expect(vm.payload().sewing_set_counts).toEqual([{ product_line_id: 'grey', count: 60 }]);
  }
);

it('车缝草稿还原分色张数，保留手调的共用辅料实领数', async () => {
  setupSewingColors();
  route.query = {};
  const saved = {
    ...detail(),
    issue_scope: 'TASK_SEWING',
    plan_category: 'SEWING',
    reference_set_count: null,
    sewing_set_counts: [
      { product_line_id: 'navy', label: '藏青', count: 100 },
      { product_line_id: 'grey', label: '深灰', count: 50 }
    ],
    lines: [
      {
        ...detail().lines[0]!,
        requirement_id: 'rope',
        material_name: '袋口绳',
        line_type: 'RAW' as const,
        section_code: 'AUXILIARY',
        unit: '米',
        requested_quantity: '120'
      }
    ]
  };
  route.params = { issueId: 'issue-1' };
  api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' });
  const view = await formView(true);
  const vm = formState(view);
  expect(view.get('.reference-set-field').text()).toContain('150 张');
  expect(vm.payload().lines).toEqual([{ requirement_id: 'rope', requested_quantity: '120' }]);
  await view.get('[data-testid="raw-partition"] header button').trigger('click');
  expect(view.get('.color-filter').getComponent(ElSelect).props('modelValue')).toEqual(['navy', 'grey']);
  await view
    .findAll('button')
    .find(b => b.text() === '完成选择')!
    .trigger('click');
  expect(vm.selected.rope).toBe('120');
});

it('车缝详情和再次编辑分开还原辅料和裁片张数，原实领不重算', async () => {
  setupSewingColors();
  route.query = {};
  const line = detail().lines[0]!;
  const saved = {
    ...detail(),
    issue_scope: 'TASK_SEWING',
    plan_category: 'SEWING',
    reference_set_count: null,
    sewing_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 50 }],
    sewing_piece_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 30 }],
    lines: [
      {
        ...line,
        requirement_id: 'rope',
        material_name: '袋口绳',
        line_type: 'RAW' as const,
        section_code: 'AUXILIARY',
        unit: '米',
        requested_quantity: '42'
      },
      { ...line, id: 'line-2', requirement_id: 'grey', material_name: '管套', unit: '片', requested_quantity: '58' }
    ]
  };
  route.params = { issueId: 'issue-1' };
  api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' });
  const view = await formView(true);
  expect(view.get<HTMLInputElement>('input[aria-label="按订单"]').element.value).toBe('50');
  expect(view.get<HTMLInputElement>('input[aria-label="裁片按订单"]').element.value).toBe('30');
  expect(formState(view).selected).toEqual({ rope: '42', grey: '58' });
});
