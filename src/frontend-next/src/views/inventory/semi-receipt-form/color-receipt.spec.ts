import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElDatePicker, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReceiptPreview } from '@/types/internalReceipt';
import DirectSemiReceiptPicker from '../DirectSemiReceiptPicker.vue';
import InternalSemiReceiptView from './modules/color-receipt.vue';
import ScheduledSemiReceiptView from './modules/scheduled-receipt.vue';

const identity = vi.hoisted(() => ({
  user: { id: 7 },
  initialized: true,
  identityReady: true,
  identityGeneration: 0,
  identityRequestGeneration: 0
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => identity }));
const api = vi.hoisted(() => ({
  preview: vi.fn(),
  confirm: vi.fn(),
  plans: vi.fn(),
  directOptions: vi.fn(),
  push: vi.fn()
}));
vi.mock('@/api/productionScheduling', () => ({ fetchScheduleItems: api.plans }));
const route = vi.hoisted(() => ({ query: { schedule_product_id: 'plan-1', plan_category: 'SEWING' } }));
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ push: api.push, back: vi.fn() })
}));
vi.mock('@/api/internalReceipts', () => ({
  fetchReceiptPreview: api.preview,
  fetchDirectReceiptOptions: api.directOptions,
  confirmInternalReceipt: api.confirm
}));

const preview: ReceiptPreview = {
  schedule_product_id: 'plan-1',
  plan_category: 'SEWING',
  etag: '"receipt-1"',
  production_order: 'HT-001',
  product: '折叠椅',
  order_quantity: '100',
  actor: '仓管员',
  receipt_date: '2026-09-29',
  excluded: [],
  zones: [{ id: 'zone-1', warehouse: '半成品仓', name: '一楼' }],
  lines: [
    {
      bom_line_id: 'line-1',
      component_key: 'part-1',
      usage: '1',
      stage: '车缝完成',
      required: '100',
      received: '0',
      can_receive: '100',
      input_remaining: '100',
      input_supported: '100',
      attributes: {
        part_name: '椅套',
        category: '裁片',
        material: '涤纶',
        specification: '600D',
        color: '黑色',
        unit_name: '套'
      }
    },
    {
      bom_line_id: 'line-2',
      component_key: 'part-2',
      usage: '1',
      stage: '车缝完成',
      required: '100',
      received: '0',
      can_receive: '100',
      input_remaining: '100',
      input_supported: '100',
      attributes: {
        part_name: '靠背套',
        category: '裁片',
        material: '涤纶',
        specification: '600D',
        color: '黑色',
        unit_name: '套'
      }
    },
    {
      bom_line_id: 'line-3',
      component_key: 'part-3',
      usage: '1',
      stage: '车缝完成',
      required: '100',
      received: '0',
      can_receive: '100',
      input_remaining: '100',
      input_supported: '100',
      attributes: {
        part_name: '座套',
        category: '裁片',
        material: '涤纶',
        specification: '600D',
        color: '黑色',
        unit_name: '套'
      }
    }
  ]
};

const wrappers: ReturnType<typeof mount>[] = [];
const singleCount = '.d1-fields .d1-set-input input[aria-label="订单套数"]';

beforeEach(() => {
  vi.resetAllMocks();
  Object.assign(identity, {
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0
  });
  route.query = { schedule_product_id: 'plan-1', plan_category: 'SEWING' };
  sessionStorage.clear();
  api.preview.mockResolvedValue(structuredClone(preview));
  api.confirm.mockResolvedValue({ receipt_number: 'RK-001' });
});
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

