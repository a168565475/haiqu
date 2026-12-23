import { defineComponent, h, provide } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter, routeLocationKey } from 'vue-router';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useListPage } from './use-list-page';
import type { ListResult, ListState } from './use-list-page';

const newFilters = () => ({ q: '', pending: false, delivery: [] as string[] });
type State = ListState<ReturnType<typeof newFilters>, string>;
interface Row {
  id: string;
}

const result = (id: string, totalPages = 1): ListResult<Row> => ({
  data: [{ id }],
  meta: { total: totalPages * 50, total_pages: totalPages }
});

const wrappers: Array<ReturnType<typeof mount>> = [];
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

async function setup(url: string, fetch: (state: State) => Promise<ListResult<Row>>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/list', '/other'].map(path => ({ path, component: { render: () => null } }))
  });
  await router.push(url);
  let list!: ReturnType<typeof useListPage<Row, ReturnType<typeof newFilters>>>;
  const Page = defineComponent(() => {
    list = useListPage<Row, ReturnType<typeof newFilters>>({
      filters: newFilters,
      ordering: '-id',
      fetch,
      errorMessage: () => '出错了'
    });
    return () => h('div');
  });
  wrappers.push(mount(Page, { global: { plugins: [router] } }));
  return { list, router };
}

/** 记录每次查询时的条件快照 */
function recordingFetch(reply: (state: State) => ListResult<Row> = () => result('1')) {
  const calls: State[] = [];
  return {
    calls,
    fetch: async (state: State) => {
      calls.push(JSON.parse(JSON.stringify(state)));
      return reply(state);
    }
  };
}

describe('useListPage', () => {
  it('从地址栏恢复筛选、页码、每页条数和排序', async () => {
    const { calls, fetch } = recordingFetch(() => result('1', 9));
    const { list } = await setup(
      '/list?q=椅&pending=1&delivery=2026-12-01,2026-12-31&page=3&page_size=20&ordering=id',
      fetch
    );
    await list.load();
    expect(calls).toEqual([
      {
        filters: { q: '椅', pending: true, delivery: ['2026-12-01', '2026-12-31'] },
        page: 3,
        pageSize: 20,
        ordering: 'id'
      }
    ]);
    expect(list.draft.q).toBe('椅');
  });

  it('地址栏里不合法的页码和条数按默认值处理', async () => {
    const { list } = await setup('/list?page=-2&page_size=9999', async () => result('1'));
    expect([list.state.page, list.state.pageSize]).toEqual([1, 50]);
  });

  it('未点查询的条件不参与翻页，查询后回到第一页并写入地址栏', async () => {
    const { calls, fetch } = recordingFetch(() => result('1', 5));
    const { list, router } = await setup('/list', fetch);
    await list.load();
    list.draft.q = ' 桌 ';
    await list.changePage(2);
    expect(calls.at(-1)).toMatchObject({ filters: { q: '' }, page: 2 });
    await list.search();
    await flushPromises();
    expect(calls.at(-1)).toMatchObject({ filters: { q: '桌' }, page: 1 });
    expect(router.currentRoute.value.query).toEqual({ q: '桌' });
  });

  it('控件清空给出 undefined 时恢复成默认值', async () => {
    const { calls, fetch } = recordingFetch();
    const { list } = await setup('/list?q=桌', fetch);
    Object.assign(list.draft, { q: undefined, delivery: undefined });
    await list.search();
    expect(calls.at(-1)?.filters).toEqual(newFilters());
  });

  it('重置清空条件和排序，保留每页条数', async () => {
    const { calls, fetch } = recordingFetch();
    const { list } = await setup('/list?q=桌&ordering=id&page_size=100', fetch);
    await list.reset();
    expect(calls.at(-1)).toEqual({ filters: newFilters(), page: 1, pageSize: 100, ordering: '-id' });
  });

  it('只采用最后一次查询的结果', async () => {
    const pending: Array<(value: ListResult<Row>) => void> = [];
    const { list } = await setup(
      '/list',
      () =>
        new Promise(resolve => {
          pending.push(resolve);
        })
    );
    const first = list.load();
    const second = list.load();
    pending[1](result('新'));
    await second;
    pending[0](result('旧'));
    await first;
    expect(list.rows.value).toEqual([{ id: '新' }]);
    expect(list.loading.value).toBe(false);
  });

  it('当前页超出范围时退到最后一页', async () => {
    const { calls, fetch } = recordingFetch(() => result('1', 2));
    const { list } = await setup('/list?page=5', fetch);
    await list.load();
    expect(calls.map(call => call.page)).toEqual([5, 2]);
  });

  it('失败时显示报错并清空旧数据，重试成功后恢复', async () => {
    const fetch = vi.fn().mockRejectedValueOnce(new Error('x')).mockResolvedValue(result('1'));
    const { list } = await setup('/list', fetch);
    await list.load();
    expect([list.error.value, list.rows.value.length]).toEqual(['出错了', 0]);
    await list.load();
    expect([list.error.value, list.rows.value.length]).toEqual(['', 1]);
  });

  it('带着新条件再次打开同一列表时按新条件查询', async () => {
    const { calls, fetch } = recordingFetch();
    const { list, router } = await setup('/list', fetch);
    await list.load();
    await router.push('/list?q=床');
    await flushPromises();
    expect(calls.at(-1)?.filters.q).toBe('床');
  });

  it('已切到别的页面时不改那一页的地址', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: ['/list', '/other'].map(path => ({ path, component: { render: () => null } }))
    });
    await router.push('/list?q=床');
    let list!: ReturnType<typeof useListPage<Row, ReturnType<typeof newFilters>>>;
    const Page = defineComponent(() => {
      list = useListPage({
        filters: newFilters,
        ordering: '-id',
        fetch: async () => result('1'),
        errorMessage: () => ''
      });
      return () => h('div');
    });
    const frozen = { ...router.currentRoute.value } as RouteLocationNormalizedLoaded;
    // 与外壳的 page-host 一样，由父组件给后台页签提供它自己的地址
    const Host = defineComponent(() => {
      provide(routeLocationKey, frozen);
      return () => h(Page);
    });
    wrappers.push(mount(Host, { global: { plugins: [router] } }));
    await router.push('/other');
    list.draft.q = '椅';
    await list.search();
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/other');
  });
});
