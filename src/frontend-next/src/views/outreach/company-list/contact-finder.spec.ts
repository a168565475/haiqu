import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { addFoundContacts, fetchContactLookup, findContacts } from '@/api/outreach';
import ContactFinderDialog from './modules/contact-finder-dialog.vue';

vi.mock('@/api/outreach', () => ({
  fetchContactLookup: vi.fn(),
  findContacts: vi.fn(),
  findPersonEmail: vi.fn(),
  addFoundContacts: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));

const person = (email: string, added = false) => ({
  full_name: `联系人 ${email}`,
  title: 'Buyer',
  email,
  email_status: 'VALID',
  added
});
const lookup = (status: string, people: object[] = []) => ({
  id: 'l1',
  status,
  status_label: '查询中',
  channel: '渠道乙',
  channel_code: 'b',
  created_at: '2026-12-01T01:00:00Z',
  finished_at: null,
  credits_used: 2,
  error: '',
  people,
  extra: null
});
const page = (value: object | null) =>
  ({
    domain: 'sample.test',
    email_finder: '',
    finders: [
      { code: 'a', name: '渠道甲' },
      { code: 'b', name: '渠道乙' }
    ],
    lookup: value
  }) as never;

let wrapper: VueWrapper;
async function open() {
  wrapper = mount(ContactFinderDialog, {
    attachTo: document.body,
    props: { modelValue: true, companyId: 'c1', companyName: '虚构公司' },
    global: { plugins: [ElementPlus] }
  });
  await flushPromises();
}
async function click(text: string) {
  const found = [...document.body.querySelectorAll('button')].find(item => item.textContent?.trim().startsWith(text));
  found!.click();
  await flushPromises();
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

describe('查联系人', () => {
  it('没查过时用第一个渠道查，查询中自动刷新到完成', async () => {
    vi.useFakeTimers();
    vi.mocked(fetchContactLookup)
      .mockResolvedValueOnce(page(null))
      .mockResolvedValue(page(lookup('DONE', [person('a@sample.test')])));
    vi.mocked(findContacts).mockResolvedValue(page(lookup('RUNNING')));
    await open();
    await click('查联系人');
    expect(findContacts).toHaveBeenCalledWith('c1', { channel: 'a', force: false });
    await vi.advanceTimersByTimeAsync(2500);
    expect(fetchContactLookup).toHaveBeenCalledTimes(2);
    expect(document.body.textContent).toContain('a@sample.test');
    await vi.advanceTimersByTimeAsync(5000);
    expect(fetchContactLookup).toHaveBeenCalledTimes(2);
  });

  it('重新查沿用上次的渠道；只提交新勾选的人', async () => {
    const done = page(lookup('DONE', [person('old@sample.test', true), person('new@sample.test')]));
    vi.mocked(fetchContactLookup).mockResolvedValue(done);
    vi.mocked(findContacts).mockResolvedValue(done);
    vi.mocked(addFoundContacts).mockResolvedValue(done);
    await open();
    await click('重新查');
    expect(findContacts).toHaveBeenCalledWith('c1', { channel: 'b', force: true });
    const boxes = [...document.body.querySelectorAll<HTMLInputElement>('.el-table input[type="checkbox"]')];
    expect(boxes.map(item => item.disabled)).toEqual([true, false]);
    boxes[1].click();
    await flushPromises();
    await click('加进联系人');
    expect(addFoundContacts).toHaveBeenCalledWith('c1', 'l1', ['new@sample.test']);
    expect(wrapper.emitted('added')).toHaveLength(1);
  });
});
