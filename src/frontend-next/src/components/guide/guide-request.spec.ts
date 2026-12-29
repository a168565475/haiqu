import { nextTick, reactive, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { routeLocationKey } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { pageActiveKey } from '@/composables/usePageActive';
import { page } from '@/test/guide';
import GuideEntry from '@/views/workshop/guide/guide-entry.vue';
import type { DocGuide } from './doc-guide';
import DocGuideEntry from './doc-guide-entry.vue';
import { EXPIRES_AFTER, guideRequested, requestGuide } from './guide-request';

const load = vi.fn();
const guide = (key: string, title: string): DocGuide<string> => ({
  key,
  title,
  question: '哪张单？',
  placeholder: '打单号',
  empty: '没有。',
  load
});
const receiving = guide('receiving', '教我收货');
const request = { path: '/purchase-inbound', key: 'receiving', keyword: 'HT1' };
const picker = () => page.find('[data-testid="guide-task-picker"]').exists();

const active = ref(true);
const route = reactive({ path: '/purchase-inbound' });
function entry(guides = [receiving], disabled = false) {
  return mount(DocGuideEntry, {
    props: { guides, disabled },
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      provide: { [routeLocationKey as symbol]: route, [pageActiveKey as symbol]: active }
    }
  });
}
let wrapper: ReturnType<typeof entry>;

beforeEach(() => {
  load.mockResolvedValue([]);
  active.value = true;
});
afterEach(() => {
  wrapper.unmount();
  requestGuide();
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

describe('智能体要求的引导', () => {
  it('页面一打开就弹出选单窗口，按说过的单号找，只弹一次', async () => {
    requestGuide(request);
    wrapper = entry([guide('other', '教我别的'), receiving]);
    await vi.waitFor(() => expect(picker()).toBe(true));
    await flushPromises();
    expect(load).toHaveBeenCalledExactlyOnceWith('HT1');
    expect(guideRequested()).toBeUndefined();
  });

  it('页面已经开着也弹；窗口开着时换了单号，按新的找', async () => {
    wrapper = entry();
    requestGuide({ ...request, keyword: '' });
    await vi.waitFor(() => expect(load).toHaveBeenCalledWith(''));
    requestGuide({ ...request, keyword: 'HT2' });
    await vi.waitFor(() => expect(load).toHaveBeenLastCalledWith('HT2'));
  });

  it('不用先选任务单的，直接交给页面开始', async () => {
    requestGuide({ path: '/purchase-inbound', key: 'assign', keyword: '' });
    wrapper = mount(GuideEntry, {
      props: { topics: ['report'], extras: [{ key: 'assign', title: '教我派工' }] },
      attachTo: document.body,
      global: {
        plugins: [ElementPlus],
        provide: { [routeLocationKey as symbol]: route, [pageActiveKey as symbol]: active }
      }
    }) as never;
    await flushPromises();
    expect(wrapper.emitted('extra')).toEqual([['assign']]);
    expect(picker()).toBe(false);
  });

  it('别的页面、没有这项引导的，不弹', async () => {
    wrapper = entry([guide('other', '教我别的')]);
    requestGuide(request);
    await nextTick();
    expect(picker()).toBe(false);
    requestGuide();
    wrapper.unmount();
    wrapper = entry();
    requestGuide({ ...request, path: '/purchase-inbound/records' });
    await flushPromises();
    expect(picker()).toBe(false);
  });

  it('当时没有这个入口的，过几秒作废，以后有了也不会凭空弹出来', async () => {
    vi.useFakeTimers();
    wrapper = entry([guide('other', '教我别的')]);
    requestGuide(request);
    await vi.advanceTimersByTimeAsync(EXPIRES_AFTER - 100);
    expect(guideRequested()).toEqual(request);
    await vi.advanceTimersByTimeAsync(200);
    expect(guideRequested()).toBeUndefined();
    vi.useRealTimers();
    await wrapper.setProps({ guides: [receiving] });
    await flushPromises();
    expect(picker()).toBe(false);
  });

  it('在后台的页面不抢，回到前台才弹', async () => {
    active.value = false;
    wrapper = entry();
    requestGuide(request);
    await nextTick();
    expect(guideRequested()).toEqual(request);
    active.value = true;
    await vi.waitFor(() => expect(picker()).toBe(true));
  });
});
