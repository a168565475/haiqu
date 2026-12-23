<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import ChangyouPanel from './modules/changyou-panel.vue';
import MailboxCreateDialog from './modules/mailbox-create-dialog.vue';
import MailboxDialog from './modules/mailbox-dialog.vue';
import MailboxTable from './modules/mailbox-table.vue';
import RulesPanel from './modules/rules-panel.vue';
import StatsTable from './modules/stats-table.vue';
import TodayPanel from './modules/today-panel.vue';
import { useMailboxDialog } from './use-mailbox-dialog';
import { useSendSettings } from './use-send-settings';

const state = useSendSettings();
const { canView, canAddMailbox, loading, errorMessage, page, mailboxBusy, apply, load } = state;
const mailboxDialog = useMailboxDialog(state);
const { openImap } = mailboxDialog;
const addVisible = ref(false);

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看发信设置" :image-size="72" />
  <PageState v-else :loading="loading" :error="errorMessage" error-title="发信设置加载失败" @retry="load">
    <section class="h-full flex-col gap-12px overflow-auto" aria-label="发信设置">
      <header class="flex-y-center shrink-0 justify-between">
        <h1 class="text-20px font-600 leading-28px">发信设置</h1>
        <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      </header>
      <template v-if="page">
        <div class="settings-grid">
          <TodayPanel :page="page" />
          <RulesPanel :state="state" />
        </div>
        <PagePanel title="发件地址" :note="`${page.mailboxes.length} 个`" flush class="shrink-0">
          <template #actions>
            <ElButton v-if="canAddMailbox" type="primary" :icon="Plus" @click="addVisible = true">新增邮箱</ElButton>
          </template>
          <MailboxTable :state="state" @edit="openImap" />
        </PagePanel>
        <ChangyouPanel v-if="page.changyou" class="shrink-0" :config="page.changyou" @applied="apply" />
        <PagePanel title="最近 14 天" flush class="shrink-0"><StatsTable :page="page" /></PagePanel>
      </template>
    </section>
    <MailboxDialog :dialog="mailboxDialog" :mailbox-busy="mailboxBusy" />
    <MailboxCreateDialog v-model="addVisible" @created="apply" />
  </PageState>
</template>

<style scoped lang="scss">
.settings-grid {
  display: grid;
  flex: none;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 12px;
}

@media (max-width: 1100px) {
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
