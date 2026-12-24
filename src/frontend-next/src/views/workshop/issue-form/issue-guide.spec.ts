import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia } from 'pinia';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MaterialRequirement } from '@/types/materialIssue';
import IssueForm from './index.vue';
import { metalPipe, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import { cleanupForm, resetForm } from './spec-support';

vi.mock('vue-router', async () => (await import('./spec-mocks')).routerMock);
vi.mock('@/stores/auth', async () => (await import('./spec-mocks')).authMock);
vi.mock('@/api/materialIssues', async () => (await import('./spec-mocks')).issueApiMock);
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL']),
  fetchScheduleItems: vi.fn().mockResolvedValue({ data: [], meta: { total: 0 } })
}));
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: vi.fn().mockResolvedValue([]) }));

const page = new DOMWrapper(document.body);
const bubble = () => page.find('[data-testid="step-guide"]');
const action = (label: string) => page.findAll('.guide-action').find(item => item.text() === label);
const button = (label: string) => page.findAll('button').find(item => item.text() === label)!;
let wrapper: VueWrapper;

async function openWithGuide(items: Partial<MaterialRequirement>[]) {
  window.history.replaceState({ guide: true }, '');
  api.requirements.mockResolvedValue({ items: structuredClone(items), blockers: [] });
  wrapper = mount(IssueForm, { attachTo: document.body, global: { plugins: [ElementPlus, createPinia()] } });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
}
const pickRow = (index: number) =>
  page.findAll('.selector-content .candidate-table .el-table__body tbody > tr')[index]!.get('td').trigger('click');
async function chooseRecipient(id = 'recipient-2') {
  wrapper
    .findAllComponents(ElSelect)
    .find(item => item.find('[aria-label="领料人"]').exists())!
    .vm.$emit('update:modelValue', id);
  await flushPromises();
}
async function typeInto(selector: string, value: string, index = 0) {
  const input = page.findAll<HTMLInputElement>(selector)[index]!;
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

const pipe = (id: string, name: string, extra = {}) => ({
  ...metalPipe,
  requirement_id: id,
  material_name: name,
  specification: '25*25',
  ...extra
});

beforeEach(() => {
  resetForm();
  document.body.innerHTML = '';
  route.query = {
    production_task_id: 'task-1',
    product_line_id: 'product-1',
    schedule_product_id: 'schedule-product-1',
    plan_category: 'METAL'
  };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: 'HT26205', customer_name: '' }],
    workshops: [{ id: 'workshop-1', name: '金工车间' }],
    recipients: [{ id: 'recipient-2', name: '李小红', workshop_id: 'workshop-1' }]
  });
});
afterEach(() => {
  wrapper?.unmount();
  cleanupForm();
  window.history.replaceState(null, '');
});

