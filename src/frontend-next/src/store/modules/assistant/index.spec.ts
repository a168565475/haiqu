import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import type { AssistantTurn } from '@/types/assistant';
import { useAssistantStore } from './index';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);

function turn(values: Partial<AssistantTurn> = {}): AssistantTurn {
  return {
    id: 't1',
    conversation_id: 'c1',
    number: 1,
    question: '黑色圆管还有多少？',
    about: null,
    status: 'RUNNING',
    status_label: '处理中',
    active: true,
    queue_ahead: 0,
    answer: '',
    error: '',
    links: {},
    actions: [],
    followups: [],
    warnings: [],
    steps: [],
    memories: [],
    uploads: [],
    exports: [],
    drafts: [],
    picks: [],
    proposals: [],
    tasks: [],
    watches: [],
    schedules: [],
    unfinished: false,
    reported: false,
    useful: null,
    report_note: '',
    created_at: '2026-12-24T06:00:00Z',
    finished_at: null,
    ...values
  };
}
const done = (values: Partial<AssistantTurn> = {}) =>
  turn({ status: 'DONE', active: false, answer: '320 根', ...values });

describe('企业智能体对话', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.resetAllMocks();
    setActivePinia(createPinia());
    mocked.fetchAssistantStatus.mockResolvedValue({
      can_use: true,
      can_manage: false,
      enabled: true,
      testing: false,
      remembers: true,
      reads_files: true,
      reads_originals: false,
      runs_tasks: true,
      reason: ''
    });
  });
  afterEach(() => vi.useRealTimers());

  it('后台任务在做时隔一会儿看一次进度；聊天照常；做完就停，窗口收着时亮红点', async () => {
    const store = useAssistantStore();
    const task = {
      id: 'k1',
      goal: '三张单过一遍',
      status: 'RUNNING',
      status_label: '处理中',
      active: true,
      steps: [
        { title: '一', state: 'DONE' },
        { title: '二', state: 'WAITING' }
      ],
      answer: '',
      error: '',
      links: {},
      created_at: '2026-12-25T06:00:00Z',
      finished_at: null
    } as const;
    const working = done({ tasks: [{ ...task, steps: [...task.steps] }] });
    const finished = done({
      tasks: [
        {
          ...task,
          steps: [...task.steps],
          status: 'DONE',
          active: false,
          answer: '好了'
        }
      ]
    });
    mocked.fetchConversation.mockResolvedValue({
      id: 'c1',
      title: 't',
      last_turn_at: '',
      active: false,
      turns: [working]
    });
    store.opened = false;
    await store.openConversation('c1');
    expect(store.activeTurn).toBeNull(); // 不挡着接着问
    mocked.pollTurn.mockResolvedValueOnce(working).mockRejectedValueOnce(new Error('断网')).mockResolvedValue(finished);
    await vi.advanceTimersByTimeAsync(3000);
    expect(mocked.pollTurn).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(3000); // 这次断网，隔久一点再看
    await vi.advanceTimersByTimeAsync(3000);
    expect(mocked.pollTurn).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(7000);
    expect(mocked.pollTurn).toHaveBeenCalledTimes(3);
    expect(store.turns[0].tasks[0].answer).toBe('好了');
    expect(store.unread).toBe(true);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(mocked.pollTurn).toHaveBeenCalledTimes(3);
  });

  it('换了对话就不再看原来的后台任务；停止后跟着变', async () => {
    const store = useAssistantStore();
    const task = {
      id: 'k1',
      goal: 'g',
      status: 'QUEUED' as const,
      status_label: '排队中',
      active: true,
      steps: [{ title: '一', state: 'WAITING' as const }],
      answer: '',
      error: '',
      links: {},
      created_at: '',
      finished_at: null
    };
    mocked.fetchConversation.mockResolvedValue({
      id: 'c1',
      title: 't',
      last_turn_at: '',
      active: false,
      turns: [done({ tasks: [task] })]
    });
    await store.openConversation('c1');
    mocked.stopTask.mockResolvedValue({
      ...task,
      status: 'STOPPED',
      active: false
    });
    await store.stopTask('t1', 'k1');
    expect(store.turns[0].tasks[0].status).toBe('STOPPED');
    await store.openConversation('c1');
    store.newConversation();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(mocked.pollTurn).not.toHaveBeenCalled();
  });

  it('对话已经删了或过期清掉，直说，不报错', async () => {
    const store = useAssistantStore();
    mocked.fetchConversation.mockRejectedValue(
      Object.assign(new Error('404'), { isAxiosError: true, response: { status: 404, data: {} } })
    );
    await store.openConversation('gone');
    expect(store.errorText).toBe('这段对话已经删除，或者过期清掉了。');
  });

  it('去掉的附件从服务器删掉，还在传的传完也删', async () => {
    const store = useAssistantStore();
    mocked.deleteFile.mockResolvedValue(undefined);
    const file = (id: string) =>
      ({
        id,
        kind: 'UPLOAD',
        name: 'a.csv',
        size_bytes: 1,
        state: 'NEW',
        error: '',
        created_at: '',
        expires_at: ''
      }) as const;
    mocked.uploadFile.mockResolvedValueOnce(file('f1'));
    await store.attach(new File(['x'], 'a.csv'), false);
    store.detach(store.attachments[0].key);
    expect(mocked.deleteFile).toHaveBeenCalledWith('f1');
    let finish = (_: ReturnType<typeof file>) => {};
    mocked.uploadFile.mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const uploading = store.attach(new File(['x'], 'b.csv'), false);
    expect(store.uploading).toBe(true);
    store.detach(store.attachments[0].key);
    finish(file('f2'));
    await uploading;
    expect(mocked.deleteFile).toHaveBeenLastCalledWith('f2');
    expect(store.attachments).toEqual([]);
  });

  it('发问后一直取到答完，同时只有一个取进度的请求', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValueOnce(turn({ answer: '还有' })).mockResolvedValueOnce(done());
    await store.send('黑色圆管还有多少？', '/boms');
    expect(mocked.askAssistant).toHaveBeenCalledWith({
      question: '黑色圆管还有多少？',
      conversation_id: undefined,
      page: '/boms'
    });
    expect(store.activeTurn?.id).toBe('t1');
    expect(await store.send('再问', '/')).toBe(false);
    await vi.advanceTimersByTimeAsync(700);
    expect(store.turns[0].answer).toBe('还有');
    await vi.advanceTimersByTimeAsync(700);
    expect(store.turns[0].answer).toBe('320 根');
    await vi.advanceTimersByTimeAsync(10_000);
    expect(mocked.pollTurn).toHaveBeenCalledTimes(2);
  });

  it('等太久就放慢，连续失败就停并说明', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValue(turn());
    await store.send('问', '/');
    await vi.advanceTimersByTimeAsync(31_000);
    const before = mocked.pollTurn.mock.calls.length;
    await vi.advanceTimersByTimeAsync(3_000);
    expect(mocked.pollTurn.mock.calls.length - before).toBeLessThanOrEqual(2);
    mocked.pollTurn.mockRejectedValue(new Error('断网'));
    await vi.advanceTimersByTimeAsync(20_000);
    expect(store.errorText).toContain('取不到回答');
  });

  it('收着的时候答完了要提醒，打开就算看过；开着的不提醒', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValue(done());
    store.opened = true;
    await store.send('圆管还有多少？', '/');
    await vi.advanceTimersByTimeAsync(1_000);
    expect(store.unread).toBe(false);
    store.opened = false;
    await store.send('方管呢？', '/');
    await vi.advanceTimersByTimeAsync(1_000);
    expect(store.unread).toBe(true);
    store.opened = true;
    await Promise.resolve();
    expect(store.unread).toBe(false);
  });

  it('要求打开的页面只打开一次，看历史时不再打开', async () => {
    const store = useAssistantStore();
    const opener = vi.fn();
    store.setPageOpener(opener);
    const guide = { name: '报工', key: 'report', keyword: '' };
    const actions = [
      { title: '生产任务单 HT1', path: '/production-tasks/1', now: true, guide },
      { title: '采购跟踪', path: '/purchase-tracking', now: false }
    ];
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValueOnce(turn({ actions })).mockResolvedValueOnce(done({ actions }));
    await store.send('打开 HT1', '/');
    await vi.advanceTimersByTimeAsync(1_400);
    expect(opener.mock.calls).toEqual([['/production-tasks/1', guide]]);
    mocked.fetchConversation.mockResolvedValue({
      id: 'c2',
      title: '旧的',
      last_turn_at: '',
      active: false,
      turns: [done({ id: 't9', conversation_id: 'c2', actions })]
    });
    await store.openConversation('c2');
    await vi.advanceTimersByTimeAsync(5_000);
    expect(opener).toHaveBeenCalledTimes(1);
  });

  it('换了人就清空，旧请求晚到也不会显示', async () => {
    const store = useAssistantStore();
    await store.syncIdentity('1:0');
    expect(store.usable).toBe(true);
    let finish: (value: AssistantTurn) => void = () => {};
    mocked.askAssistant.mockReturnValue(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    store.draft = '没发的字';
    const sending = store.send('上一个人的问题', '/');
    await store.syncIdentity('2:1');
    finish(turn());
    await sending;
    expect(store.turns).toEqual([]);
    expect(store.draft).toBe('');
    await vi.advanceTimersByTimeAsync(5_000);
    expect(mocked.pollTurn).not.toHaveBeenCalled();
    store.draft = '留着';
    await store.syncIdentity('2:1');
    expect(store.draft).toBe('留着');
  });

  it('问完就新建对话，旧回答不会跑进新对话', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValue(done());
    await store.send('问', '/');
    store.newConversation();
    await vi.advanceTimersByTimeAsync(5_000);
    expect(store.turns).toEqual([]);
  });

  it('打开还在回答的对话会接着取进度', async () => {
    const store = useAssistantStore();
    mocked.fetchConversation.mockResolvedValue({
      id: 'c1',
      title: '圆管',
      last_turn_at: '',
      active: true,
      turns: [turn()]
    });
    mocked.pollTurn.mockResolvedValue(done());
    await store.openConversation('c1');
    await vi.advanceTimersByTimeAsync(700);
    expect(store.turns[0].status).toBe('DONE');
  });

  it('停止的结果回来得晚，不影响已经切过去的对话', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockResolvedValue(turn());
    mocked.pollTurn.mockResolvedValue(turn());
    await store.send('问', '/');
    let finish: (value: AssistantTurn) => void = () => {};
    mocked.stopTurn.mockReturnValue(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const stopping = store.stop();
    const other = { id: 't2', conversation_id: 'c2' };
    mocked.fetchConversation.mockResolvedValue({
      id: 'c2',
      title: '另一个',
      last_turn_at: '',
      active: true,
      turns: [turn(other)]
    });
    mocked.pollTurn.mockResolvedValue(done(other));
    await store.openConversation('c2');
    finish(done({ status: 'STOPPED' }));
    await stopping;
    await vi.advanceTimersByTimeAsync(700);
    expect(store.turns.map(item => [item.id, item.status])).toEqual([['t2', 'DONE']]);
  });

  it('没发出去要说明原因', async () => {
    const store = useAssistantStore();
    mocked.askAssistant.mockRejectedValue({
      isAxiosError: true,
      response: { status: 403, data: { error: { message: '今天的 AI 额度用完了' } } }
    });
    expect(await store.send('问', '/')).toBe(false);
    expect(store.errorText).toBe('今天的 AI 额度用完了');
  });
});
