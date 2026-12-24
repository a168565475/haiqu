import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { fetchSuperLetter, findSuperPains, readSuperSentence, startSuperLetter } from '@/api/outreach';
import SuperLetterDialog from './modules/super-letter-dialog.vue';

vi.mock('@/api/outreach', () => ({
  fetchSuperLetter: vi.fn(),
  findSuperPains: vi.fn(),
  readSuperSentence: vi.fn(),
  startSuperLetter: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));

const pain = {
  problem_zh: '座布撕裂',
  product: 'XY-118D',
  answer: '双层面料',
  fit: 'STRONG',
  fit_label: '接得住',
  proof: [{ text: '两名买家反映', url: 'https://shop.test' }]
};
const done = {
  status: 'DONE',
  items: [pain, { ...pain, problem_zh: '没有折叠桌', product: 'XY-605A', fit: 'WEAK', fit_label: '勉强' }],
  error: '',
  finished_at: null
};
const page = (changes: object = {}) => ({
  contact: { id: 'p1', full_name: 'Anna', title: '', email: 'anna@sample.test' },
  blocked_reason: '',
  products: [
    { value: 'XY-118D', label: '夹棉椅 XY-118D', has_photo: true },
    { value: 'XY-605A', label: '铝板折叠桌 XY-605A', has_photo: false }
  ],
  models: [
    { value: 'SINGLE', label: '单品' },
    { value: 'COMBO', label: '组合' }
  ],
  hooks: [
    { value: 'LOW_MOQ', label: '低起订量' },
    { value: 'SAMPLE', label: '样品' }
  ],
  tones: [{ value: 'US', label: '美国：简短直接' }],
  follow_ups: [
    { value: 'POSTER', label: '海报' },
    { value: 'TEXT', label: '文字' }
  ],
  tone: 'US',
  conditions: ['每款 500 个起订'],
  pains: done,
  ...changes
});

let wrapper: VueWrapper;
async function open(data: object = page()) {
  vi.mocked(fetchSuperLetter).mockResolvedValue(data as never);
  wrapper = mount(SuperLetterDialog, {
    attachTo: document.body,
    props: {
      companyId: 'c1',
      companyName: '样例公司',
      contact: { id: 'p1', full_name: 'Anna', email: 'anna@sample.test' } as never
    },
    global: { plugins: [ElementPlus] }
  });
  await flushPromises();
}
const dialog = () => document.body.querySelector('[role="dialog"]')!;
const button = (text: string) =>
  [...dialog().querySelectorAll('button')].find(item => item.textContent?.trim() === text)!;
async function click(text: string) {
  button(text).click();
  await flushPromises();
}
async function pick(index: number) {
  dialog().querySelectorAll<HTMLInputElement>('input[type="radio"]')[index].click();
  await flushPromises();
}
async function type(label: string, text: string) {
  const input = dialog().querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)!;
  input.value = text;
  input.dispatchEvent(new Event('input'));
  await flushPromises();
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

it('默认选第一个痛点和能接住它的产品；换成没照片的产品，第 2 封自动发文字', async () => {
  await open();
  expect(dialog().textContent).toContain('每款 500 个起订');
  vi.mocked(startSuperLetter).mockResolvedValue('已排队');
  await click('写信');
  expect(vi.mocked(startSuperLetter).mock.lastCall).toEqual([
    'c1',
    'p1',
    {
      pain: 0,
      own_pain: '',
      product: 'XY-118D',
      second_product: '',
      model: 'SINGLE',
      hook: 'LOW_MOQ',
      tone: 'US',
      follow_up: 'POSTER',
      wait_days: 3,
      note: ''
    }
  ]);
  expect(wrapper.emitted('started')).toHaveLength(1);
  await pick(1);
  await click('写信');
  expect(vi.mocked(startSuperLetter).mock.lastCall![2]).toMatchObject({
    pain: 1,
    product: 'XY-605A',
    follow_up: 'TEXT'
  });
});

it('没找过痛点时自动去找，每 4 秒看一次；等的时候可以自己写', async () => {
  vi.useFakeTimers();
  vi.mocked(findSuperPains).mockResolvedValue({ ...done, status: 'PENDING', items: [] } as never);
  await open(page({ pains: { status: '', items: [], error: '', finished_at: null } }));
  expect(findSuperPains).toHaveBeenCalledWith('c1', false);
  expect(dialog().textContent).toContain('正在从差评、官网里找');
  expect(button('写信').disabled).toBe(true);
  vi.mocked(fetchSuperLetter).mockResolvedValue(page() as never);
  await vi.advanceTimersByTimeAsync(4000);
  expect(dialog().textContent).toContain('座布撕裂');
  await vi.advanceTimersByTimeAsync(12_000);
  expect(fetchSuperLetter).toHaveBeenCalledTimes(2);
});

it('自己写一句：认出来的填进表单，没说到的不动', async () => {
  await open();
  await click('自己写一句');
  await type('自己写一句', '说他们椅子太重，先寄样品');
  vi.mocked(readSuperSentence).mockResolvedValue({ own_pain: '椅子太重', hook: 'SAMPLE' });
  await click('填进下面');
  expect(readSuperSentence).toHaveBeenCalledWith('c1', '说他们椅子太重，先寄样品');
  vi.mocked(startSuperLetter).mockResolvedValue('已排队');
  await click('写信');
  expect(vi.mocked(startSuperLetter).mock.lastCall![2]).toMatchObject({
    pain: null,
    own_pain: '椅子太重',
    hook: 'SAMPLE',
    product: 'XY-118D'
  });
});

it('在合作客户不能写，也不花钱找痛点；提交失败时窗口留着', async () => {
  const blocked = page({ blocked_reason: '在「在合作客户」名单里', pains: { status: '', items: [], error: '' } });
  await open(blocked);
  expect(dialog().textContent).toContain('在「在合作客户」名单里');
  expect(findSuperPains).not.toHaveBeenCalled();
  expect(button('写信').disabled).toBe(true);
  wrapper.unmount();
  await open();
  vi.mocked(startSuperLetter).mockRejectedValue(new Error('这个邮箱已经有一组'));
  await click('写信');
  expect(dialog().textContent).toContain('这个邮箱已经有一组');
  expect(wrapper.emitted('close')).toBeUndefined();
});
