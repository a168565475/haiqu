<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import { fetchNumberRules } from '@/api/referenceData';
import ListPage from '@/components/list/list-page.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { NumberRule } from '@/types/referenceData';
import { dateGranularityLabel, formatExample } from './number-format';

const loading = ref(false);
const errorMessage = ref('');
const rules = ref<NumberRule[]>([]);

async function loadRules() {
  loading.value = true;
  errorMessage.value = '';
  try {
    rules.value = (await fetchNumberRules()).data;
  } catch {
    errorMessage.value = '编号规则加载失败，请检查网络或查看权限后重试。';
  } finally {
    loading.value = false;
  }
}

onMounted(loadRules);
</script>

<template>
  <ListPage title="编号规则">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="loadRules">刷新</ElButton>
    </template>
    <template #notice>
      <p class="text-secondary">
        规则只供查看。修改前缀、日期段或位数会影响新编号，要另行评审并发和历史编号，本页不会改写编号。
      </p>
      <ElAlert v-if="errorMessage" :title="errorMessage" type="error" :closable="false">
        <ElButton size="small" @click="loadRules">重试</ElButton>
      </ElAlert>
    </template>
    <div v-if="!errorMessage" class="min-h-0 flex-1">
      <ElTable v-loading="loading" height="100%" :data="rules" row-key="id" empty-text="暂无编号规则">
        <ElTableColumn label="业务类型" min-width="150">
          <template #default="{ row }"><TitleCell :title="row.chinese_name" :note="row.number_type" /></template>
        </ElTableColumn>
        <ElTableColumn label="格式示例" min-width="190">
          <template #default="{ row }">{{ formatExample(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="编号序列" min-width="230">
          <template #default="{ row }">{{ row.sequence_name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="日期段" width="100">
          <template #default="{ row }">{{ dateGranularityLabel(row.date_granularity) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="sequence_padding" label="流水位数" width="100" align="right" />
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <StatusTag
              :tone="row.is_configured ? 'done' : 'neutral'"
              :label="row.is_configured ? '已配置' : '待确认'"
            />
          </template>
        </ElTableColumn>
      </ElTable>
    </div>
  </ListPage>
</template>
