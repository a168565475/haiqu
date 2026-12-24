import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/materialReturns';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import MaterialReturnForm from './index.vue';

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ path: '/new', fullPath: '/new', name: 'material-return-new', query: {}, params: {}, meta: {} })
}));
vi.mock('@/api/materialReturns');

const source = (id: string, name: string, extra = {}) => ({
  source_id: id,
  source_kind: 'PUBLIC',
  issue_line_id: id,
  issue_number: 'LL-1',
  line_type: 'RAW',
  section_code: 'FABRIC',
  material_name: name,
  specification: '600D',
  color: '蓝',
  unit: '米',
  issued_quantity: '10',
  returned_quantity: '2',
  available_quantity: '8',
  integer_required: false,
  workshop_name: '裁剪车间',
  ...extra
});
let wrapper: VueWrapper;
const select = (label: string) => wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!;
async function type(label: string, value: string) {
  const input = page.get<HTMLInputElement>(`input[aria-label="${label}"]`);
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}
beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({ guide: true }, '');
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
  vi.mocked(api.fetchReturnTasks).mockResolvedValue([{ id: 'task', task_number: 'HT1' }] as never);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  window.history.replaceState(null, '');
});

it('教我退料：选任务单、选几样材料、逐样填数量和收货库区，核对后由用户提交', async () => {
  const zones = ['一号', '二号'].map(name => ({
    id: name,
    warehouse_name: '中心仓',
    zone_name: name,
    requires_weight: name === '二号'
  }));
  vi.mocked(api.fetchReturnSources).mockResolvedValue({
    etag: '"1"',
    rows: [
      source('a', '牛津布'),
      source('b', '网布', { source_kind: 'REGISTER', available_quantity: null, receiving_zones: zones })
    ]
  } as never);
  const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
  wrapper = mount(MaterialReturnForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await vi.waitFor(() => expect(bubble().text()).toContain('退的是哪张生产任务单的料？'));
  select('生产任务单号').vm.$emit('change', 'task');
  await sayGuide('点「添加退料材料」');
  await page.get('[data-testid="add-return-lines"]').trigger('click');
  await sayGuide('可以选好几样');
  const rows = () => page.findAll('.source-table .el-table__body tbody > tr');
  await vi.waitFor(() => expect(rows()).toHaveLength(2));
  await rows()[0]!.trigger('click');
  await rows()[1]!.trigger('click');
  expect(bubble().text()).toContain('已选 2 样');
  await guideAction('都选好了');
  await sayGuide('「牛津布」这次退多少米？');
  await type('牛津布本次退料数量', '9');
  expect(bubble().text()).toContain('「牛津布」填得不对：最多可退 8 米');
  await type('牛津布本次退料数量', '5');
  // 每一样都要填，不能跳过
  await sayGuide('「网布」这次退多少米？');
  expect(page.find('.guide-action').exists()).toBe(false);
  await type('网布本次退料数量', '3');
  await sayGuide('「网布」放回哪个库区？');
  select('网布收货库区').vm.$emit('update:modelValue', '二号');
  await sayGuide('「网布」称一下，有多少公斤？');
  await type('网布实收重量', '1.2');
  await sayGuide('对了就点「确认退料入库」');
  expect(guideList()).toEqual(['牛津布：5 米', '网布：3 米']);
  vi.mocked(api.registerMaterialReturn).mockResolvedValue({ return_number: 'TL1' } as never);
  await page.get('[data-testid="return-form"] footer .el-button--primary').trigger('click');
  await flushPromises();
  expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '退料办好了' }));
});

it('这张单没有能退的料时直接说明', async () => {
  vi.mocked(api.fetchReturnSources).mockResolvedValue({
    etag: '"1"',
    rows: [source('a', '牛津布', { available_quantity: '0' })]
  } as never);
  wrapper = mount(MaterialReturnForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
  select('生产任务单号').vm.$emit('change', 'task');
  await sayGuide('这张单没有能退的料');
});
