import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  copyTemplateSet,
  deleteTemplateLetter,
  outreachErrorMessage,
  saveTemplateLetter,
  templateSetAction,
  translateTemplateLetter,
  updateTemplateSet
} from '@/api/outreach';
import type { LetterVariantCode, TemplateLetter } from '@/types/outreach';
import { languageLabel, languageNames, parseDayOffsets, variantLabel } from '../templateDisplay';
import { emphasisLines } from './template-letters';
import type { EditorState } from './use-template-editor';

const actionTexts = {
  approve: {
    title: '审定模板',
    message: '审定后这套模板就锁定，不能再改（要改只能复制为新版本）。确定审定吗？',
    done: '已审定'
  },
  activate: {
    title: '启用模板',
    message: '启用后，之后新生成的开发信都用这套模板；原来启用的那套会自动停用。确定启用吗？',
    done: '已启用'
  },
  deactivate: {
    title: '停用模板',
    message: '停用后将没有可用的模板，生成开发信会失败。确定停用吗？',
    done: '已停用'
  }
};

/** 保存、翻译、删除、审定、启用、复制 */
export function useTemplateActions(state: EditorState) {
  const {
    id,
    busy,
    detail,
    etag,
    saveError,
    position,
    editor,
    settingsForm,
    currentLetter,
    dirty,
    settingsDirty,
    apply
  } = state;
  const router = useRouter();
  const translating = ref('');

  async function run<Result>(task: () => Promise<Result>, success: string, failure = '') {
    busy.value = true;
    saveError.value = '';
    try {
      const result = await task();
      ElMessage.success(success);
      return result;
    } catch (error) {
      saveError.value = failure + outreachErrorMessage(error);
      return null;
    } finally {
      busy.value = false;
    }
  }

  async function saveLetter() {
    const version = etag.value;
    if (!version) return;
    if (!editor.subject.trim() || !editor.body.trim()) {
      ElMessage.warning('标题和正文都要填');
      return;
    }
    const letter = {
      step_number: position.step,
      language_code: position.language,
      variant: position.variant,
      subject: editor.subject,
      body: editor.body,
      emphasis: emphasisLines(editor.emphasis)
    };
    const result = await run(() => saveTemplateLetter(id.value, letter, version), '已保存这封', '没保存：');
    if (result) apply(result, { keepSettings: true });
  }

  async function removeLetter() {
    const letter = currentLetter.value;
    const version = etag.value;
    if (!version || !letter) return;
    const name = `第 ${position.step} 封的${languageLabel(position.language)}${variantLabel[position.variant]}`;
    try {
      await ElMessageBox.confirm(`删除${name}？`, '删除这封', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    const result = await run(() => deleteTemplateLetter(id.value, letter.id, version), '已删除');
    if (result) apply(result, { keepSettings: true });
  }

  /** 翻一封；失败返回原因，不影响后面的 */
  async function translateOne(source: TemplateLetter, target: string) {
    try {
      const payload = { language: target, step_number: source.step_number, variant: source.variant };
      const result = await translateTemplateLetter(id.value, payload, etag.value ?? '');
      apply(result, { keepEditor: true, keepSettings: true });
      return '';
    } catch (error) {
      const name = `第 ${source.step_number} 封${variantLabel[source.variant as LetterVariantCode]}`;
      return `${name}：${outreachErrorMessage(error)}`;
    }
  }

  async function translateAll() {
    const all = detail.value?.letters ?? [];
    const sources = all
      .filter(letter => letter.language_code === 'en')
      .sort((a, b) => a.step_number - b.step_number || a.variant.localeCompare(b.variant));
    if (!sources.length || !etag.value) return;
    const target = position.language;
    const overwrite = all.some(letter => letter.language_code === target)
      ? `已有的${languageNames[target] || target}信会被覆盖。`
      : '';
    try {
      await ElMessageBox.confirm(
        `把英文的 ${sources.length} 封用 AI 翻成${languageLabel(target)}？${overwrite}${detail.value?.translate_caution ?? ''}`,
        'AI 翻译',
        { type: 'warning', confirmButtonText: '翻译', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    saveError.value = '';
    busy.value = true;
    const failed: string[] = [];
    // 每翻完一封版本号都会变，只能一封接一封
    await sources.reduce(async (previous, source, index) => {
      await previous;
      translating.value = `${index + 1}/${sources.length}`;
      const reason = await translateOne(source, target);
      if (reason) failed.push(reason);
    }, Promise.resolve());
    translating.value = '';
    busy.value = false;
    state.resetEditor();
    if (failed.length) saveError.value = failed.join('；');
    else ElMessage.success(`已翻译 ${sources.length} 封`);
  }

  async function saveSettings() {
    const version = etag.value;
    if (!version) return;
    const days = parseDayOffsets(settingsForm.days);
    if (!days) {
      ElMessage.warning('发送日请填整数天，用逗号隔开，例如 0, 3, 8');
      return;
    }
    const payload = { name: settingsForm.name, day_offsets: days, notes: settingsForm.notes };
    const result = await run(() => updateTemplateSet(id.value, payload, version), '已保存', '没保存：');
    if (result) apply(result, { keepEditor: true });
  }

  async function act(action: keyof typeof actionTexts) {
    const version = etag.value;
    if (!version || !detail.value) return;
    if (action === 'approve' && dirty.value) {
      ElMessage.warning('这封信改了还没保存，请先点“保存这封”，再审定');
      return;
    }
    if (action === 'approve' && settingsDirty.value) {
      ElMessage.warning('模板设置改了还没保存，请先点“保存设置”，再审定');
      return;
    }
    const { title, message, done } = actionTexts[action];
    try {
      await ElMessageBox.confirm(message, title, {
        type: 'warning',
        confirmButtonText: '确定',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    const result = await run(() => templateSetAction(id.value, action, version), done);
    if (result) apply(result);
  }

  async function copy() {
    let version = '';
    try {
      const answer = await ElMessageBox.prompt('新版本号（如 v20261210）', '复制为新版本', {
        confirmButtonText: '复制',
        cancelButtonText: '取消',
        inputValidator: value => Boolean(value?.trim()) || '请填写版本号'
      });
      version = answer.value.trim();
    } catch {
      return;
    }
    const result = await run(() => copyTemplateSet(id.value, version), '已复制，可以开始修改');
    if (result) await router.push({ name: 'outreach-template-editor', params: { id: result.data.id } });
  }

  return { translating, saveLetter, removeLetter, translateAll, saveSettings, act, copy };
}
