import { computed, inject, onBeforeUnmount, provide, reactive, ref, watch } from 'vue';
import type { InjectionKey } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  fetchLeadCompany,
  outreachErrorMessage,
  queueSequence,
  resendToAnother,
  restoreLead,
  setLeadGrade,
  verifyLeadCompany
} from '@/api/outreach';
import type { LeadCompany, LeadCompanyDetail, OutreachContact } from '@/types/outreach';
import { isRunning } from './lead-display';

const POLL_INTERVAL = 4000;

/** 客户详情窗口：读取、官网核验、人工定级、生成开发信；后台任务没跑完时定时刷新 */
export function useLeadDetail(reloadList: () => unknown) {
  const detailVisible = ref(false);
  const detailLoading = ref(false);
  const detail = ref<LeadCompanyDetail | null>(null);
  const finderVisible = ref(false);
  const unfitVisible = ref(false);
  const generatingId = ref('');
  const verifyBusy = ref(false);
  const gradeForm = reactive({ visible: false, grade: '', reason: '', error: '' });

  const verifying = computed(() => isRunning(detail.value?.verify_status));
  const generating = computed(() => Boolean(detail.value?.contacts.some(item => isRunning(item.generate_status))));

  let latest = 0;
  let pollTimer: number | undefined;

  async function openDetail(row: Pick<LeadCompany, 'id'>) {
    latest += 1;
    const request = latest;
    detailVisible.value = true;
    detailLoading.value = true;
    detail.value = null;
    try {
      const company = await fetchLeadCompany(row.id);
      if (request === latest) detail.value = company;
    } catch (error) {
      if (request !== latest) return;
      ElMessage.error(outreachErrorMessage(error));
      detailVisible.value = false;
    } finally {
      if (request === latest) detailLoading.value = false;
    }
  }

  /** 等结果期间可能已经换看别的公司，晚到的结果不能盖上去 */
  function applyDetail(company: LeadCompanyDetail) {
    if (detail.value?.id === company.id) detail.value = company;
  }

  async function reloadDetail() {
    if (!detail.value) return;
    try {
      applyDetail(await fetchLeadCompany(detail.value.id));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    }
  }

  /** 排上超级开发信后：详情显示进度，列表跟着更新 */
  async function reloadAll() {
    await reloadDetail();
    reloadList();
  }

  async function generate(contact: Pick<OutreachContact, 'id'>) {
    generatingId.value = contact.id;
    try {
      ElMessage.success(await queueSequence(contact.id));
      if (detail.value) applyDetail(await fetchLeadCompany(detail.value.id));
      reloadList();
    } catch (error) {
      ElMessage({ type: 'error', message: outreachErrorMessage(error), duration: 8000, showClose: true });
    } finally {
      generatingId.value = '';
    }
  }

  /** 没发成：换这家别的人重新写一组，生成后照样要审核 */
  async function resend(company: LeadCompany) {
    const person = company.resend_contact;
    if (!person) return;
    const name = [person.full_name, person.title].filter(Boolean).join('，');
    const agreed = await ElMessageBox.confirm(`${name ? `${name}，` : ''}${person.email}`, '换人重发', {
      confirmButtonText: '写给这个人',
      cancelButtonText: '取消'
    }).catch(() => false);
    if (!agreed) return;
    try {
      ElMessage.success(await resendToAnother(company.id));
    } catch (error) {
      ElMessage({ type: 'error', message: outreachErrorMessage(error), duration: 8000, showClose: true });
    }
    reloadList();
  }

  async function reverify() {
    if (!detail.value) return;
    verifyBusy.value = true;
    try {
      applyDetail(await verifyLeadCompany(detail.value.id));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      verifyBusy.value = false;
    }
  }

  /** 标了不合适：详情和列表一起更新 */
  function applyUnfit(company: LeadCompanyDetail) {
    applyDetail(company);
    reloadList();
  }

  async function restore() {
    if (!detail.value) return;
    verifyBusy.value = true;
    try {
      applyUnfit(await restoreLead(detail.value.id));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      verifyBusy.value = false;
    }
  }

  function openGrade() {
    if (!detail.value) return;
    const grade = detail.value.grade_source === 'MANUAL' ? detail.value.grade : '';
    Object.assign(gradeForm, { visible: true, grade, reason: '', error: '' });
  }

  /** handBack：取消人工等级，交回系统判断 */
  async function saveGrade(handBack = false) {
    if (!detail.value) return;
    if (!handBack && (!gradeForm.grade || !gradeForm.reason.trim())) {
      ElMessage.warning('请选择等级并写理由');
      return;
    }
    verifyBusy.value = true;
    gradeForm.error = '';
    try {
      const [grade, reason] = handBack ? ['', ''] : [gradeForm.grade, gradeForm.reason];
      applyDetail(await setLeadGrade(detail.value.id, grade, reason));
      gradeForm.visible = false;
      reloadList();
    } catch (error) {
      gradeForm.error = outreachErrorMessage(error);
    } finally {
      verifyBusy.value = false;
    }
  }

  function stopPoll() {
    window.clearInterval(pollTimer);
  }

  async function poll() {
    if (!detail.value) return;
    try {
      const fresh = await fetchLeadCompany(detail.value.id);
      applyDetail(fresh);
      const busy = isRunning(fresh.verify_status) || fresh.contacts.some(item => isRunning(item.generate_status));
      if (!busy) reloadList();
    } catch {
      stopPoll();
    }
  }

  watch([detailVisible, verifying, generating], ([open, checking, writing]) => {
    stopPoll();
    if (open && (checking || writing)) pollTimer = window.setInterval(poll, POLL_INTERVAL);
  });
  onBeforeUnmount(stopPoll);

  return {
    detailVisible,
    detailLoading,
    detail,
    finderVisible,
    unfitVisible,
    generatingId,
    verifyBusy,
    verifying,
    gradeForm,
    openDetail,
    reloadDetail,
    generate,
    reloadAll,
    resend,
    reverify,
    applyUnfit,
    restore,
    openGrade,
    saveGrade
  };
}

type LeadDetail = ReturnType<typeof useLeadDetail>;
const leadDetailKey: InjectionKey<LeadDetail> = Symbol('outreach-lead-detail');

export const provideLeadDetail = (value: LeadDetail) => provide(leadDetailKey, value);

export function useLeadDetailContext(): LeadDetail {
  const value = inject(leadDetailKey);
  if (!value) throw new Error('客户详情的内容块只能放在客户列表页里使用');
  return value;
}