describe('在入库填写页按实际款色选择排产产品', () => {
  const host = document.createElement('div');
  beforeEach(() => {
    document.body.appendChild(host);
  });
  afterEach(() => host.remove());
  const plans = ['藏青', '深灰'].map((color, i) => ({
    id: `plan-${i + 1}`,
    schedule_id: 'pc',
    task_number: 'HT-001',
    line_number: i + 1,
    product: { product_name: '折叠椅', color_name: color },
    planned_quantity: i ? 3200 : 1800,
    unit_name: '张',
    production_task_status: 'IN_PRODUCTION'
  }));
  async function selectColors(view: ReturnType<typeof mount>, ...ids: string[]) {
    const select = view.getComponent(ElSelect);
    expect(select.props('multiple')).toBe(true);
    select.vm.$emit('change', ids);
    select.vm.$emit('visible-change', false);
    await flushPromises();
  }
  const count = (color: string) =>
    new DOMWrapper(document.body).get<HTMLInputElement>(`input[aria-label="${color}订单套数"]`);
  it.each(['METAL', 'CUTTING', 'SEWING'] as const)(
    '仓库按任务检索后打开 %s，金工多款整单，裁剪车缝按排产选色',
    async category => {
      api.directOptions.mockResolvedValue([
        {
          id: 'task',
          task_number: 'HT-001',
          choices: [{ plan_category: category, schedule_id: 'pc', products: plans }]
        }
      ]);
      const view = mount(DirectSemiReceiptPicker, {
        props: { modelValue: true },
        global: { plugins: [ElementPlus], stubs: { AppWindowDialog: { template: '<div><slot /></div>' } } }
      });
      wrappers.push(view);
      await flushPromises();
      const select = view.getComponent(ElSelect);
      await select.props('remoteMethod')?.(' HT-001 ');
      expect(api.directOptions).toHaveBeenLastCalledWith({ search: 'HT-001' });
      select.vm.$emit('change', 'task');
      await flushPromises();
      await view.get('button.el-button--primary').trigger('click');
      expect(api.push).toHaveBeenCalledWith({
        name: 'direct-semi-receipt',
        query: {
          plan_category: category,
          ...(category === 'METAL' ? { production_task_id: 'task' } : { schedule_id: 'pc' })
        }
      });
    }
  );
  it.each(['CUTTING', 'SEWING'] as const)(
    '%s 车缝只选一次库区，裁剪逐色选，缺库区禁止提交，回执不明按原编号核对',
    async category => {
      sessionStorage.setItem(`internal-receipt-pending:plan-1:${category}:user:7`, '车间未确认');
      api.directOptions.mockResolvedValue([
        { choices: [{ schedule_id: 'pc', plan_category: category, products: plans }] }
      ]);
      api.preview.mockImplementation(async (id: string) => ({
        ...preview,
        schedule_product_id: id,
        plan_category: category,
        etag: `"${id}"`,
        zones: [
          { id: 'z1', warehouse_id: 'w1', warehouse: '布面仓', name: '一楼' },
          { id: 'z2', warehouse_id: 'w1', warehouse: '布面仓', name: '二楼' }
        ],
        lines: [{ ...preview.lines[0], bom_line_id: `part-${id}` }]
      }));
      const view = mount(ScheduledSemiReceiptView, {
        attachTo: host,
        props: { scheduleId: 'pc', category, warehouseDirect: true },
        global: { plugins: [ElementPlus] }
      });
      wrappers.push(view);
      await flushPromises();
      expect(api.plans).not.toHaveBeenCalled();
      expect(api.directOptions).toHaveBeenCalledWith({ schedule_id: 'pc' });
      expect(api.preview).not.toHaveBeenCalled();
      await selectColors(view, 'plan-1', 'plan-2');
      expect(view.get('h1').text()).toBe(category === 'SEWING' ? '车缝直接入库' : '裁剪直接入库');
      const quantities = view.findAll('.d1-lines tbody input');
      const zones = view.findAllComponents(ElSelect).filter(field => field.props('ariaLabel') === '入库库区');
      expect(quantities).toHaveLength(2);
      const sewing = category === 'SEWING';
      expect(zones).toHaveLength(sewing ? 1 : 2);
      expect(view.findAllComponents(ElSelect).filter(field => field.props('ariaLabel') === '入库仓库')).toHaveLength(
        zones.length
      );
      for (const i of [1, 2]) {
        expect(api.preview).toHaveBeenCalledWith(`plan-${i}`, category, true);
        await quantities[i - 1]!.setValue(String(i));
        expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
        // 车缝统一选一次库区，等第二色填完再选
        if (!sewing || i === 2) {
          const zone = zones[sewing ? 0 : i - 1]!;
          expect(zone.props('disabled')).toBe(false);
          zone.vm.$emit('update:modelValue', `z${i}`);
          await flushPromises();
        }
      }
      const submit = view.get('.footer-actions .el-button--primary');
      expect(submit.text()).toBe('确认入库');
      expect(submit.attributes('disabled')).toBeUndefined();
      api.confirm
        .mockRejectedValueOnce(new Error('断网'))
        .mockResolvedValueOnce({ status: 'CONFIRMED', receipt_number: 'RK-1、RK-2' });
      await submit.trigger('click');
      await flushPromises();
      expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({
          schedule_product_id: 'plan-1',
          plan_category: category,
          zone_id: sewing ? 'z2' : 'z1',
          lines: [{ bom_line_id: 'part-plan-1', quantity: '1' }],
          other_products: [
            {
              schedule_product_id: 'plan-2',
              etag: '"plan-2"',
              remark: '',
              zone_id: 'z2',
              lines: [{ bom_line_id: 'part-plan-2', quantity: '2' }]
            }
          ]
        }),
        '"plan-1"',
        true
      );
      const key = `direct-receipt-pending:plan-1:${category}:user:7`;
      expect(sessionStorage.getItem(key)).toContain('z2');
      expect(api.push).not.toHaveBeenCalled();
      await submit.trigger('click');
      await flushPromises();
      expect(api.confirm.mock.calls[1]).toEqual(api.confirm.mock.calls[0]);
      expect(api.push).toHaveBeenCalledWith({ name: 'semi-receipt-records' });
      expect(sessionStorage.getItem(key)).toBeNull();
      expect(sessionStorage.getItem(`internal-receipt-pending:plan-1:${category}:user:7`)).toBe('车间未确认');
    }
  );
  it('车缝增选颜色时只保留共同库区，增选前填写的数量不变', async () => {
    const zones = [
      { id: 'a', warehouse_id: 'w', warehouse: '半成品仓', name: '一区' },
      { id: 'b', warehouse_id: 'w', warehouse: '半成品仓', name: '二区' }
    ];
    api.preview.mockImplementation(async (id: string) => ({
      ...preview,
      schedule_product_id: id,
      zones: id === 'plan-1' ? zones : zones.slice(1)
    }));
    const view = mount(InternalSemiReceiptView, {
      attachTo: host,
      props: {
        sourceId: '',
        category: 'SEWING',
        warehouseDirect: true,
        choices: plans
      },
      global: { plugins: [ElementPlus] }
    });
    wrappers.push(view);
    await flushPromises();
    await selectColors(view, 'plan-1');
    const zone = () => view.findAllComponents(ElSelect).find(s => s.props('ariaLabel') === '入库库区')!;
    zone().vm.$emit('update:modelValue', 'a');
    await view.get('.d1-lines tbody input').setValue('9');
    await selectColors(view, 'plan-1', 'plan-2');
    expect(zone().props('modelValue')).toBe('b');
    expect(view.get<HTMLInputElement>('.d1-lines tbody input').element.value).toBe('9');
    await view.findAll('.d1-lines tbody input')[3]!.setValue('5');
    await view.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm.mock.calls[0]![0]).toMatchObject({ zone_id: 'b', other_products: [{ zone_id: 'b' }] });
  });
  async function open(category: 'CUTTING' | 'SEWING', data = plans) {
    api.plans.mockResolvedValue({ data });
    api.preview.mockImplementation(async (id: string) => ({
      ...preview,
      schedule_product_id: id,
      plan_category: category,
      etag: `"${id}"`,
      lines: [{ ...preview.lines[0], bom_line_id: `part-${id}` }]
    }));
    const view = mount(ScheduledSemiReceiptView, {
      attachTo: host,
      props: { scheduleId: 'pc', category },
      global: { plugins: [ElementPlus] }
    });
    wrappers.push(view);
    await flushPromises();
    return view;
  }
  it.each(['CUTTING', 'SEWING'] as const)(
    '%s 多色不预选，增选和重新勾选保留各自套数、实数和备注，一次提交两色和各自版本',
    async category => {
      const view = await open(category);
      expect(api.plans).toHaveBeenCalledWith({ category, schedule_id: 'pc', page_by: 'task' });
      expect(view.get('h1').text()).toBe(category === 'CUTTING' ? '裁片入库' : '车缝入库');
      expect(api.preview).not.toHaveBeenCalled();
      expect(view.get('.footer-bar .el-button--primary').attributes('disabled')).toBeDefined();
      const color = view.get('input[aria-label="入库颜色"]');
      expect(document.activeElement).toBe(color.element);
      expect(color.attributes('aria-expanded')).toBe('true');
      expect(view.find('.d1-workspace h2').exists()).toBe(false);
      expect(view.text()).not.toContain('按 BOM 中各项需求登记');
      expect(view.get('.d1-fields .d1-refresh').text()).toBe('刷新');
      expect(view.get('.footer-bar textarea[aria-label="入库备注"]').attributes('rows')).toBe('2');
      document
        .getElementById(color.attributes('aria-controls')!)!
        .querySelector<HTMLElement>('[role="option"]')!
        .click();
      await flushPromises();
      expect(color.attributes('aria-expanded')).toBe('true');
      await color.trigger('keydown', { key: 'Escape', code: 'Escape' });
      await flushPromises();
      expect(api.preview).toHaveBeenCalledWith('plan-1', category);
      expect(view.find('.d1-lines th input, .d1-lines th .color-count-trigger').exists()).toBe(false);
      expect(document.activeElement).toBe(view.get(singleCount).element);
      await view.get(singleCount).setValue('3');
      expect(view.get<HTMLInputElement>('.d1-lines tbody input').element.value).toBe('3');
      await view.get('textarea').setValue('藏青备注');
      await selectColors(view, 'plan-1', 'plan-2');
      expect(api.preview).toHaveBeenLastCalledWith('plan-2', category);
      expect(view.find('.d1-fields .color-count-trigger').exists()).toBe(true);
      expect(view.find('.d1-lines th input, .d1-lines th .color-count-trigger').exists()).toBe(false);
      await vi.waitFor(() => expect(document.activeElement).toBe(count('深灰').element));
      expect(count('藏青').element.value).toBe('3');
      expect(count('深灰').element.value).toBe('');
      const quantities = () => view.findAll<HTMLInputElement>('.d1-lines tbody input');
      expect(quantities().map(input => input.element.value)).toEqual(['3', '']);
      expect(view.get('.d1-lines thead').text()).toContain('产品颜色');
      const remarkColor = view.findAllComponents(ElSelect).find(field => field.props('ariaLabel') === '备注颜色')!;
      remarkColor.vm.$emit('update:modelValue', 'plan-2');
      await flushPromises();
      expect(view.get<HTMLTextAreaElement>('textarea').element.value).toBe('');
      await view.get('textarea').setValue('深灰备注');
      await quantities()[1]!.setValue('7');
      await selectColors(view, 'plan-1');
      expect(view.get<HTMLInputElement>(singleCount).element.value).toBe('3');
      expect(view.get<HTMLInputElement>('.d1-lines tbody input').element.value).toBe('3');
      expect(view.get<HTMLTextAreaElement>('textarea').element.value).toBe('藏青备注');
      await selectColors(view, 'plan-2', 'plan-1');
      expect(view.get('.footer-bar').text()).toContain('已填 2 / 2');
      expect(view.get('.footer-bar').text()).toContain('10 套');
      expect(quantities().map(input => input.element.value)).toEqual(['7', '3']);
      await view.get('.footer-bar .el-button--primary').trigger('click');
      await flushPromises();
      expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({
          schedule_product_id: 'plan-2',
          plan_category: category,
          remark: '深灰备注',
          lines: [{ bom_line_id: 'part-plan-2', quantity: '7' }],
          other_products: [
            {
              schedule_product_id: 'plan-1',
              etag: '"plan-1"',
              remark: '藏青备注',
              lines: [{ bom_line_id: 'part-plan-1', quantity: '3' }]
            }
          ]
        }),
        '"plan-2"'
      );
      expect(view.get('.footer-bar').text()).toContain('已填 0 / 2');
    }
  );
  it('首色空白时仍能校验并提交已填色，结果不明时原编号保存在实际提交色', async () => {
    const view = await open('SEWING');
    await selectColors(view, 'plan-1');
    await view.get(singleCount).setValue('101');
    await selectColors(view, 'plan-2', 'plan-1');
    expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
    expect(view.get('.footer-bar').text()).toContain('藏青');
    await view.findAll('.d1-lines tbody input')[1]!.setValue('6');
    api.confirm.mockRejectedValueOnce(new Error('断网'));
    await view.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        schedule_product_id: 'plan-1',
        lines: [{ bom_line_id: 'part-plan-1', quantity: '6' }]
      }),
      '"plan-1"'
    );
    expect(api.confirm.mock.calls[0]![0]).not.toHaveProperty('other_products');
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).toContain('part-plan-1');
    expect(sessionStorage.getItem('internal-receipt-pending:plan-2:SEWING:user:7')).toBeNull();
  });
  it('增选颜色预览失败时不能提交，取消失败色不清除原有手填数', async () => {
    const view = await open('SEWING');
    await selectColors(view, 'plan-1');
    await view.get(singleCount).setValue('30');
    await view.get('.d1-lines tbody input').setValue('29');
    api.preview.mockRejectedValueOnce(new AxiosError('断网'));
    await selectColors(view, 'plan-1', 'plan-2');
    expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
    await selectColors(view, 'plan-1');
    expect(view.get<HTMLInputElement>(singleCount).element.value).toBe('30');
    expect(view.get<HTMLInputElement>('.d1-lines tbody input').element.value).toBe('29');
    expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeUndefined();
    expect(api.confirm).not.toHaveBeenCalled();
  });
  it('车缝同 BOM 行按产品色独立计算，取消勾选的超量色不计入合计、校验或提交', async () => {
    const view = await open('SEWING');
    api.preview.mockImplementation(async (id: string) => ({
      ...preview,
      schedule_product_id: id,
      etag: `"${id}"`,
      order_quantity: id === 'plan-1' ? '2500' : '4500',
      lines: [{ ...preview.lines[0], usage: id === 'plan-1' ? '2' : '1' }]
    }));
    await selectColors(view, 'plan-1', 'plan-2');
    await vi.waitFor(() => expect(document.activeElement).toBe(count('藏青').element));
    const table = new DOMWrapper(count('藏青').element.closest('.color-quantities')!);
    expect(table.findAll('th .cell').map(cell => cell.text())).toEqual(['产品颜色', '订单套数', '本次填写']);
    expect(table.findAll('tbody tr').map(row => row.findAll('td')[1]!.text())).toEqual(['2,500', '4,500']);
    await count('藏青').setValue('60');
    await count('藏青').trigger('keydown', { key: 'Enter' });
    expect(document.activeElement).toBe(count('深灰').element);
    await count('深灰').setValue('25');
    const quantities = () => view.findAll<HTMLInputElement>('.d1-lines tbody input');
    expect(quantities().map(input => input.element.value)).toEqual(['120', '25']);
    expect(quantities()[0]!.attributes('aria-description')).toBe('最多 100 套');
    const submit = view.get('.footer-actions .el-button--primary');
    expect(submit.attributes('disabled')).toBeDefined();
    await quantities()[1]!.setValue('24');
    await selectColors(view, 'plan-2');
    expect(quantities().map(input => input.element.value)).toEqual(['24']);
    expect(view.get('.footer-bar').text()).toContain('24 套');
    expect(submit.attributes('disabled')).toBeUndefined();
    await submit.trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        schedule_product_id: 'plan-2',
        lines: [{ bom_line_id: 'line-1', quantity: '24' }]
      }),
      '"plan-2"'
    );
    expect(api.confirm.mock.calls[0]![0]).not.toHaveProperty('other_products');
  });
  it('裁剪两色同款只选一次裁片，分别按各色用量填写，手改实数不被其他色覆盖', async () => {
    const view = await open('CUTTING');
    api.preview.mockImplementation(async (id: string) => ({
      ...preview,
      schedule_product_id: id,
      plan_category: 'CUTTING',
      etag: `"${id}"`,
      lines: preview.lines.slice(0, 2).map((line, index) => ({
        ...line,
        parent_part_name: '椅面',
        bom_line_id: `${id}-${index}`,
        unit: '片',
        stage: '裁剪',
        usage: id === 'plan-1' ? '2' : '3',
        attributes: { ...line.attributes, part_name: index ? '背贴' : '管套', color: id === 'plan-1' ? '藏青' : '深灰' }
      }))
    }));
    await selectColors(view, 'plan-1', 'plan-2');
    expect(view.findAll('.print-piece-options button')).toHaveLength(2);
    await view.get('button[aria-label="椅面 · 管套"]').trigger('click');
    expect(view.get('.print-piece-picker header').text()).toContain('已选 1 项');
    await view.get('.print-piece-picker footer .el-button--primary').trigger('click');
    await vi.waitFor(() => expect(document.activeElement).toBe(count('藏青').element));
    await count('藏青').setValue('10');
    await count('深灰').setValue('20');
    const quantities = view.findAll<HTMLInputElement>('.d1-lines tbody input');
    expect(quantities.map(input => input.element.value)).toEqual(['20', '60']);
    await quantities[0]!.setValue('19');
    await count('深灰').setValue('15');
    expect(quantities.map(input => input.element.value)).toEqual(['19', '45']);
    expect(view.get('.footer-bar').text()).toContain('64 片');
    await view.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        schedule_product_id: 'plan-1',
        plan_category: 'CUTTING',
        lines: [{ bom_line_id: 'plan-1-0', quantity: '19' }],
        other_products: [
          {
            schedule_product_id: 'plan-2',
            etag: '"plan-2"',
            remark: '',
            lines: [{ bom_line_id: 'plan-2-0', quantity: '45' }]
          }
        ]
      }),
      '"plan-1"'
    );
  });
  it('车缝只有一款有本厂分工时自动带入，排除其他排产单', async () => {
    api.preview.mockResolvedValueOnce({
      ...preview,
      schedule_product_id: 'plan-2',
      lines: [{ ...preview.lines[0], can_receive: '0' }, preview.lines[1]]
    });
    const view = await open('SEWING', [
      { ...plans[0]!, planned_quantity: 0 },
      plans[1]!,
      { ...plans[0]!, schedule_id: 'other' }
    ]);
    expect(api.preview).toHaveBeenCalledExactlyOnceWith('plan-2', 'SEWING');
    expect(view.getComponent(ElSelect).props('disabled')).toBe(true);
    expect(view.get('input[aria-label="入库颜色"]').attributes('aria-expanded')).toBe('false');
    const sets = view.get(singleCount);
    expect(document.activeElement).toBe(sets.element);
    await sets.trigger('keydown', { key: 'ArrowDown' });
    expect(document.activeElement).toBe(view.get('input[aria-label="靠背套本次入库"]').element);
  });
  it('暂停时仍只对本人的原色原编号开放核对', async () => {
    const original = {
      etag: '"old"',
      payload: {
        request_id: 'request-1',
        schedule_product_id: 'plan-2',
        plan_category: 'CUTTING',
        receipt_date: '2026-09-29',
        remark: '',
        lines: [{ bom_line_id: 'part-plan-2', quantity: '4' }]
      }
    };
    sessionStorage.setItem('internal-receipt-pending:plan-1:CUTTING:user:8', 'other');
    sessionStorage.setItem('internal-receipt-pending:plan-2:CUTTING:user:7', JSON.stringify(original));
    const view = await open(
      'CUTTING',
      plans.map(row => ({ ...row, production_task_status: 'PAUSED' }))
    );
    expect(api.preview).toHaveBeenCalledExactlyOnceWith('plan-2', 'CUTTING');
    expect(view.getComponent(ElSelect).props('disabled')).toBe(true);
    expect(view.get('input[aria-label="入库颜色"]').attributes('aria-expanded')).toBe('false');
    expect(view.get('.footer-bar textarea').attributes('disabled')).toBeDefined();
    expect(view.text()).toContain('核对本次提交');
    await view.get('.footer-bar .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(original.payload, original.etag);
  });
});

