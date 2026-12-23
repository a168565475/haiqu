import { computed, inject, provide, reactive, ref } from 'vue';
import type { InjectionKey } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessageBox } from 'element-plus';
import { fetchTemplateOptions, fetchTemplateSet, outreachErrorMessage } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { LetterVariantCode, TemplatePlaceholder, TemplateSetDetail, Versioned } from '@/types/outreach';
import { languageNames } from '../templateDisplay';
import { emphasisLines, findEnglish, findLetter, sortLanguages } from './template-letters';
import type { LetterPosition } from './template-letters';
import { useTemplateActions } from './use-template-actions';

interface ApplyOptions {
  keepEditor?: boolean;
  keepSettings?: boolean;
}

/** 正在编辑的模板：读取、当前是哪一封、编辑框和没保存的改动 */
function useEditorState() {
  const route = useRoute();
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('outreach.view_templateset'));
  const canChange = computed(() => auth.hasPermission('outreach.change_templateset'));
  const canApprove = computed(() => auth.hasPermission('outreach.approve_templateset'));
  const canCopy = computed(() => auth.hasPermission('outreach.add_templateset'));

  const id = computed(() => String(route.params.id));
  const loading = ref(false);
  const busy = ref(false);
  const errorMessage = ref('');
  const saveError = ref('');
  const detail = ref<TemplateSetDetail | null>(null);
  const etag = ref<string | null>(null);
  const placeholders = ref<TemplatePlaceholder[]>([]);

  const position = reactive<LetterPosition>({ step: 1, language: 'en', variant: 'STANDARD' });
  const editor = reactive({ subject: '', body: '', emphasis: '' });
  const settingsForm = reactive({ name: '', days: '', notes: '' });

  const editable = computed(() => Boolean(detail.value) && !detail.value?.approved_at && canChange.value);
  const letters = computed(() => detail.value?.letters ?? []);
  const currentLetter = computed(() => findLetter(letters.value, position));
  const englishLetter = computed(() => findEnglish(letters.value, position));
  const steps = computed(() => (detail.value?.day_offsets ?? []).map((day, index) => ({ number: index + 1, day })));
  const languages = computed(() =>
    sortLanguages([...letters.value.map(letter => letter.language_code), position.language])
  );
  const addableLanguages = computed(() => Object.keys(languageNames).filter(code => !languages.value.includes(code)));

  const issues = computed(() => detail.value?.issues ?? []);
  const errors = computed(() => issues.value.filter(issue => issue.level === 'error'));
  const warnings = computed(() => issues.value.filter(issue => issue.level === 'warning'));
  const currentIssues = computed(() =>
    issues.value.filter(
      issue =>
        issue.step_number === position.step &&
        issue.language_code === position.language &&
        issue.variant === position.variant
    )
  );

  const dirty = computed(() => {
    const saved = currentLetter.value;
    return (
      editor.subject !== (saved?.subject ?? '') ||
      editor.body !== (saved?.body ?? '') ||
      emphasisLines(editor.emphasis).join('\n') !== (saved?.emphasis ?? []).join('\n')
    );
  });
  const settingsDirty = computed(() => {
    const saved = detail.value;
    if (!saved) return false;
    return (
      settingsForm.name !== saved.name ||
      settingsForm.days !== saved.day_offsets.join(', ') ||
      settingsForm.notes !== saved.notes
    );
  });
  useUnsavedChanges(() => editable.value && (dirty.value || settingsDirty.value));

  function resetEditor() {
    saveError.value = '';
    editor.subject = currentLetter.value?.subject ?? '';
    editor.body = currentLetter.value?.body ?? '';
    editor.emphasis = (currentLetter.value?.emphasis ?? []).join('\n');
  }

  function apply(result: Versioned<TemplateSetDetail>, { keepEditor, keepSettings }: ApplyOptions = {}) {
    const keepTyped = keepSettings && settingsDirty.value;
    detail.value = result.data;
    etag.value = result.etag;
    if (!keepTyped) {
      settingsForm.name = result.data.name;
      settingsForm.days = result.data.day_offsets.join(', ');
      settingsForm.notes = result.data.notes;
    }
    // 减少封数后正在改的那封可能已经没有了，回到第 1 封，编辑框也要换成第 1 封的内容
    const stepRemoved = position.step > result.data.day_offsets.length;
    if (stepRemoved) position.step = 1;
    if (!keepEditor || stepRemoved) resetEditor();
  }

  async function load() {
    loading.value = true;
    errorMessage.value = '';
    try {
      const [result, options] = await Promise.all([
        fetchTemplateSet(id.value),
        placeholders.value.length ? null : fetchTemplateOptions()
      ]);
      if (options) placeholders.value = options.placeholders;
      apply(result);
    } catch (error) {
      // 刷新失败时保留页面上的内容，只提示原因
      const target = detail.value ? saveError : errorMessage;
      target.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function confirmDiscard() {
    if (!dirty.value || !editable.value) return true;
    try {
      await ElMessageBox.confirm('这封信有没保存的修改，确定放弃吗？', '放弃修改', {
        type: 'warning',
        confirmButtonText: '放弃',
        cancelButtonText: '继续编辑'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function select(target: Partial<LetterPosition>) {
    if (!(await confirmDiscard())) return;
    Object.assign(position, target);
    resetEditor();
  }

  const hasLetter = (variant: LetterVariantCode) => Boolean(findLetter(letters.value, { ...position, variant }));
  const stepErrorCount = (step: number) => errors.value.filter(issue => issue.step_number === step).length;

  return {
    id,
    canView,
    canApprove,
    canCopy,
    loading,
    busy,
    errorMessage,
    saveError,
    detail,
    etag,
    placeholders,
    position,
    editor,
    settingsForm,
    editable,
    currentLetter,
    englishLetter,
    steps,
    languages,
    addableLanguages,
    errors,
    warnings,
    currentIssues,
    dirty,
    settingsDirty,
    resetEditor,
    apply,
    load,
    select,
    hasLetter,
    stepErrorCount
  };
}

export type EditorState = ReturnType<typeof useEditorState>;

export function useTemplateEditor() {
  const state = useEditorState();
  return { ...state, ...useTemplateActions(state) };
}

export type TemplateEditor = ReturnType<typeof useTemplateEditor>;

const editorKey: InjectionKey<TemplateEditor> = Symbol('template-editor');

export function provideTemplateEditor(editor: TemplateEditor) {
  provide(editorKey, editor);
}

export function injectTemplateEditor() {
  const editor = inject(editorKey);
  if (!editor) throw new Error('模板编辑组件只能用在模板编辑页内');
  return editor;
}
