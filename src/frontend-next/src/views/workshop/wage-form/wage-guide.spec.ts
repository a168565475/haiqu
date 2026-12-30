import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WageForm from './index.vue';
import { suggestScheme } from './suggest-scheme';

const api = vi.hoisted(() => ({ create: vi.fn(), context: vi.fn(), detail: vi.fn(), submit: vi.fn() }));
const router = vi.hoisted(() => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }));
const route = vi.hoisted(() => ({ params: {} as Record<string, string>, query: {} as Record<string, string> }));

vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => router }));
vi.mock('@/api/workshopReporting', () => ({
  createWageScheme: api.create,
  createWageSchemeChange: vi.fn(),
  fetchReportingContext: api.context,
  fetchWageScheme: api.detail,
  fetchWageSchemeHistory: vi.fn(),
  submitWageScheme: api.submit,
  updateWageScheme: vi.fn(),
  fetchPlanWageStatuses: vi.fn().mockResolvedValue([])
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL']),
  fetchScheduleItems: vi.fn().mockResolvedValue({ data: [], meta: { total: 0 } })
}));
vi.mock('@/api/operationSchemes', () => ({ saveOperationPrices: vi.fn() }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));

type Category = 'METAL' | 'CUTTING' | 'SEWING' | 'ASSEMBLY';
const workshopNames: Record<Category, string> = {
  METAL: '金工车间',
  CUTTING: '车缝车间',
  SEWING: '车缝车间',
  ASSEMBLY: '装配车间'
};

function part(id: string, name: string, category: Category) {
  const kinds: Partial<Record<Category, string>> = { CUTTING: 'SEWN_PART', SEWING: 'SEWN_PART' };
  return {
    id,
    component_identity: id,
    name,
    label: name,
    display_label: name,
    source_type: category === 'METAL' ? 'METAL' : 'CUTTING',
    component_kind: kinds[category] ?? '',
    pieces_per_product: 2,
    parts_per_product: 1,
    pieces_per_part: 1,
    unit: '件'
  };
}

function reportingContext(category: Category, operations: string[], parts: string[]) {
  const product = {
    id: 'product-1',
    task_number: 'HT26205',
    production_task_id: 'task-1',
    order_number: 'HT26205',
    product_name: '190行军床',
    product_number: 'HTB-1',
    product_code: 'HTB-1',
    product_line_id: 'line-1',
    order_quantity: '400'
  };
  return {
    schedule_product: product,
    schedule_products: [product],
    workshops: [{ id: 'workshop-1', name: workshopNames[category] }],
    crafts: [{ id: 'craft-1', name: '工艺', workshop_id: 'workshop-1', plan_category: category }],
    operations: operations.map((name, index) => ({
      id: `operation-${index + 1}`,
      product_name: '行军床',
      name,
      craft_id: 'craft-1',
      unit_id: null,
      unit_name: null
    })),
    bom_items: parts.map((name, index) => part(`part-${index + 1}`, name, category))
  };
}

const page = new DOMWrapper(document.body);
const bubble = () => page.find('[data-testid="step-guide"]');
const action = (label: string) => page.findAll('.guide-action').find(item => item.text() === label);
const wrappers: ReturnType<typeof mount>[] = [];

async function openWithGuide(context: ReturnType<typeof reportingContext>) {
  window.history.replaceState({ guide: true }, '');
  route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
  api.context.mockResolvedValue(context);
  const wrapper = mount(WageForm, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: {
        SchemeEditor: true,
        OperationSchemes: {
          emits: ['select'],
          data: () => ({ names: [...new Set(context.operations.map(item => item.product_name))] }),
          template: `<button v-for="name in names" :key="name" class="pick" @click="$emit('select', name)">{{ name }}</button>`
        }
      }
    }
  });
  wrappers.push(wrapper);
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
  return wrapper;
}

async function choose(wrapper: ReturnType<typeof mount>, testId: string, value: unknown, index = 0) {
  const select = wrapper.findAllComponents(ElSelect).filter(item => item.find(`[data-testid="${testId}"]`).exists())[
    index
  ]!;
  select.vm.$emit('update:modelValue', value);
  select.vm.$emit('change', value);
  await flushPromises();
}

const pickParts = (wrapper: ReturnType<typeof mount>, ids: string[]) => choose(wrapper, 'wage-part-select', ids);
async function openSchemes(wrapper: ReturnType<typeof mount>) {
  await wrapper.get('[data-testid="choose-operation-scheme"]').trigger('click');
  await flushPromises();
}

const prices = () => page.findAll<HTMLInputElement>('[data-testid="wage-unit-price"]');
async function typePrice(index: number, value: string) {
  prices()[index]!.element.focus();
  await prices()[index]!.setValue(value);
}
async function pressEnter(index: number) {
  await prices()[index]!.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  route.params = {};
  router.replace.mockResolvedValue(undefined);
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  window.history.replaceState(null, '');
  document.body.innerHTML = '';
});

