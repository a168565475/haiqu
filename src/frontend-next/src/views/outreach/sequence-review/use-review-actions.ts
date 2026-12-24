import { computed } from 'vue';
import { ElMessageBox } from 'element-plus';
import { editSequenceLetter, editSequencePoster, sequenceAction, updateSequenceValues } from '@/api/outreach';
import type { SequencePosterInput } from '@/types/outreach';
import { valueNames } from './letter-pieces';
import type { ReviewState } from './use-sequence-review';

/** 审核页的各种提交；会发信、停信、覆盖改动的都先确认 */
export function useReviewActions(state: ReviewState) {
  const { id, etag, step, form, variant, detail, editing, letterForm, dirty, isSuper, editedLetters, saveError, run } =
    state;

  /** 实际发给客户的是哪种语言 */
  const sendingLabel = computed(() => {
    const current = detail.value;
    return current?.local_language && !current.send_english ? `${current.local_language_label}版` : '英文版';
  });

  function setSendEnglish(english: boolean) {
    return run('language', () => sequenceAction(id.value, 'send-language', etag.value, { english }), {
      done: english ? '这组改发英文版' : `这组发${detail.value?.local_language_label}版`,
      keepForm: true
    });
  }

  function retranslate() {
    return run('translate', () => sequenceAction(id.value, 'retranslate', etag.value), {
      done: '已重新翻译',
      keepForm: true
    });
  }

  function aiCheck() {
    return run('check', () => sequenceAction(id.value, 'ai-check', etag.value), { done: '检查完了' });
  }

  async function saveLetter() {
    const saved = await run('letter', () => editSequenceLetter(id.value, step.value, { ...letterForm }, etag.value), {
      done: `第 ${step.value} 封已保存`,
      keepForm: true
    });
    if (saved) editing.value = false;
  }

  function savePoster(changes: SequencePosterInput) {
    return run('poster', () => editSequencePoster(id.value, changes, etag.value), { done: '海报已更新' });
  }

  async function saveValues() {
    if (editedLetters.value.length) {
      try {
        await ElMessageBox.confirm(
          `第 ${editedLetters.value.join('、')} 封是你直接改过的，保存后会按新的填空重新生成，覆盖你改的内容。`,
          '覆盖改过的信',
          { confirmButtonText: '保存并覆盖', cancelButtonText: '取消', type: 'warning' }
        );
      } catch {
        return;
      }
    }
    const values = Object.fromEntries(valueNames.map(name => [name, form[name]]));
    await run('save', () => updateSequenceValues(id.value, { variant: variant.value, ...values }, etag.value), {
      done: '已更新，5 封信已按新的内容重新生成'
    });
  }

  async function approve() {
    if (editing.value) {
      saveError.value = `第 ${step.value} 封还在修改，请先保存或取消。`;
      return;
    }
    if (dirty.value) {
      saveError.value = '有修改还没保存，请先点「保存修改」或撤销修改。';
      return;
    }
    const count = detail.value?.drafts.length ?? 0;
    const rest = isSuper.value
      ? `第 2 封隔 ${detail.value?.generation.super?.wait_days ?? 3} 个工作日、对方没回复才发`
      : '后面的按间隔自动发';
    try {
      await ElMessageBox.confirm(
        `通过后 ${count} 封信（${sendingLabel.value}）会按发送日排进队列：第 1 封马上排队，${rest}。之后发现问题可以「停止」，还没发的就不发了。`,
        '确认通过',
        { confirmButtonText: '通过并排队', cancelButtonText: '再看看', type: 'warning' }
      );
    } catch {
      return;
    }
    await run('approve', () => sequenceAction(id.value, 'approve', etag.value), { done: '已通过，已排进发送队列' });
  }

  /** 超级开发信「换个写法」：同一段指令重写两封 */
  async function rewrite() {
    try {
      await ElMessageBox.confirm('按同一段指令重写两封信和海报，你改过的内容会被覆盖。大约需要一分钟。', '换个写法', {
        confirmButtonText: '重写',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    await run('regenerate', () => sequenceAction(id.value, 'regenerate', etag.value), { done: '已重写' });
  }

  async function regenerate(forceResearch: boolean) {
    const message = forceResearch
      ? '重新研究这家公司的资料，再重新填空。会调用 2 次 AI，大约需要一分钟；你改过的内容会被覆盖。'
      : '用已有的研究摘要重新填空。会调用 1 次 AI；你改过的内容会被覆盖。';
    try {
      await ElMessageBox.confirm(message, '重新生成', { confirmButtonText: '重新生成', cancelButtonText: '取消' });
    } catch {
      return;
    }
    await run(
      'regenerate',
      () => sequenceAction(id.value, 'regenerate', etag.value, { force_research: forceResearch }),
      { done: '已重新生成' }
    );
  }

  async function withNote(action: 'discard' | 'stop') {
    const texts = {
      discard: {
        title: '放弃这组开发信',
        button: '放弃',
        message: '这组信不会发出。之后可以给这个联系人重新生成。原因（选填）：',
        done: '已放弃'
      },
      stop: {
        title: '停止发送',
        button: '停止',
        message: '还没发出的信全部取消，已经发出的不受影响。原因（选填）：',
        done: '已停止'
      }
    }[action];
    let note = '';
    try {
      const answer = await ElMessageBox.prompt(texts.message, texts.title, {
        confirmButtonText: texts.button,
        cancelButtonText: '取消',
        inputValue: ''
      });
      note = answer.value || '';
    } catch {
      return;
    }
    await run(action, () => sequenceAction(id.value, action, etag.value, { note }), { done: texts.done });
  }

  return {
    sendingLabel,
    setSendEnglish,
    retranslate,
    aiCheck,
    saveLetter,
    savePoster,
    saveValues,
    approve,
    rewrite,
    regenerate,
    withNote
  };
}
