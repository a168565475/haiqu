<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { P4Source } from '@/types/metalProcessingP4';
import { blockerTexts } from '../metal-text';
import type { DialogMode } from '../use-source-operation';
import QuantityStrip from './quantity-strip.vue';

const props = defineProps<{ source: P4Source; canRegister: boolean; canClose: boolean; busy: boolean }>();
const emit = defineEmits<{ operate: [mode: DialogMode] }>();

const status = computed(() => {
  if (props.source.status === 'CLOSED') return { label: '已结清', tone: 'neutral' } as const;
  if (props.source.status === 'OPEN') return { label: '进行中', tone: 'active' } as const;
  return { label: '来源异常', tone: 'danger' } as const;
});
const quantities = computed(() => [
  { label: '已领支数', value: props.source.issued_pieces },
  { label: '完成加工', value: props.source.completed_pieces },
  { label: '已交接', value: props.source.dispatched_pieces },
  { label: '待外发占用', value: props.source.reserved_pieces },
  { label: '可继续外发', value: props.source.available_pieces }
]);
</script>

<template>
  <div class="flex-col gap-16px p-16px">
    <header class="flex flex-wrap items-start gap-12px">
      <div class="min-w-0">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600 leading-28px">{{ source.part_name || '管材部位' }}</h2>
          <StatusTag v-bind="status" />
        </div>
        <p class="text-secondary">
          领料单 {{ source.issue_number }}，原料 {{ source.bar_count ?? '—' }} 根 / {{ source.meters ?? '—' }} 米
        </p>
        <p class="break-all text-12px text-secondary">部位身份 {{ source.component_identity }}</p>
      </div>
      <div class="ml-auto flex gap-8px">
        <ElButton
          v-if="canClose"
          data-testid="source-close-button"
          :disabled="!source.can_close || busy"
          @click="emit('operate', 'source-close')"
        >
          来源结清
        </ElButton>
        <ElButton
          v-if="canRegister"
          type="primary"
          data-testid="source-completion-button"
          :disabled="!source.can_register || busy"
          @click="emit('operate', 'source-completion')"
        >
          登记加工完成
        </ElButton>
      </div>
    </header>
    <QuantityStrip :items="quantities" data-testid="source-summary" />
    <ElAlert
      v-for="blocker in blockerTexts(source.blockers)"
      :key="blocker"
      :title="blocker"
      type="warning"
      :closable="false"
    />
    <section data-testid="source-processing-history">
      <h3 class="mb-8px font-600">
        加工完成登记记录
        <span class="ml-8px text-secondary font-400">按本条领料部位登记，原料不重复扣库</span>
      </h3>
      <ElTable :data="source.completions || []" border empty-text="暂无加工完成登记">
        <ElTableColumn prop="completion_date" label="完成日期" width="128" />
        <ElTableColumn prop="good_pieces" label="合格完成支数" width="128" align="right" />
        <ElTableColumn prop="actor_name" label="操作人" min-width="100" />
        <ElTableColumn label="登记时间" min-width="160">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </ElTableColumn>
      </ElTable>
    </section>
    <section v-if="source.closure" class="flex-col gap-4px" data-testid="source-closure-history">
      <h3 class="font-600">来源结清记录</h3>
      <p>
        结清时未完成 {{ source.closure.quantities.unfinished_pieces }} 支，完成未交接
        {{ source.closure.quantities.unallocated_pieces }} 支；差额保留。
      </p>
      <p class="whitespace-pre-wrap break-words">{{ source.closure.remark }}</p>
      <p class="text-secondary">
        {{ source.closure.actor_name }}，{{
          formatDateTime(source.closure.created_at)
        }}。来源已停止登记和继续外发；已交接的外发单可继续登记回货。
      </p>
    </section>
  </div>
</template>
