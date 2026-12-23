import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchInboundMail, handleInboundMail, outreachErrorMessage, reclassifyInboundMail } from '@/api/outreach';
import { useAuthStore } from '@/stores/auth';
import type { InboundMailDetail, OutreachChoice, Versioned } from '@/types/outreach';
import { reclassifyOptions } from '../inboundDisplay';
import { useInboundReply } from './use-inbound-reply';

export interface InboundDetailOptions {
  visible: Ref<boolean>;
  linkId: () => string | null;
  categories: () => OutreachChoice[];
  changed: () => void;
}

/** 改成这几类会把对方加入禁止发送名单 */
const SUPPRESSING = ['UNSUBSCRIBE', 'BOUNCE', 'COMPLAINT'];

/** 一封收到的邮件：查看、标为处理完、改分类、回信 */
export function useInboundDetail({ visible, linkId, categories, changed }: InboundDetailOptions) {
  const auth = useAuthStore();
  const canChange = computed(() => auth.hasPermission('outreach.change_inboundlink'));
  const canAssist = computed(() => auth.hasPermission('outreach.add_assistantthread'));

  const loading = ref(false);
  const busy = ref(false);
  const actionError = ref('');
  const detail = ref<InboundMailDetail | null>(null);
  const etag = ref<string | null>(null);
  const newCategory = ref('');
  const options = computed(() => reclassifyOptions(categories(), detail.value?.category || ''));
  let latest = 0;

  function apply(result: Versioned<InboundMailDetail>) {
    detail.value = result.data;
    etag.value = result.etag;
  }

  /** 等接口时可能已经换看另一封，那时结果不能写到新的一封上 */
  function applyFor(id: string, result: Versioned<InboundMailDetail>) {
    if (detail.value?.id !== id) return false;
    apply(result);
    return true;
  }

  const reply = useInboundReply({ detail, actionError, applyFor, changed });

  async function load() {
    const id = linkId();
    if (!id) return;
    latest += 1;
    const request = latest;
    loading.value = true;
    detail.value = null;
    newCategory.value = '';
    actionError.value = '';
    try {
      const result = await fetchInboundMail(id);
      if (request !== latest) return;
      apply(result);
      reply.fillReply(result.data);
    } catch (error) {
      if (request !== latest) return;
      ElMessage.error(outreachErrorMessage(error));
      visible.value = false;
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  watch(
    () => [visible.value, linkId()],
    () => {
      if (visible.value) load();
    },
    { immediate: true }
  );

  async function run(id: string, action: () => Promise<Versioned<InboundMailDetail>>, done: string) {
    busy.value = true;
    actionError.value = '';
    try {
      if (applyFor(id, await action())) newCategory.value = '';
      ElMessage.success(done);
      changed();
    } catch (error) {
      actionError.value = outreachErrorMessage(error);
    } finally {
      busy.value = false;
    }
  }

  async function toggleHandled() {
    if (!detail.value || !etag.value) return;
    const { id } = detail.value;
    const handled = !detail.value.handled;
    const version = etag.value;
    await run(id, () => handleInboundMail(id, handled, version), handled ? '已标为处理完' : '已改回待处理');
  }

  function reclassifyMessage(mail: InboundMailDetail, category: string) {
    const label = options.value.find(item => item.value === category)?.label || category;
    const blocked = SUPPRESSING.includes(category)
      ? `${mail.counterpart_email || mail.from_address} 会加入禁止发送名单。`
      : '';
    const stopped = category === 'REPLY' ? '这个联系人正在发的开发信会停发。' : '';
    return `把这封信改为「${label}」？${blocked}${stopped}已经做过的处理不会撤销。`;
  }

  async function reclassify() {
    const mail = detail.value;
    const category = newCategory.value;
    const version = etag.value;
    if (!mail || !version || !category) return;
    try {
      await ElMessageBox.confirm(reclassifyMessage(mail, category), '改分类', {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: SUPPRESSING.includes(category) || category === 'REPLY' ? 'warning' : 'info'
      });
    } catch {
      return;
    }
    await run(mail.id, () => reclassifyInboundMail(mail.id, category, version), '已改分类');
  }

  return {
    ...reply,
    canChange,
    canAssist,
    loading,
    busy,
    actionError,
    detail,
    newCategory,
    options,
    toggleHandled,
    reclassify
  };
}

export type InboundDetail = ReturnType<typeof useInboundDetail>;
