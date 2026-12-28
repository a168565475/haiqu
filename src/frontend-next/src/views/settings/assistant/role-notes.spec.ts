import type { Component } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import type { AssistantIssue, AssistantRoleNote } from '@/types/assistant';
import IssueList from './modules/issue-list.vue';
import RoleNoteList from './modules/role-note-list.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const roles = [
  { id: 'r1', name: '采购' },
  { id: 'r2', name: '仓管' }
];
const note = (values: Partial<AssistantRoleNote> = {}): AssistantRoleNote => ({
  id: 'n1',
  kind: 'NOTE',
  kind_label: '岗位说明',
  phrase: '',
  text: '超期按约定到货日算',
  roles: [roles[0]],
  everyone: false,
  status: 'PROPOSED',
  status_label: '待审核',
  proposer: '王示例',
  reviewer: '',
  reviewed_at: null,
  created_at: '2026-12-24T06:00:00Z',
  hint: '',
  seen: '',
  examples: [],
  ...values
});
const hint = '这句像是现在的数，请确认写的是规则不是现状。';

async function open(component: Component) {
  mount(component, { global: { plugins: [ElementPlus] }, attachTo: document.body });
  await flushPromises();
}
async function press(text: string) {
  [...document.querySelectorAll('button')].find(button => button.textContent?.trim() === text)!.click();
  await flushPromises();
}
async function write(value: string) {
  const area = [...document.querySelectorAll('textarea')].at(-1)!;
  area.value = value;
  area.dispatchEvent(new Event('input'));
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  document.body.innerHTML = '';
  mocked.fetchRoleNotes.mockResolvedValue({ rows: [note()], roles });
});

describe('岗位知识', () => {
  it('员工提议的可以改了字再通过', async () => {
    mocked.saveRoleNote.mockResolvedValue(note({ status: 'APPROVED' }));
    await open(RoleNoteList);
    expect(document.body.textContent).toContain('王示例');
    await press('审核');
    await write('说超期都按约定到货日算');
    await press('通过');
    expect(mocked.saveRoleNote).toHaveBeenCalledWith(
      'n1',
      expect.objectContaining({ kind: 'NOTE', text: '说超期都按约定到货日算', role_ids: ['r1'], everyone: false })
    );
    expect(mocked.fetchRoleNotes).toHaveBeenCalledTimes(2);
  });

  it('像现在的数时，审核和保存都提醒', async () => {
    const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue(undefined as never);
    const row = note({ text: '库存低于 100 根的先列出来', hint });
    mocked.fetchRoleNotes.mockResolvedValue({ rows: [row], roles });
    mocked.saveRoleNote.mockResolvedValue({ ...row, status: 'APPROVED' });
    await open(RoleNoteList);
    expect(document.body.textContent).toContain(hint);
    await press('审核');
    expect(document.querySelector('[role="alert"].text-warning')?.textContent).toBe(hint);
    await press('通过');
    expect(warn).toHaveBeenCalledWith(expect.objectContaining({ message: expect.stringContaining(hint) }));
  });

  it('程序提的做法写明出现几次、附上例子，只能给岗位用', async () => {
    const way = note({
      kind: 'WAY',
      kind_label: '做法',
      text: '采购查完没下单的料后，常接着开采购单。',
      proposer: '',
      seen: '最近 30 天出现 5 次，3 个人',
      examples: ['… 还有哪些料没下单']
    });
    mocked.fetchRoleNotes.mockResolvedValue({ rows: [way], roles });
    mocked.saveRoleNote.mockResolvedValue({ ...way, status: 'APPROVED' });
    await open(RoleNoteList);
    expect(document.body.textContent).toContain('最近 30 天出现 5 次，3 个人');
    expect(document.body.textContent).toContain('程序');
    await press('审核');
    const dialog = document.querySelector('[role="dialog"]')!;
    expect(dialog.textContent).toContain('… 还有哪些料没下单');
    expect(dialog.textContent).toContain('不会因此自己去办');
    expect(dialog.textContent).not.toContain('所有岗位都用');
    expect(dialog.querySelector('textarea')!.getAttribute('maxlength')).toBe('80');
    await press('通过');
    expect(mocked.saveRoleNote).toHaveBeenCalledWith('n1', expect.objectContaining({ kind: 'WAY', role_ids: ['r1'] }));
  });

  it('待审核的可以不通过，生效的可以停用，停用的可以再启用', async () => {
    mocked.turnDownRoleNote.mockResolvedValue(note({ status: 'REJECTED' }));
    await open(RoleNoteList);
    await press('审核');
    await press('不通过');
    expect(mocked.turnDownRoleNote).toHaveBeenCalledWith('n1');
    document.body.innerHTML = '';
    mocked.fetchRoleNotes.mockResolvedValue({ rows: [note({ status: 'APPROVED', status_label: '生效' })], roles });
    await open(RoleNoteList);
    await press('修改');
    await press('停用');
    expect(mocked.turnDownRoleNote).toHaveBeenCalledTimes(2);
    document.body.innerHTML = '';
    mocked.fetchRoleNotes.mockResolvedValue({ rows: [note({ status: 'DISABLED', status_label: '停用' })], roles });
    mocked.saveRoleNote.mockResolvedValue(note({ status: 'APPROVED' }));
    await open(RoleNoteList);
    await press('启用');
    const buttons = [...document.querySelectorAll('footer button, .app-window-dialog button')];
    expect(buttons.map(button => button.textContent?.trim())).not.toContain('停用');
  });

  it('没写内容、没选岗位时不能保存', async () => {
    await open(RoleNoteList);
    await press('新增');
    const save = [...document.querySelectorAll('button')].find(button => button.textContent?.trim() === '保存')!;
    expect(save.disabled).toBe(true);
    await write('先说结论');
    expect(save.disabled).toBe(true);
  });
});

describe('从错题加进岗位说明', () => {
  const issue: AssistantIssue = {
    id: 't1',
    employee: '王示例',
    question: '哪些超期了',
    answer: '没有',
    error: '',
    steps: [],
    unverified: [],
    model_name: '',
    prompt_version: '',
    created_at: '2026-12-24T06:00:00Z',
    reported_at: '2026-12-24T06:00:00Z',
    report_note: '',
    issue_kind: 'MODEL',
    issue_kind_label: '模型答错',
    issue_note: '采购说超期是按约定到货日算',
    closed: false,
    roles: [roles[0], { id: 'gone', name: '已停用的岗位' }]
  };

  it('岗位按提问人预选，备注当底稿，文字由管理员改', async () => {
    mocked.fetchAssistantIssues.mockResolvedValue([issue]);
    mocked.addRoleNote.mockResolvedValue(note({ status: 'APPROVED' }));
    await open(IssueList);
    await press('处理');
    await press('加进岗位说明');
    expect([...document.querySelectorAll('textarea')].at(-1)!.value).toBe('采购说超期是按约定到货日算');
    await write('超期按约定到货日算');
    [...document.querySelectorAll('button')]
      .filter(button => button.textContent?.trim() === '保存')
      .at(-1)!
      .click();
    await flushPromises();
    expect(mocked.addRoleNote).toHaveBeenCalledWith(
      expect.objectContaining({ kind: 'NOTE', text: '超期按约定到货日算', role_ids: ['r1'], issue_id: 't1' })
    );
    expect(mocked.updateAssistantIssue).not.toHaveBeenCalled();
  });
});