describe('教我做工价', () => {
  it('金工一根一根选工序，选了一道不会跳走，看完再生成明细、填价、核对', async () => {
    await openWithGuide(reportingContext('METAL', ['割管', '弯管'], ['床头管', '床边管']));
    expect(bubble().text()).toContain('第 1 根，共 2 根：「床头管」');
    const pipes = page.findAll('[data-testid="metal-pipe"]');
    await pipes[0]!.findAll('button')[0]!.trigger('click');
    await pipes[0]!.findAll('button')[1]!.trigger('click');
    expect(bubble().text()).toContain('已选 2 道');
    await action('下一根')!.trigger('click');
    expect(bubble().text()).toContain('第 2 根，共 2 根：「床边管」');
    await action('都选好了')!.trigger('click');
    expect(bubble().text()).toContain('一共选了 2 道，点「生成明细」');

    await page.get('[data-testid="generate-wage-lines"]').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('「割管」做一次给多少钱？');
    await typePrice(0, '0');
    expect(bubble().text()).toContain('「割管」');
    await typePrice(0, '0.05');
    await pressEnter(0);
    expect(bubble().text()).toContain('「弯管」做一次给多少钱？');
    expect(document.activeElement).toBe(prices()[1]!.element);
    await typePrice(1, '0.08');
    await pressEnter(1);
    expect(bubble().text()).toContain('核对一下，对了就点「提交」');
    expect(
      page
        .get('[data-testid="guide-list"]')
        .findAll('li')
        .map(item => item.text())
    ).toEqual(['床头管 · 割管：0.05 元 / 根', '床头管 · 弯管：0.08 元 / 根']);
    expect(api.create).not.toHaveBeenCalled();
  });

  it('车缝先推荐名字对得上的方案，选部位、填单价，其余工序可以不做', async () => {
    const wrapper = await openWithGuide(reportingContext('SEWING', ['订中皮', '包边', '车袋'], ['椅面', '外袋']));
    expect(bubble().text()).toContain('这次做哪几个部位？');
    page.get<HTMLInputElement>('[data-testid="wage-part-select"] input').element.focus();
    await pickParts(wrapper, ['part-1']);
    await pickParts(wrapper, ['part-1', 'part-2']);
    expect(bubble().text()).toContain('已选 2 个');
    await action('选好了')!.trigger('click');
    await openSchemes(wrapper);
    expect(bubble().text()).toContain('看看「行军床」这个方案对不对');
    await page.get('.pick').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('「订中皮」做的是哪个部位？');
    expect(action('其余的不做，去提交')).toBeUndefined();
    await choose(wrapper, 'bom-display-select', 'part-1');
    expect(bubble().text()).toContain('「订中皮」做一次给多少钱？');
    await typePrice(0, '0.5');
    await pressEnter(0);
    expect(bubble().text()).toContain('「包边」做的是哪个部位？');
    await action('其余的不做，去提交')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('外袋还没填工价');
    await pickParts(wrapper, ['part-1']);
    expect(bubble().text()).toContain('核对一下');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('椅面 · 订中皮：0.5 元 / 套');
  });

  it('第一道不做时，直接点要做的那一行，引导跟过去', async () => {
    const wrapper = await openWithGuide(reportingContext('SEWING', ['订中皮', '包边', '车袋'], ['椅面', '外袋']));
    await pickParts(wrapper, ['part-1', 'part-2']);
    await openSchemes(wrapper);
    await page.get('.pick').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('这道不做就空着，直接点你要做的那一行');
    page.findAll<HTMLInputElement>('[data-testid="bom-display-select"] input')[2]!.element.focus();
    await flushPromises();
    expect(bubble().text()).toContain('「车袋」做的是哪个部位？');
    await choose(wrapper, 'bom-display-select', 'part-2', 2);
    expect(bubble().text()).toContain('「车袋」做一次给多少钱？');
  });

  it('裁剪先选部位，一个部位一行，直接填价', async () => {
    const wrapper = await openWithGuide(reportingContext('CUTTING', ['整套'], ['椅面', '左扶手', '外袋']));
    await pickParts(wrapper, ['part-1', 'part-3']);
    await openSchemes(wrapper);
    await page.get('.pick').trigger('click');
    await flushPromises();
    expect(prices()).toHaveLength(2);
    expect(bubble().text()).toContain('「整套」做一次给多少钱？');
    expect(bubble().text()).toContain('椅面');
  });

  it('装配不用选部位，直接填单价；填错格式时说明白', async () => {
    await openWithGuide(reportingContext('ASSEMBLY', ['堆架子'], []));
    await page.get('.pick').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('「堆架子」做一次给多少钱？');
    await typePrice(0, '五毛');
    expect(bubble().text()).toContain('单价只能填数字，比如 0.5');
  });

  it('BOM 没有可选部件时说明原因，可以换一张单', async () => {
    await openWithGuide(reportingContext('METAL', ['割管'], []));
    expect(bubble().text()).toContain('这张单现在定不了工价');
    expect(bubble().text()).toContain('BOM 里还没有可选的部件');
    await action('换一张单')!.trigger('click');
    await flushPromises();
    expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true);
    expect(bubble().exists()).toBe(false);
  });

  it('提交成功后说明要等厂长批准，引导结束', async () => {
    const notify = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await openWithGuide(reportingContext('ASSEMBLY', ['堆架子'], []));
    await page.get('.pick').trigger('click');
    await flushPromises();
    await typePrice(0, '0.3');
    await pressEnter(0);
    api.create.mockResolvedValue({ data: { id: 'scheme-1' }, etag: '"1"' });
    api.submit.mockResolvedValue({ data: { id: 'scheme-1' }, etag: '"2"' });
    await page.get('[data-testid="submit-wage"]').trigger('click');
    await flushPromises();
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ message: expect.stringContaining('等厂长批准') }));
    expect(bubble().exists()).toBe(false);
  });

  it('关掉引导不动网址，填过的内容还在，可以再点“教我填”', async () => {
    const wrapper = await openWithGuide(reportingContext('ASSEMBLY', ['堆架子'], []));
    await page.get('.pick').trigger('click');
    await flushPromises();
    await typePrice(0, '0.3');
    await page.get('[aria-label="关闭引导"]').trigger('click');
    await flushPromises();
    expect(bubble().exists()).toBe(false);
    expect(router.replace).not.toHaveBeenCalled();
    expect(prices()[0]!.element.value).toBe('0.3');
    expect(window.history.state.guide).toBe(false);
    await wrapper
      .findAll('button')
      .find(item => item.text() === '教我填')!
      .trigger('click');
    await vi.waitFor(() => expect(bubble().exists()).toBe(true));
  });
});

