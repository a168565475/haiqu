<script lang="ts">
import { computed, defineComponent, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { getNotificationInbox } from '@/api/notifications';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useAssistantTodosStore } from '@/store/modules/assistant-todos';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { desktop } from '@/utils/desktop';
import type { ErpDesktop, RobotFace } from '@/utils/desktop';
import { localStg } from '@/utils/storage';
import { useAuthStore } from '@/stores/auth';
import { useNotificationsStore } from '@/stores/notifications';
import { noticesFor } from './notices';
import type { Held } from './notices';

function connect(api: ErpDesktop, props: { readonly identityCurrent: boolean }) {
  const route = useRoute();
  const auth = useAuthStore();
  const assistant = useAssistantStore();
  const messages = useAssistantMessagesStore();
  const bell = useNotificationsStore();
  const menu = useMenuTodoStore();
  const todos = useAssistantTodosStore();
  const testing = computed(() => Boolean(auth.accountSwitch?.active || assistant.status?.testing));
  const session = computed(() => {
    if (!props.identityCurrent || !auth.identityReady || !auth.user || auth.waitingForRole || testing.value) return '';
    if (!assistant.checked) return '';
    return `${auth.user.id}:${auth.identityGeneration}:${assistant.hasMessages}:${assistant.visible}`;
  });

  // 铃铛也会在挂载和切换身份时自行查一次。借用它已有的拦截状态，换人时由 store 清除。
  watch(
    [testing, () => bell.blocked],
    ([other, blocked]) => {
      if (other && !blocked) bell.blocked = true;
    },
    { immediate: true, flush: 'sync' }
  );

  const visible = ref(document.visibilityState === 'visible');
  function visibilityChanged() {
    visible.value = document.visibilityState === 'visible';
  }
  document.addEventListener('visibilitychange', visibilityChanged);
  const reading = computed(
    () => visible.value && (assistant.hasMessages ? assistant.opened && assistant.view === 'messages' : bell.opened)
  );

  let request: AbortController | undefined;
  let user = '';
  let held: Held;
  let expired = false;

  function save(next: Held) {
    held = next;
    try {
      localStg.set('desktopNotices', { ...localStg.get('desktopNotices'), [user]: held });
    } catch {
      console.warn('未能保存桌面提醒进度，本次打开期间仍会去重。');
    }
  }

  function expiry() {
    if (!session.value || expired) return;
    expired = true;
    if (typeof api.notify === 'function') api.notify({ key: 'expired', text: '登录已过期，请重新登录' });
  }

  // 全局 401 处理会先清掉身份、跳转登录页，再把响应换成取消异常。主动退出不走这个 action。
  const stopAuth = auth.$onAction(({ name }) => {
    if (name === 'handleUnauthenticatedBusinessResponse' && request) expiry();
  });

  async function readBell(signal: AbortSignal, active: () => boolean) {
    if (bell.blocked || bell.countLoading) return undefined;
    await bell.refreshUnread();
    if (!active() || bell.countError || bell.unread === null) return undefined;
    const unread = bell.unread;
    // 单独取第一页，不改变员工正翻到的页码。列表请求失败时保留上次的未读数，下轮重试。
    const rows = unread > (held.unread ?? unread) ? (await getNotificationInbox(1, signal, true)).data : [];
    return { rows, unread };
  }

  function publishNotices(result: ReturnType<typeof noticesFor>, rowCount: number, unread?: number) {
    const batches = reading.value ? [] : result.held.batches;
    const changed = held.unread !== unread || batches.length !== held.batches.length;
    if (rowCount || result.notices.length || changed) save({ ...result.held, batches, unread });
    if (!reading.value && typeof api.notify === 'function') {
      for (const notice of result.notices) api.notify(notice);
    }
  }

  function handleCheckError(error: unknown) {
    // 断网、服务暂不可用时保留进度，下次心跳再试。
    if (!isAxiosError(error)) console.warn('桌面消息检查失败，将在下次心跳重试。');
    else if (error.response?.status === 401) expiry();
  }

  async function heartbeat() {
    const current = session.value;
    if (!current || !user || request || expired) return;
    const controller = new AbortController();
    request = controller;
    const active = () => !controller.signal.aborted && current === session.value && !expired;
    let added = false;
    try {
      const batch = assistant.hasMessages
        ? { rows: await messages.check(), unread: undefined }
        : await readBell(controller.signal, active);
      if (!batch || !active()) return;
      const result = noticesFor(batch.rows, Date.now(), held);
      added = result.added > 0;
      publishNotices(result, batch.rows.length, batch.unread);
    } catch (error) {
      if (active()) handleCheckError(error);
    } finally {
      if (active()) await menu.heartbeat(added);
      if (request === controller) request = undefined;
    }
  }

  function clear() {
    request?.abort();
    request = undefined;
    user = '';
    if (typeof api.setRobot === 'function') api.setRobot(null);
  }

  watch(
    session,
    async value => {
      clear();
      if (!value || !auth.user) return;
      expired = false;
      user = String(auth.user.id);
      held = localStg.get('desktopNotices')?.[user] ?? {
        after: assistant.hasMessages ? 0 : Date.now() * 1000,
        ids: [],
        batches: []
      };
      if (reading.value && held.batches.length) save({ ...held, batches: [] });
      if (typeof api.onHeartbeat === 'function') await heartbeat();
    },
    { immediate: true }
  );

  watch(reading, value => {
    if (value && user && held.batches.length) save({ ...held, batches: [] });
  });

  // 面板也会更新未读数。员工读过后及时降低基数，避免两次心跳之间一读一来抵消。
  watch(
    () => bell.unread,
    value => {
      if (!user || assistant.hasMessages || value === null || !session.value) return;
      if (held.unread === undefined || value < held.unread) save({ ...held, unread: value });
    }
  );

  const face = computed<RobotFace>(() => {
    if (!assistant.usable) return 'offline';
    if (assistant.unread) return 'answered';
    if (messages.fresh.length) return 'unread';
    return assistant.activeTurn ? 'thinking' : 'idle';
  });
  watch(
    [session, face, () => todos.count, () => messages.arrivals, () => route.fullPath],
    () => {
      if (session.value && assistant.visible && typeof api.setRobot === 'function') {
        api.setRobot({ face: face.value, count: Math.min(9999, todos.count) });
      }
    },
    { immediate: true, flush: 'post' }
  );

  function openRobot() {
    if (!session.value || !assistant.visible) return;
    if (face.value === 'unread') messages.show();
    else {
      assistant.view = 'chat';
      assistant.opened = true;
    }
  }

  async function openNotice(key: string) {
    const current = session.value;
    if (!current || expired) return;
    if (!assistant.hasMessages) {
      // 沿用铃铛本身的定位、焦点和从单条详情切回列表的逻辑。
      const button = document.querySelector<HTMLButtonElement>('[data-message-toggle]');
      if (button && !bell.opened) button.click();
      else await bell.open();
    } else if (key === 'list') {
      messages.show();
    } else {
      try {
        await messages.open(key);
      } catch {
        if (session.value === current) ElMessage.warning('这条通知打不开了，可以在“消息”里找。');
      }
    }
  }

  const stop = typeof api.onHeartbeat === 'function' ? api.onHeartbeat(heartbeat) : undefined;
  const stopNotices = typeof api.onNoticeClick === 'function' ? api.onNoticeClick(openNotice) : undefined;
  const stopRobot = typeof api.onRobotClick === 'function' ? api.onRobotClick(openRobot) : undefined;
  onBeforeUnmount(() => {
    stopAuth();
    stop?.();
    stopNotices?.();
    stopRobot?.();
    document.removeEventListener('visibilitychange', visibilityChanged);
    clear();
  });
}

export default defineComponent({
  name: 'DesktopBridge',
  props: {
    identityCurrent: { type: Boolean, required: true }
  },
  setup(props) {
    const api = desktop();
    if (api && (typeof api.onHeartbeat === 'function' || typeof api.setRobot === 'function')) connect(api, props);
    return () => null;
  }
});
</script>
