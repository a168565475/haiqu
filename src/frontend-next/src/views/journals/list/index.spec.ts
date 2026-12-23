import { defineComponent, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/stores/auth';
import type { WorkJournal } from '@/types/workJournals';
import WorkJournals from './index.vue';

const api = vi.hoisted(() => ({ getJournalDay: vi.fn(), getJournalStatistics: vi.fn() }));
vi.mock('@/api/workJournals', async original => ({ ...(await original<object>()), ...api }));

function entry(id: string, author: string, dept: string): WorkJournal {
  return {
    id,
    author,
    departments: [dept],
    template_id: id,
    template: `${dept}日报`,
    submitted_at: 1797069600,
    fields: [
      { title: '进展', text: `换行\n<img src=x> ${id}` },
      { title: '备注', text: '' }
    ]
  };
}
const first = entry('one', '甲', '一组');
const second = entry('two', '乙', '二组');

function day(data: WorkJournal[]) {
  return { data, saved_at: '2026-12-12T16:01:23Z', etag: '"saved"' };
}

function render() {
  const wrapper = mount(WorkJournals, {
    global: {
      stubs: {
        AppWindowDialog: {
          props: ['modelValue'],
          template: '<section v-if="modelValue" role="dialog"><slot /></section>'
        },
        ElSelect: {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template:
            '<select :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value)"><option value="" /><slot /></select>'
        },
        ElOption: { props: ['value', 'label'], template: '<option :value="value">{{ label }}</option>' }
      }
    }
  });
  wrappers.push(wrapper);
  return wrapper;
}

const wrappers: ReturnType<typeof mount>[] = [];
beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-12-12T16:05:00Z'));
  setActivePinia(createPinia());
  useAuthStore().user = {
    id: 42,
    username: 'reader',
    display_name: '阅读员',
    is_superuser: false,
    data_scope: 'ALL',
    permissions: ['wecom.view_workjournal'],
    employee: { id: '42', employee_code: 'USER', display_name: '阅读员', status: 'ACTIVE' }
  };
  api.getJournalDay.mockResolvedValue(day([first, second]));
  api.getJournalStatistics.mockResolvedValue([]);
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.useRealTimers();
});