describe('车缝半成品入库', () => {
  it('不同部位单位分开汇总，不计算成套', async () => {
    const data = structuredClone(preview);
    data.lines[0]!.unit = '个';
    data.lines[1]!.unit = '件';
    api.preview.mockResolvedValueOnce(data);
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('2');
    await wrapper.get('input[aria-label="靠背套本次入库"]').setValue('3');
    expect(wrapper.get('.footer-bar').text()).toContain('2 个、3 件');
    expect(wrapper.get('.footer-bar').text()).not.toContain('5 套');
  });
  it('裁剪按行单位汇总，不选库区也能提交待仓库确认', async () => {
    route.query.plan_category = 'CUTTING';
    const data = structuredClone(preview);
    data.plan_category = 'CUTTING';
    data.zones = [];
    data.lines.forEach((line, index) => {
      line.unit = ['件', '片', '个'][index]!;
      line.attributes.unit_name = line.unit;
    });
    api.preview.mockResolvedValueOnce(data);
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    expect(wrapper.text()).toContain('厂内裁剪');
    expect(wrapper.find('[aria-label="库区"]').exists()).toBe(false);
    expect(wrapper.find('.d1-lines tbody input').exists()).toBe(false);
    expect(wrapper.findAll('.print-piece-options [aria-pressed=false]')).toHaveLength(3);
    await wrapper.get('button[aria-label="椅套"]').trigger('click');
    await wrapper.get('button[aria-label="靠背套"]').trigger('click');
    await wrapper.get('.print-piece-picker footer .el-button--primary').trigger('click');
    expect(wrapper.findAll('.d1-lines tbody input')).toHaveLength(2);
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('7');
    await wrapper.get('input[aria-label="靠背套本次入库"]').setValue('3');
    expect(wrapper.get('.footer-bar').text()).toContain('7 件、3 片');
    expect(wrapper.get('.footer-bar').text()).not.toContain('10 片');
    await (wrapper.vm as any).submit();
    expect(api.confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        plan_category: 'CUTTING',
        lines: [
          { bom_line_id: 'line-1', quantity: '7' },
          { bom_line_id: 'line-2', quantity: '3' }
        ]
      }),
      '"receipt-1"'
    );
    expect(api.confirm.mock.calls[0]![0]).not.toHaveProperty('zone_id');
  });
  it('上方按套数只带出勾选的裁片，超额不截断，增选保留手改，提交按实际片数', async () => {
    route.query.plan_category = 'CUTTING';
    const data = structuredClone(preview);
    data.plan_category = 'CUTTING';
    data.lines.forEach(line => {
      line.unit = '片';
    });
    Object.assign(data.lines[1]!, { usage: '2.0000', required: '200', received: '50', can_receive: '150' });
    api.preview.mockResolvedValue(data);
    const view = mount(InternalSemiReceiptView, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(view);
    await flushPromises();
    const confirm = () => view.get('.print-piece-picker footer .el-button--primary').trigger('click');
    const sets = () => view.get<HTMLInputElement>(singleCount);
    expect(view.find('.d1-lines th input, .d1-lines th .color-count-trigger').exists()).toBe(false);
    const quantities = () => view.findAll<HTMLInputElement>('.d1-lines tbody input');
    const submit = view.get('.footer-actions .el-button--primary');
    expect(sets().element.disabled).toBe(true);
    await view.get('button[aria-label="靠背套"]').trigger('click');
    await confirm();
    await flushPromises();
    expect(document.activeElement).toBe(sets().element);
    await sets().setValue('100');
    expect(quantities().map(field => field.element.value)).toEqual(['200']);
    expect(quantities()[0]!.attributes('aria-invalid')).toBe('true');
    expect(quantities()[0]!.attributes('aria-description')).toBe('最多 150 片');
    expect(view.find('.d1-lines tbody [role=alert]').exists()).toBe(false);
    expect(submit.attributes('disabled')).toBeDefined();
    await sets().trigger('keydown', { key: 'Enter' });
    expect(document.activeElement).toBe(quantities()[0]!.element);
    await vi.waitFor(() =>
      expect(document.querySelector('.receipt-quantity-tip [role=alert]')?.textContent).toBe('最多 150 片')
    );
    expect(api.confirm).not.toHaveBeenCalled();
    await quantities()[0]!.setValue('150');
    await view.get('.d1-actions .el-button--primary').trigger('click');
    await view.get('button[aria-label="椅套"]').trigger('click');
    await confirm();
    expect(quantities().map(field => field.element.value)).toEqual(['100', '150']);
    expect(document.activeElement).toBe(quantities()[0]!.element);
    expect(quantities()[1]!.attributes('aria-invalid')).toBe('false');
    expect(document.querySelector('.receipt-quantity-tip [role=alert]')).toBeNull();
    expect(submit.attributes('disabled')).toBeUndefined();
    await submit.trigger('click');
    await flushPromises();
    expect(api.confirm.mock.calls[0]![0].lines).toEqual([
      { bom_line_id: 'line-1', quantity: '100' },
      { bom_line_id: 'line-2', quantity: '150' }
    ]);
    expect(api.preview).toHaveBeenCalledTimes(2);
    expect(sets().element.value).toBe('');
  });
  it('车缝按套数跳过无可入量和无明确单耗的行，清空套数时保留手改实物数', async () => {
    const data = structuredClone(preview);
    data.lines[1]!.usage = '';
    data.lines[2]!.can_receive = '0';
    api.preview.mockResolvedValueOnce(data);
    const view = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(view);
    await flushPromises();
    const sets = view.get(singleCount);
    const inputs = view.findAll<HTMLInputElement>('.d1-lines tbody input');
    await inputs[1]!.setValue('4');
    await sets.setValue('10');
    expect(inputs.map(input => input.element.value)).toEqual(['10', '4', '']);
    await sets.setValue('');
    expect(inputs.map(input => input.element.value)).toEqual(['', '4', '']);
    await sets.setValue('2.5');
    expect(sets.attributes('aria-description')).toContain('整数');
    expect(sets.attributes('aria-invalid')).toBe('true');
    expect(view.find('.d1-fields [role="alert"]').exists()).toBe(false);
    expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
    await sets.setValue('20');
    await inputs[0]!.setValue('15');
    await sets.setValue('');
    expect(inputs.map(input => input.element.value)).toEqual(['15', '4', '']);
  });
  it('裁片按部位选择，跳过已收齐行，取消不改已填项，移除不再计入本次申请', async () => {
    route.query.plan_category = 'CUTTING';
    const data = structuredClone(preview);
    data.plan_category = 'CUTTING';
    data.lines[0]!.parent_part_name = '外袋';
    data.lines[1]!.parent_part_name = '椅面';
    data.lines[2]!.can_receive = '0';
    api.preview.mockResolvedValueOnce(data);
    const view = mount(InternalSemiReceiptView, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(view);
    await flushPromises();
    expect(view.findAll('.print-piece-options button')).toHaveLength(2);
    const toggleFirst = () => view.get('button[aria-label="外袋 · 椅套"]').trigger('click');
    const confirm = () => view.get('.print-piece-picker footer .el-button--primary').trigger('click');
    await toggleFirst();
    await view.get('button[aria-label="椅面 · 靠背套"]').trigger('click');
    await confirm();
    await flushPromises();
    const inputs = view.findAll<HTMLInputElement>('.d1-lines tbody input');
    const sets = view.get(singleCount);
    expect(document.activeElement).toBe(sets.element);
    await sets.trigger('keydown', { key: 'Enter' });
    expect(document.activeElement).toBe(inputs[0]!.element);
    await inputs[0]!.setValue('3');
    await inputs[0]!.trigger('keydown', { key: 'Enter' });
    expect(document.activeElement).toBe(inputs[1]!.element);
    await inputs[1]!.setValue('9');
    await view.get('.d1-actions .el-button--primary').trigger('click');
    await toggleFirst();
    expect(view.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
    await view.get('.print-piece-picker footer .el-button').trigger('click');
    expect(inputs.map(input => input.element.value)).toEqual(['3', '9']);
    await view.get('.d1-actions .el-button--primary').trigger('click');
    await toggleFirst();
    await confirm();
    expect(view.findAll('.d1-lines tbody input')).toHaveLength(1);
    expect(view.get('.footer-bar').text()).toContain('9 套');
    await view.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm.mock.calls[0]![0].lines).toEqual([{ bom_line_id: 'line-2', quantity: '9' }]);
  });
  it.each(['', '{broken', '{"payload":{"request_id":"historical-uuid","lines":[{"quantity":2}]},"etag":"old"}'])(
    '无主历史pending隔离保留且不回查或新提交 %j',
    async raw => {
      const key = 'internal-receipt-pending:plan-1:SEWING';
      sessionStorage.setItem(key, raw);
      const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
      wrappers.push(wrapper);
      await flushPromises();
      const vm = wrapper.vm as any;
      await vm.submit();
      expect(wrapper.text()).toContain('管理员人工核对');
      expect(api.preview).not.toHaveBeenCalled();
      expect(api.confirm).not.toHaveBeenCalled();
      expect(sessionStorage.getItem(key)).toBe(raw);
      expect(sessionStorage.getItem(`${key}:user:7`)).toBeNull();
    }
  );
  it('owned损坏pending也必须原样保留并关闭新提交', async () => {
    const key = 'internal-receipt-pending:plan-1:SEWING:user:7';
    sessionStorage.setItem(key, '{broken');
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await (wrapper.vm as any).submit();
    expect(sessionStorage.getItem(key)).toBe('{broken');
    expect(api.confirm).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('管理员人工核对');
  });
  it('A预览迟到不能落入B或发起任何新写请求', async () => {
    let finish!: (value: ReceiptPreview) => void;
    api.preview.mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    identity.user = { id: 8 };
    identity.identityGeneration += 1;
    identity.identityRequestGeneration += 1;
    finish(structuredClone(preview));
    await flushPromises();
    const vm = wrapper.vm as any;
    expect(vm.preview).toBeNull();
    await vm.submit();
    expect(api.confirm).not.toHaveBeenCalled();
  });
  it('合法来源首次预览被后端400拦截时展示原因且不能提交', async () => {
    route.query.schedule_product_id = '86e0c84b-a809-4689-845b-806012ad342c';
    const message = '生产订单必须处于生产中。';
    api.preview.mockRejectedValue(
      Object.assign(new AxiosError(message), { response: { status: 400, data: { error: { message } } } })
    );
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    expect(api.preview).toHaveBeenCalledExactlyOnceWith(route.query.schedule_product_id, 'SEWING');
    expect(wrapper.text()).toContain(message);
    expect(
      wrapper
        .findAll('button')
        .find(button => button.text() === '提交待入库')!
        .attributes('disabled')
    ).toBeDefined();
    await (wrapper.vm as any).submit();
    expect(api.confirm).not.toHaveBeenCalled();
  });
  it.each([400, undefined])('刷新失败（状态 %s）保留草稿但不新提交，恢复后按新额度填写', async status => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const vm = wrapper.vm as any;
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    await wrapper.get('textarea[aria-label="入库备注"]').setValue('保留草稿');
    const failure = new AxiosError('刷新失败');
    if (status)
      Object.assign(failure, { response: { status, data: { error: { message: '生产订单必须处于生产中。' } } } });
    api.preview.mockRejectedValueOnce(failure);
    await vm.load();
    await flushPromises();

    expect((wrapper.get('input[aria-label="椅套本次入库"]').element as HTMLInputElement).value).toBe('5');
    expect(vm.remark).toBe('保留草稿');
    expect(vm.receiptDate).toBe('2026-09-29');
    expect(
      wrapper
        .findAll('button')
        .find(button => button.text() === '提交待入库')!
        .attributes('disabled')
    ).toBeDefined();
    await vm.submit();
    expect(api.confirm).not.toHaveBeenCalled();
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).toBeNull();

    const refreshed = structuredClone(preview);
    refreshed.etag = '"receipt-2"';
    refreshed.lines[0]!.can_receive = '3';
    api.preview.mockResolvedValueOnce(refreshed);
    await vm.load();
    await flushPromises();
    expect((wrapper.get('input[aria-label="椅套本次入库"]').element as HTMLInputElement).value).toBe('');
    expect(vm.error).toBe('');
    expect(vm.remark).toBe('保留草稿');
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('4');
    await vm.submit();
    expect(api.confirm).not.toHaveBeenCalled();
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('3');
    await vm.submit();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        remark: '保留草稿',
        lines: [{ bom_line_id: 'line-1', quantity: '3' }]
      }),
      '"receipt-2"'
    );
  });
  it('刷新等待期间不创建新提交，完成后才允许重新填写', async () => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const vm = wrapper.vm as any;
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    let complete!: (value: ReceiptPreview) => void;
    api.preview.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          complete = resolve;
        })
    );
    const loading = vm.load();
    await flushPromises();
    expect(
      wrapper
        .findAll('button')
        .find(button => button.text() === '提交待入库')!
        .attributes('disabled')
    ).toBeDefined();
    await vm.submit();
    expect(api.confirm).not.toHaveBeenCalled();
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).toBeNull();
    complete(structuredClone(preview));
    await loading;
    await flushPromises();
    expect((wrapper.get('input[aria-label="椅套本次入库"]').element as HTMLInputElement).value).toBe('');
  });
  it('未确认请求重开后预览失败仍能按原编号、内容和版本核对', async () => {
    const saved = {
      etag: '"original-receipt"',
      payload: {
        request_id: 'original-request',
        schedule_product_id: 'plan-1',
        plan_category: 'SEWING',
        zone_id: 'zone-1',
        receipt_date: '2026-09-29',
        remark: '原提交内容',
        lines: [{ bom_line_id: 'line-1', quantity: '5' }]
      }
    };
    sessionStorage.setItem('internal-receipt-pending:plan-1:SEWING:user:7', JSON.stringify(saved));
    api.preview.mockRejectedValue(new AxiosError('预览网络失败'));
    api.confirm.mockRejectedValueOnce(new AxiosError('提交结果仍未确认'));
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const vm = wrapper.vm as any;
    expect(vm.preview).toBeNull();
    expect(
      wrapper
        .findAll('button')
        .find(button => button.text() === '核对本次提交')!
        .attributes('disabled')
    ).toBeUndefined();
    await vm.submit();
    expect(api.confirm).toHaveBeenNthCalledWith(1, saved.payload, saved.etag);
    expect(JSON.parse(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')!)).toEqual(saved);
    await vm.submit();
    expect(api.confirm).toHaveBeenNthCalledWith(2, saved.payload, saved.etag);
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).toBeNull();
  });
  it('按服务端剩余套数提交，累计入库说明只在剩余可入值上显示', async () => {
    const data = structuredClone(preview);
    data.lines[0] = {
      ...data.lines[0]!,
      received: '25',
      can_receive: '75',
      input_remaining: null,
      input_supported: null
    };
    api.preview.mockResolvedValue(data);
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(wrapper.text()).not.toContain('按 BOM 中各项需求登记，已入库和车间直发数量不重复入库');
    expect(wrapper.text()).not.toContain('投入面料按米核算');
    expect(wrapper.find('[title="应入库 100 套，累计已入库 25 套；剩余可入已扣车间直发及待发预留"]').text()).toBe('75');
    expect(wrapper.findAll('[title]').some(item => /null|NaN|已领投入/.test(item.attributes('title') || ''))).toBe(
      false
    );
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('75');
    await (wrapper.vm as any).submit();
    expect(api.confirm.mock.calls[0]![0].lines).toEqual([{ bom_line_id: 'line-1', quantity: '75' }]);
  });

  it('原请求已删除时展示服务端原因并解锁，主动再提交才使用新编号', async () => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    api.confirm.mockRejectedValueOnce(new AxiosError('响应丢失', 'ECONNABORTED'));
    await (wrapper.vm as any).submit();
    const original = api.confirm.mock.calls[0]!;
    const message = '本次待入库记录已删除，不能重复提交；如需重新入库，请重新填写。';
    api.confirm.mockRejectedValueOnce(
      Object.assign(new AxiosError(message), {
        response: { status: 409, data: { error: { code: 'RECEIPT_REQUEST_DELETED', message } } }
      })
    );
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '核对本次提交')!
      .trigger('click');
    await flushPromises();

    expect(api.confirm.mock.calls[1]).toEqual(original);
    expect(api.confirm).toHaveBeenCalledTimes(2);
    expect((wrapper.vm as any).pending).toBeNull();
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).toBeNull();
    expect(wrapper.text()).toContain(message);
    expect(wrapper.get('input[aria-label="椅套本次入库"]').attributes('disabled')).toBeUndefined();
    expect(wrapper.text()).not.toContain('核对本次提交');

    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('3');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交待入库')!
      .trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledTimes(3);
    expect(api.confirm.mock.calls[2]![0].request_id).not.toBe(original[0].request_id);
    expect(api.confirm.mock.calls[2]![0].lines).toEqual([{ bom_line_id: 'line-1', quantity: '3' }]);
  });

  it.each(['CONFLICT', 'RECEIPT_REQUEST_CONFLICT', undefined])('其他409（%s）仍保留原请求和锁定状态', async code => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    api.confirm.mockRejectedValueOnce(
      Object.assign(new AxiosError('请求冲突'), {
        response: { status: 409, data: { error: { code, message: '请求冲突' } } }
      })
    );
    await (wrapper.vm as any).submit();
    await flushPromises();

    expect((wrapper.vm as any).pending?.payload).toEqual(api.confirm.mock.calls[0]![0]);
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:SEWING:user:7')).not.toBeNull();
    expect(wrapper.get('input[aria-label="椅套本次入库"]').attributes('disabled')).toBeDefined();
    expect(wrapper.text()).toContain('核对本次提交');
    expect(api.confirm).toHaveBeenCalledTimes(1);
  });

  it('重填只清空入库数量，保留日期和备注，不提交请求', async () => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    await wrapper.get('textarea[aria-label="入库备注"]').setValue('放入一楼');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '重填')!
      .trigger('click');

    expect((wrapper.get('input[aria-label="椅套本次入库"]').element as HTMLInputElement).value).toBe('');
    expect((wrapper.vm as any).receiptDate).toBe('2026-09-29');
    expect((wrapper.vm as any).remark).toBe('放入一楼');
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it('空明细仍展示空态和禁用确认，不显示金工专属数量列', async () => {
    api.preview.mockResolvedValue({ ...structuredClone(preview), lines: [] });
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(wrapper.text()).toContain('暂无可入库部位');
    expect(wrapper.findAll('th').map(cell => cell.text())).toEqual([
      '部位',
      '材质',
      '规格',
      '颜色',
      '加工阶段',
      '单位',
      '单个用量',
      '应入库',
      '已入库',
      '剩余可入',
      '本次入库'
    ]);
    expect(
      wrapper
        .findAll('button')
        .find(button => button.text() === '提交待入库')!
        .attributes('disabled')
    ).toBeDefined();
  });

  it('车缝申请没有库区时仍提交所选日期', async () => {
    api.preview.mockResolvedValue({ ...structuredClone(preview), zones: [] });
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    wrapper.getComponent(ElDatePicker).vm.$emit('update:modelValue', '2026-10-20');
    expect(wrapper.findAllComponents(ElSelect)).toHaveLength(0);
    await wrapper.get('input[aria-label="椅套本次入库"]').setValue('5');
    await (wrapper.vm as any).submit();

    expect(api.confirm.mock.calls[0]![0]).toMatchObject({ plan_category: 'SEWING', receipt_date: '2026-10-20' });
    expect(api.confirm.mock.calls[0]![0]).not.toHaveProperty('zone_id');
  });

  it('待核对请求时锁定日期、备注和数量，避免修改原提交', async () => {
    sessionStorage.setItem(
      'internal-receipt-pending:plan-1:SEWING:user:7',
      JSON.stringify({
        etag: '"receipt-1"',
        payload: {
          request_id: 'pending-1',
          schedule_product_id: 'plan-1',
          plan_category: 'SEWING',
          zone_id: 'zone-1',
          receipt_date: '2026-09-29',
          remark: '',
          lines: [{ bom_line_id: 'line-1', quantity: '5' }]
        }
      })
    );
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(wrapper.getComponent(ElDatePicker).props('disabled')).toBe(true);
    expect(wrapper.get('textarea[aria-label="入库备注"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('input[aria-label="椅套本次入库"]').attributes('disabled')).toBeDefined();
    expect(wrapper.text()).toContain('核对本次提交');
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it('不显示勾选框，空白和零忽略，仅提交大于零的数量', async () => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false);
    await wrapper.get('input[aria-label="靠背套本次入库"]').setValue('0');
    await wrapper.get('input[aria-label="座套本次入库"]').setValue('5');
    await (wrapper.vm as any).submit();

    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(api.confirm.mock.calls[0]![0].lines).toEqual([{ bom_line_id: 'line-3', quantity: '5' }]);
  });

  it('所有数量为空或零时不提交', async () => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    await wrapper.get('input[aria-label="靠背套本次入库"]').setValue('0');
    const vm = wrapper.vm as any;
    await vm.submit();

    expect(api.confirm).not.toHaveBeenCalled();
    expect(vm.error).toContain('至少填写一项大于 0');
  });

  it.each(['-1', '0.5', '101', '9007199254740992'])('实际输入 %s 时保留数量校验，不提交入库', async quantity => {
    const wrapper = mount(InternalSemiReceiptView, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    await wrapper.get('input[aria-label="椅套本次入库"]').setValue(quantity);
    const vm = wrapper.vm as any;
    await vm.submit();

    expect(api.confirm).not.toHaveBeenCalled();
    expect(vm.error).toContain('本次入库须为非负整数，且不能超过剩余可入数量');
  });
});
