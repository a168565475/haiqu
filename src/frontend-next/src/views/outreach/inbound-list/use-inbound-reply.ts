import { reactive, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { draftInboundReply, outreachErrorMessage, sendInboundReply } from '@/api/outreach';
import type { InboundMailDetail, Versioned } from '@/types/outreach';

interface ReplyOptions {
  detail: Ref<InboundMailDetail | null>;
  actionError: Ref<string>;
  applyFor: (id: string, result: Versioned<InboundMailDetail>) => boolean;
  changed: () => void;
}

/** AI 起草时不确定的内容写成 [要补的内容]，没填完不能发 */
const UNFILLED = /\[[^\]\n]{2,80}\]/;

/** 回信：AI 起草，人工修改，确认后才放进发送队列 */
export function useInboundReply({ detail, actionError, applyFor, changed }: ReplyOptions) {
  const reply = reactive({ subject: '', body: '' });
  const drafting = ref(false);
  const sending = ref(false);

  function fillReply(value: InboundMailDetail) {
    reply.subject = value.reply_subject || `Re: ${value.subject}`;
    reply.body = value.reply_body || '';
  }

  async function draftReply() {
    const mail = detail.value;
    if (!mail) return;
    if (reply.body.trim() && mail.reply_body !== reply.body) {
      try {
        await ElMessageBox.confirm('重新写会替换掉你改过的内容。', '重新写回信', {
          confirmButtonText: '重新写',
          cancelButtonText: '取消',
          type: 'warning'
        });
      } catch {
        return;
      }
    }
    drafting.value = true;
    actionError.value = '';
    try {
      const result = await draftInboundReply(mail.id);
      if (applyFor(mail.id, result)) fillReply(result.data);
    } catch (error) {
      actionError.value = outreachErrorMessage(error);
    } finally {
      drafting.value = false;
    }
  }

  async function sendReply() {
    const mail = detail.value;
    if (!mail || sending.value) return;
    if (UNFILLED.test(reply.body)) {
      ElMessage.warning('正文里还有方括号占位没有填');
      return;
    }
    const payload = { ...reply };
    try {
      await ElMessageBox.confirm(`用 ${mail.mailbox_address} 发给 ${mail.from_address}？发出后不能撤回。`, '发送回信', {
        confirmButtonText: '发送',
        cancelButtonText: '取消',
        type: 'warning'
      });
    } catch {
      return;
    }
    sending.value = true;
    actionError.value = '';
    try {
      applyFor(mail.id, await sendInboundReply(mail.id, payload));
      ElMessage.success('已放进发送队列');
      changed();
    } catch (error) {
      actionError.value = outreachErrorMessage(error);
    } finally {
      sending.value = false;
    }
  }

  async function copyReply() {
    try {
      await navigator.clipboard.writeText(`${reply.subject}\n\n${reply.body}`);
      ElMessage.success('已复制');
    } catch {
      ElMessage.error('复制失败');
    }
  }

  return { reply, drafting, sending, fillReply, draftReply, sendReply, copyReply };
}