describe('工作日志', () => {
  it('切回标签重新读取并定位原日志，无权继续查看时不显示旧正文', async () => {
    const visible = ref(true);
    const view = mount(
      defineComponent({
        components: { WorkJournals },
        setup: () => ({ visible }),
        template: '<KeepAlive><WorkJournals v-if="visible" /></KeepAlive>'
      }),
      { global: { stubs: { JournalStatisticsDialog: true, ElSelect: true, ElDatePicker: true } } }
    );
    wrappers.push(view);
    await flushPromises();
    await view.get('[aria-label="下一篇"]').trigger('click');
    visible.value = false;
    await flushPromises();
    visible.value = true;
    await flushPromises();
    expect(api.getJournalDay).toHaveBeenCalledTimes(2);
    expect(view.get('article').text()).toContain('乙');
    visible.value = false;
    await flushPromises();
    api.getJournalDay.mockResolvedValueOnce(day([first]));
    visible.value = true;
    await flushPromises();
    expect(view.get('article').text()).not.toContain('乙');
    expect(view.get('article').text()).toContain('甲');
  });
  it('按北京时间默认昨天，选择日志可连读，正文保留换行且不执行 HTML', async () => {
    const view = render();
    await flushPromises();
    expect(api.getJournalDay.mock.calls[0]?.[0]).toBe('2026-12-12');
    expect(api.getJournalDay.mock.calls[0]?.[2]).toBeUndefined();
    expect(view.get('.saved-at').text()).toBe('上次保存 2026-12-13 00:01');
    expect(view.get('article').text()).toContain('甲');
    expect(view.get('.answer p').element.textContent).toBe('换行\n<img src=x> one');
    expect(view.find('article img').exists()).toBe(false);
    expect(view.get('article').text()).toContain('—');
    await view.get('[aria-label="下一篇"]').trigger('click');
    expect(view.get('article').text()).toContain('乙');
    expect(view.get('[aria-label="下一篇"]').attributes('disabled')).toBeDefined();
    await view.get('.record').trigger('click');
    expect(view.get('article').text()).toContain('一组日报');
    expect(api.getJournalDay).toHaveBeenCalledTimes(1);
  });

  it('搜索、部门和模板同时生效，能清空无匹配条件', async () => {
    const view = render();
    await flushPromises();
    await view.get('input[aria-label="搜索姓名或日志内容"]').setValue('TWO');
    expect(view.findAll('.record')).toHaveLength(1);
    expect(view.get('mark').text()).toBe('two');
    expect(view.get('article').text()).toContain('二组');
    await view.get('[aria-label="部门"]').setValue('一组');
    expect(view.text()).toContain('没有匹配');
    await view.get('.journal-state button').trigger('click');
    expect(view.findAll('.record')).toHaveLength(2);
    await view.get('[aria-label="汇报模板"]').setValue('two');
    expect(view.get('article').text()).toContain('乙');
    await view.get('input[aria-label="搜索姓名或日志内容"]').setValue('甲');
    expect(view.find('article').exists()).toBe(false);
  });

  it('正文按字面匹配并显示命中片段，不把搜索词或企微内容当成代码', async () => {
    const field = `${'说明'.repeat(90)} (A+B) [未交] <img src=x>`;
    api.getJournalDay.mockResolvedValueOnce(day([{ ...first, fields: [{ title: '原文', text: field }] }]));
    const view = render();
    await flushPromises();
    const input = view.get('input[aria-label="搜索姓名或日志内容"]');
    await input.setValue('(a+b) [未交]');
    expect(view.get('.preview').text()).toContain('(A+B) [未交]');
    expect(view.get('mark').text()).toBe('(A+B) [未交]');
    expect(view.get('.answer p').element.textContent).toBe(field);
    await input.setValue('<img');
    expect(view.get('mark').text()).toBe('<img');
    expect(view.find('article img').exists()).toBe(false);
    await input.setValue('.*');
    expect(view.text()).toContain('没有匹配');
  });

  it('旧日期的迟到响应不能覆盖新日期，空结果能返回前一天', async () => {
    let resolve!: (rows: ReturnType<typeof day>) => void;
    api.getJournalDay
      .mockReturnValueOnce(
        new Promise(done => {
          resolve = done;
        })
      )
      .mockResolvedValueOnce(day([]));
    const view = render();
    expect(view.text()).toContain('正在读取');
    await view.get('[aria-label="后一天"]').trigger('click');
    await flushPromises();
    expect(api.getJournalDay.mock.calls[1]?.[0]).toBe('2026-12-13');
    expect(api.getJournalDay.mock.calls[0]?.[1].aborted).toBe(true);
    resolve(day([first]));
    await flushPromises();
    expect(view.text()).toContain('当天暂无提交记录');
    await view.get('.journal-state button').trigger('click');
    await flushPromises();
    expect(view.findAll('.record')).toHaveLength(2);
    expect(api.getJournalDay.mock.calls[2]?.[2]).toBeUndefined();
  });

  it('只有刷新携带当前日期版本，读取失败保留选中文章，成功后移除已撤回的文章', async () => {
    const view = render();
    await flushPromises();
    await view.get('[aria-label="下一篇"]').trigger('click');
    api.getJournalDay.mockRejectedValueOnce({ isAxiosError: true, response: { status: 502 } });
    await view.get('[aria-label="刷新"]').trigger('click');
    await flushPromises();
    expect(api.getJournalDay.mock.calls[1]?.[2]).toBe('"saved"');
    expect(view.get('.stale').text()).toContain('上次保存');
    expect(view.findAll('.record')).toHaveLength(2);
    expect(view.get('article').text()).toContain('乙');
    api.getJournalDay.mockResolvedValueOnce({ ...day([first]), etag: '"new"', saved_at: '2026-12-12T16:04:00Z' });
    await view.get('.stale button').trigger('click');
    await flushPromises();
    expect(api.getJournalDay.mock.calls[2]?.[2]).toBe('"saved"');
    expect(view.find('.stale').exists()).toBe(false);
    expect(view.get('.saved-at').text()).toContain('00:04');
    expect(view.findAll('.record')).toHaveLength(1);
    expect(view.get('article').text()).toContain('甲');
    await view.get('[aria-label="前一天"]').trigger('click');
    await flushPromises();
    expect(api.getJournalDay.mock.calls[3]?.[2]).toBeUndefined();
  });

  it('曾经查过的空日刷新失败，保留原来的保存时间和空日说明', async () => {
    api.getJournalDay.mockResolvedValueOnce(day([]));
    const view = render();
    await flushPromises();
    api.getJournalDay.mockRejectedValueOnce(new Error('network'));
    await view.get('[aria-label="刷新"]').trigger('click');
    await flushPromises();
    expect(view.get('[role=alert]').text()).toContain('上次保存');
    expect(view.get('.journal-state').text()).toContain('当天暂无提交记录');
    expect(view.get('.saved-at').text()).toContain('00:01');
  });

  it('未授权时不发请求，刷新遇到权限取消时清空正文', async () => {
    useAuthStore().user!.permissions = ['attendance.view_attendance'];
    const view = render();
    expect(view.text()).toContain('无权');
    expect(api.getJournalDay).not.toHaveBeenCalled();
    useAuthStore().user!.permissions = ['wecom.view_workjournal'];
    await flushPromises();
    expect(view.find('article').exists()).toBe(true);
    api.getJournalDay.mockRejectedValueOnce({ isAxiosError: true, response: { status: 403 } });
    await view.get('.actions button').trigger('click');
    await flushPromises();
    expect(view.find('article').exists()).toBe(false);
    expect(view.find('.saved-at').exists()).toBe(false);
    expect(view.text()).toContain('无权');
  });

  it('失败和空结果分开，重试后按选中模板查真实统计周期', async () => {
    api.getJournalDay.mockRejectedValueOnce(new Error('network'));
    const view = render();
    await flushPromises();
    expect(view.get('[role=alert]').text()).toContain('读取失败');
    await view.get('.journal-state button').trigger('click');
    await flushPromises();
    await view.get('[aria-label="下一篇"]').trigger('click');
    await view.get('.actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.getJournalStatistics.mock.calls[0]?.slice(0, 2)).toEqual(['2026-12-12', 'two']);
    expect(view.get('[role=dialog]').text()).toContain('暂未返回');
    expect(view.find('.stat-row').exists()).toBe(false);
    api.getJournalStatistics.mockResolvedValueOnce([
      { start: 1797001200, end: 1797087600, submitted: ['甲'], late: ['甲'], missing: ['乙'] }
    ]);
    await view.get('[aria-label="统计模板"]').setValue('one');
    await flushPromises();
    expect(view.get('[role=dialog]').text()).toContain('2026-12-11 23:00');
    expect(view.findAll('.stat-row').map(row => row.get('span').text())).toEqual(['甲', '甲', '乙']);
  });
});
