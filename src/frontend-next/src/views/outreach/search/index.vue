<script setup lang="ts">
import { computed } from 'vue';
import { Connection, CopyDocument, Refresh, Search, Setting } from '@element-plus/icons-vue';
import ListPage from '@/components/list/list-page.vue';
import ChannelFormDialog from './modules/channel-form-dialog.vue';
import ChannelsDialog from './modules/channels-dialog.vue';
import PresetsDialog from './modules/presets-dialog.vue';
import RunResultDialog from './modules/run-result-dialog.vue';
import RunsTable from './modules/runs-table.vue';
import SearchDialog from './modules/search-dialog.vue';
import SettingsDialog from './modules/settings-dialog.vue';
import SimilarDialog from './modules/similar-dialog.vue';
import StatusStrip from './modules/status-strip.vue';
import { useGuidedPresets } from './use-guided-presets';
import { useGuidedSearch } from './use-guided-search';
import { useRunResult } from './use-run-result';
import { useSearchChannels } from './use-search-channels';
import { useSearchEntry } from './use-search-entry';
import { useManualSearch, useSimilarSearch } from './use-search-launch';
import { provideSearchPage, useSearchPage } from './use-search-page';
import { useSearchSettings } from './use-search-settings';

const state = useSearchPage();
provideSearchPage(state);
const { canView, canEdit, canRun, loading, errorMessage, page, busy, searchChannel, load } = state;

const { settingsOpen, settingsError, saveSettings } = useSearchSettings(state);
const channels = useSearchChannels(state);
const { channelsOpen, channelVisible } = channels;
const manual = useManualSearch(state);
const { openSearch } = manual;
const guided = useGuidedSearch(state);
const presets = useGuidedPresets(state);
const similar = useSimilarSearch(state);
const { openSimilar } = similar;
const { detailVisible, detail, detailTerms, openRun, download } = useRunResult(state);
useSearchEntry(state, { channels, manual, similar });

/** 搜索渠道没就绪时按钮不可点，悬停说明原因 */
const blockedReason = computed(() => {
  if (!page.value || searchChannel.value?.state === 'READY') return '';
  return searchChannel.value?.state_reason || '自动搜索渠道没有就绪，请先在“渠道”里设置';
});
const searchReady = computed(() => searchChannel.value?.state === 'READY');
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看全球猎手" :image-size="72" />
  <ListPage v-else title="搜索记录">
    <template #filters><StatusStrip /></template>
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load()">刷新</ElButton>
      <ElButton v-if="canEdit" :icon="Connection" @click="channelsOpen = true">渠道</ElButton>
      <ElButton :icon="Setting" @click="settingsOpen = true">搜索设置</ElButton>
      <template v-if="canRun">
        <ElButton :icon="CopyDocument" :disabled="!searchReady" :title="blockedReason" @click="openSimilar()">
          找同类
        </ElButton>
        <ElButton type="primary" :icon="Search" :disabled="!searchReady" :title="blockedReason" @click="openSearch()">
          搜索
        </ElButton>
      </template>
    </template>
    <template #notice>
      <ElAlert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false">
        <ElButton size="small" @click="load()">重试</ElButton>
      </ElAlert>
    </template>

    <RunsTable :runs="page?.runs ?? []" :loading="loading" :busy="busy" @open="openRun" @download="download" />

    <ChannelsDialog v-if="canEdit" v-model="channelsOpen" :channels="channels" />
    <ChannelFormDialog v-model="channelVisible" :channels="channels" />
    <SettingsDialog
      v-model="settingsOpen"
      :error="settingsError"
      @save="saveSettings"
      @presets="presets.openPresets()"
    />
    <PresetsDialog v-if="canEdit" :presets="presets" />
    <SearchDialog :manual="manual" :guided="guided" />
    <SimilarDialog :similar="similar" />
    <RunResultDialog
      v-model="detailVisible"
      :run="detail"
      :terms="detailTerms"
      :downloading="Boolean(detail) && busy === `download-${detail?.id}`"
      @download="download"
    />
  </ListPage>
</template>