describe('教我改退回的工价', () => {
  it('先说退回原因，改好再核对提交', async () => {
    const context = reportingContext('ASSEMBLY', ['堆架子'], []);
    api.detail.mockResolvedValue({
      data: {
        id: 'scheme-1',
        status: 'RETURNED',
        schedule_product_id: 'product-1',
        workshop: context.workshops[0],
        crafts: context.crafts,
        operation_product_name: '行军床',
        remark: '',
        events: [{ action: 'RETURNED', comment: '堆架子高了' }],
        lines: [
          {
            work_item_id: 'work-1',
            craft_id: 'craft-1',
            operation_id: 'operation-1',
            display_name: '堆架子',
            counting_mode: 'ORDER',
            production_description: '',
            previous_price: null,
            revised_price: null,
            unit_price: '0.2000',
            times_per_product: 2,
            declared_price: '0.4000',
            status: 'ACTIVE',
            note: ''
          }
        ]
      },
      etag: '"3"'
    });
    route.params = { schemeId: 'scheme-1' };
    const wrapper = await openWithGuide(context);
    expect(wrapper.text()).toContain('退回原因：堆架子高了');
    expect(bubble().text()).toContain('退回原因：堆架子高了');
    await typePrice(0, '0.15');
    await action('改好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('核对一下，对了就点「提交」');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('堆架子：0.3 元 / 件（0.15 × 2 次）');
  });
});

describe('教我改已批准的工价', () => {
  it('在原来的明细上改，对着以往工价，改好再提交', async () => {
    const context = reportingContext('ASSEMBLY', ['堆架子'], []);
    const line = {
      work_item_id: 'work-1',
      craft_id: 'craft-1',
      operation_id: 'operation-1',
      display_name: '堆架子',
      counting_mode: 'ORDER',
      production_description: '',
      previous_price: null,
      revised_price: null,
      unit_price: '0.2000',
      times_per_product: 2,
      declared_price: '0.4000',
      status: 'ACTIVE',
      note: ''
    };
    api.detail.mockResolvedValue({
      data: {
        id: 'scheme-1',
        status: 'APPROVED',
        schedule_product_id: 'product-1',
        workshop: context.workshops[0],
        crafts: context.crafts,
        operation_product_name: '行军床',
        remark: '',
        events: [],
        lines: [line]
      },
      etag: '"3"'
    });
    route.params = { schemeId: 'scheme-1' };
    await openWithGuide(context);
    expect(bubble().text()).toContain('要改哪道工序');
    await typePrice(0, '0.25');
    await action('改好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('核对一下，对了就点「提交」');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('堆架子：0.5 元 / 件（0.25 × 2 次）');
  });
});

describe('推荐工价方案', () => {
  const schemes = ['扶手椅', '夹棉扶手椅', '行军床', '床'];
  it('先找同名，再找产品名里包含的最长一个', () => {
    expect(suggestScheme('扶手椅', schemes)).toBe('扶手椅');
    expect(suggestScheme('190行军床', schemes)).toBe('行军床');
    expect(suggestScheme('加大夹棉扶手椅', schemes)).toBe('夹棉扶手椅');
  });
  it('对不上就不推荐，不乱猜', () => {
    expect(suggestScheme('单色铁布椅', schemes)).toBeUndefined();
    expect(suggestScheme('', schemes)).toBeUndefined();
  });
});