describe('教我领料', () => {
  it('金工选好几样管材，选领料人，逐样填根数，核对后由用户提交', async () => {
    const notify = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await openWithGuide([pipe('p1', '床头管'), pipe('p2', '床边管'), pipe('p3', '脚管', { max_issue_quantity: '0' })]);
    expect(bubble().text()).toContain('这次要领哪几样原材料？点一下那一行就选上，可以选好几样');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('脚管 25*25：没货');
    await pickRow(0);
    await pickRow(1);
    expect(bubble().text()).toContain('已选 2 样');
    await action('都选好了')!.trigger('click');
    expect(bubble().text()).toContain('一共选了 2 样，点「完成选择」');
    await button('完成选择').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('谁去仓库领料？');
    await chooseRecipient();
    expect(bubble().text()).toContain('「床头管 25*25」这次领多少根？');
    expect(bubble().text()).toContain('这张单还差 8 根，仓库最多能给 8 根');
    await typeInto('.quantity-input input', '5');
    expect(bubble().text()).toContain('「床边管 25*25」这次领多少根？');
    await typeInto('.quantity-input input', '3', 1);
    expect(bubble().text()).toContain('核对一下，对了就点「提交仓库审核」');
    expect(
      page
        .get('[data-testid="guide-list"]')
        .findAll('li')
        .map(item => item.text())
    ).toEqual(['床头管 25*25：5 根', '床边管 25*25：3 根']);
    expect(api.create).not.toHaveBeenCalled();

    api.create.mockResolvedValue({ data: { id: 'issue-1' }, etag: '"1"' });
    api.submit.mockResolvedValue({ data: { id: 'issue-1' }, etag: '"2"' });
    await page.get('[data-testid="submit-issue"]').trigger('click');
    await flushPromises();
    expect(api.submit).toHaveBeenCalledOnce();
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '领料单交上去了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('仓库一样都没有时直接说明，不带着白选一遍', async () => {
    await openWithGuide([pipe('p1', '床头管', { max_issue_quantity: '0' })]);
    expect(bubble().text()).toContain('这张单要的材料，仓库现在都没货');
    await action('换一张单')!.trigger('click');
    await flushPromises();
    expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true);
  });

  it('裁片仓库没货但裁剪车间有时，一个按钮改成从裁剪车间拿；按订单填一个数自动算好', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'SEWING', issue_scope: 'TASK_SEWING' };
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: 'HT1', customer_name: '' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: [{ id: 'recipient-1', name: '王小明', workshop_id: 'workshop-1' }]
    });
    await openWithGuide([
      {
        ...semi,
        requirement_id: 'cut-1',
        material_name: '椅面大片',
        component_kind: 'CUT_PIECE',
        unit: '片',
        max_issue_quantity: '0',
        available_stock: '0',
        direct_available_quantity: '2000',
        quantity_per_set: '2',
        product_color_options: [{ id: 'product-1', label: '藏青色', quantity_per_set: '2' }]
      }
    ]);
    expect(bubble().text()).toContain('这次要领哪几样裁片？');
    await pickRow(0);
    await action('都选好了')!.trigger('click');
    await button('加入本次领料').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('有 1 样仓库没货，但裁剪车间有现成的');
    await action('都从裁剪车间拿')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('这次做多少？填一个数，裁片要领多少会自动算好');
    await typeInto('[data-testid="semi-partition"] .reference-set-field input', '100');
    expect(bubble().text()).toContain('核对一下');
    expect(page.get('[data-testid="guide-list"]').text()).toContain('椅面大片 20mm：200 片');
  });

  it('两种颜色时辅料、裁片各自点开分色填，填好一个收起一个，不串到另一区', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'SEWING', issue_scope: 'TASK_SEWING' };
    api.options.mockResolvedValue({
      production_tasks: [{ id: 'task-1', task_number: 'HT1', customer_name: '' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: [{ id: 'recipient-1', name: '王小明', workshop_id: 'workshop-1' }]
    });
    const stock = {
      max_issue_quantity: '9000',
      available_stock: '9000',
      order_remaining: '9000',
      quantity_per_set: '2'
    };
    const product_color_options = [
      { id: 'product-1', label: '藏青色', quantity_per_set: '2' },
      { id: 'product-2', label: '墨绿色', quantity_per_set: '2' }
    ];
    await openWithGuide([
      {
        ...semi,
        ...stock,
        requirement_id: 'tape',
        line_type: 'RAW',
        section_code: 'ACCESSORY',
        material_name: '包边带',
        unit: '米',
        product_color_options
      },
      {
        ...semi,
        ...stock,
        requirement_id: 'cut-1',
        material_name: '椅面大片',
        component_kind: 'CUT_PIECE',
        unit: '片',
        product_color_options
      }
    ]);
    expect(bubble().text()).toContain('先选这次做哪几种颜色');
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.find('[aria-label="领料产品颜色"]').exists())!
      .vm.$emit('update:modelValue', ['product-1', 'product-2']);
    await flushPromises();
    await action('选好了')?.trigger('click');
    await pickRow(0);
    await action('都选好了')!.trigger('click');
    await button('完成选择').trigger('click');
    await flushPromises();
    await pickRow(0);
    await action('都选好了')!.trigger('click');
    await button('加入本次领料').trigger('click');
    await flushPromises();
    await chooseRecipient('recipient-1');

    const trigger = (area: string) => page.get(`[data-testid="${area}-partition"] .color-count-trigger`);
    const panel = (area: string) => document.getElementById(trigger(area).attributes('aria-describedby') ?? '');
    async function fillColors(area: string) {
      await trigger(area).trigger('click');
      await vi.waitFor(() => expect(panel(area)).not.toBeNull());
      for (const [index, value] of ['60', '40'].entries()) {
        const input = new DOMWrapper(panel(area)!).findAll<HTMLInputElement>('input')[index]!;
        input.element.focus();
        // eslint-disable-next-line no-await-in-loop
        await input.setValue(value);
      }
      await action('填好了')!.trigger('click');
      await vi.waitFor(() => expect(panel(area)).toBeNull());
    }
    expect(bubble().text()).toContain('填好后，辅料要领多少会自动算好');
    await fillColors('raw');
    expect(bubble().text()).toContain('填好后，裁片要领多少会自动算好');
    await fillColors('semi');
    expect(panel('raw')).toBeNull();
    expect(bubble().text()).toContain('核对一下');
    expect(page.get('[data-testid="guide-list"]').text()).toContain('椅面大片 20mm：200 片');
  });
});
