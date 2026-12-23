import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  addFoundContacts,
  fetchContactLookup,
  findContacts,
  findPersonEmail,
  outreachErrorMessage
} from '@/api/outreach';
import type { ContactLookupPage, FoundPerson } from '@/types/outreach';

const POLL_DELAY = 2500;
const isActive = (status?: string) => status === 'QUEUED' || status === 'RUNNING';

/** 查联系人：选渠道查询，后台查完后勾选要加的人 */
export function useContactFinder(visible: Ref<boolean>, companyId: () => string, onAdded: () => void) {
  const page = ref<ContactLookupPage | null>(null);
  const loading = ref(false);
  const busy = ref(false);
  const channel = ref('');
  const selected = ref<string[]>([]);
  const emailBusy = ref<number | null>(null);
  let timer: number | undefined;

  const lookup = computed(() => page.value?.lookup ?? null);
  const running = computed(() => isActive(lookup.value?.status));

  const stop = () => window.clearTimeout(timer);

  function pickChannel(next: ContactLookupPage) {
    const known = (code?: string) => Boolean(code) && next.finders.some(item => item.code === code);
    if (known(channel.value)) return;
    const last = next.lookup?.channel_code;
    // 默认用上次查询的渠道
    channel.value = (!channel.value && known(last) ? last : next.finders[0]?.code) || '';
  }

  function apply(next: ContactLookupPage) {
    page.value = next;
    pickChannel(next);
    selected.value = selected.value.filter(email =>
      next.lookup?.people.some(person => person.email === email && !person.added)
    );
    stop();
    if (isActive(next.lookup?.status) && visible.value) timer = window.setTimeout(refresh, POLL_DELAY);
  }

  async function refresh() {
    try {
      apply(await fetchContactLookup(companyId()));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    }
  }

  watch(
    visible,
    async open => {
      stop();
      if (!open) return;
      page.value = null;
      selected.value = [];
      loading.value = true;
      await refresh();
      loading.value = false;
    },
    { immediate: true }
  );
  onBeforeUnmount(stop);

  async function find(force = false) {
    busy.value = true;
    try {
      apply(await findContacts(companyId(), { channel: channel.value, force }));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      busy.value = false;
    }
  }

  async function findEmail(index: number) {
    if (!lookup.value) return;
    emailBusy.value = index;
    try {
      apply(await findPersonEmail(companyId(), lookup.value.id, index));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      emailBusy.value = null;
    }
  }

  function toggle(person: Pick<FoundPerson, 'email'>, on: boolean) {
    const others = selected.value.filter(email => email !== person.email);
    selected.value = on ? [...others, person.email] : others;
  }

  async function add() {
    if (!lookup.value || !selected.value.length) return;
    busy.value = true;
    try {
      const result = await addFoundContacts(companyId(), lookup.value.id, selected.value);
      ElMessage.success(`已加 ${result.added ?? 0} 个联系人`);
      selected.value = [];
      apply(result);
      onAdded();
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      busy.value = false;
    }
  }

  return { page, loading, busy, channel, selected, emailBusy, lookup, running, find, findEmail, toggle, add };
}
