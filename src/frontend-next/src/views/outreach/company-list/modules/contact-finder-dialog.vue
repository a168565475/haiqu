<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import { useContactFinder } from '../use-contact-finder';
import FinderExtra from './finder-extra.vue';

const props = defineProps<{ companyId: string; companyName: string }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ added: [] }>();

const { page, loading, busy, channel, selected, emailBusy, lookup, running, find, findEmail, toggle, add } =
  useContactFinder(
    visible,
    () => props.companyId,
    () => emit('added')
  );

const people = computed(() => lookup.value?.people ?? []);
const hasPhone = computed(() => people.value.some(person => person.phone));
/** 展会和海关记录只有按“家”计费的渠道才有 */
const extra = computed(() => lookup.value?.extra ?? null);

const emailStates: Record<string, { label: string; tone: StatusTone }> = {
  VALID: { label: '能收信', tone: 'done' },
  RISKY: { label: '没法确认', tone: 'waiting' },
  UNVERIFIED: { label: '没验证', tone: 'neutral' },
  INVALID: { label: '无效', tone: 'danger' }
};
const emailState = (status: string) => emailStates[status] ?? { label: status, tone: 'neutral' as const };

const lookupNote = computed(() => {
  const value = lookup.value;
  if (!value) return '';
  const time = formatDateTime(value.finished_at || value.created_at);
  return `${value.channel} · ${time} · 用了 ${value.credits_used} ${extra.value ? '家' : '点'}`;
});
</script>

<template>
  <AppWindowDialog v-model="visible" :title="`查联系人：${companyName}`" :width="960">
    <div v-loading="loading" class="min-h-160px flex-col gap-12px">
      <div class="flex flex-wrap items-center gap-12px">
        <strong class="font-600">{{ page?.domain || '—' }}</strong>
        <ElRadioGroup v-if="page && page.finders.length > 1" v-model="channel" aria-label="查询渠道">
          <ElRadioButton v-for="item in page.finders" :key="item.code" :value="item.code">
            {{ item.name }}
          </ElRadioButton>
        </ElRadioGroup>
        <span v-else-if="page?.finders.length" class="text-secondary">{{ page.finders[0].name }}</span>
        <div class="ml-auto flex-y-center gap-12px">
          <template v-if="lookup && !running">
            <span class="text-secondary">{{ lookupNote }}</span>
            <ElButton :loading="busy" :disabled="!page?.finders.length" @click="find(true)">重新查</ElButton>
          </template>
          <ElButton
            v-else-if="!lookup"
            type="primary"
            :loading="busy"
            :disabled="!page?.finders.length || !page?.domain"
            @click="find()"
          >
            查联系人
          </ElButton>
        </div>
      </div>

      <ElEmpty v-if="page && !page.finders.length && !lookup" description="没有能用的查联系人渠道" :image-size="64" />
      <p v-else-if="running" class="py-32px text-center text-secondary" role="status">{{ lookup?.status_label }}…</p>
      <ElAlert
        v-else-if="lookup?.status === 'FAILED'"
        :title="lookup.error || '查询失败'"
        type="error"
        show-icon
        :closable="false"
      />

      <template v-if="lookup?.status === 'DONE'">
        <ElTable :data="people" empty-text="没查到人">
          <ElTableColumn width="44">
            <template #default="{ row }">
              <ElCheckbox
                v-if="row.email"
                :aria-label="`选择 ${row.full_name || row.email}`"
                :model-value="row.added || selected.includes(row.email)"
                :disabled="row.added"
                @change="toggle(row, Boolean($event))"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="姓名" min-width="170">
            <template #default="{ row }">
              <a
                v-if="row.linkedin_url"
                class="text-primary"
                :href="row.linkedin_url"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ row.full_name || '—' }}
              </a>
              <template v-else>{{ row.full_name || '—' }}</template>
              <StatusTag v-if="row.decision_maker" class="ml-6px" tone="active" label="关键人" />
            </template>
          </ElTableColumn>
          <ElTableColumn label="职位" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">
              <a
                v-if="row.source_url && !row.linkedin_url"
                class="text-primary"
                :href="row.source_url"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ row.title || '—' }}
              </a>
              <template v-else>{{ row.title || '—' }}</template>
            </template>
          </ElTableColumn>
          <ElTableColumn label="邮箱" min-width="210" show-overflow-tooltip>
            <template #default="{ row, $index }">
              <template v-if="row.email">{{ row.email }}</template>
              <span v-else-if="row.email_missing" class="text-secondary">{{ row.email_lookup }} 没查到</span>
              <ElButton
                v-else-if="page?.email_finder"
                link
                type="primary"
                :loading="emailBusy === $index"
                :disabled="emailBusy !== null"
                @click="findEmail($index)"
              >
                查邮箱
              </ElButton>
              <template v-else>—</template>
            </template>
          </ElTableColumn>
          <ElTableColumn v-if="hasPhone" label="电话" width="136">
            <template #default="{ row }">{{ row.phone ? `+${row.phone}` : '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="邮箱状态" width="136">
            <template #default="{ row }">
              <StatusTag v-if="row.email" v-bind="emailState(row.email_status)" />
              <span v-if="row.confidence" class="ml-6px text-12px text-secondary">{{ row.confidence }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn width="64">
            <template #default="{ row }">
              <span v-if="row.added" class="text-secondary">已加</span>
            </template>
          </ElTableColumn>
        </ElTable>
        <FinderExtra v-if="extra" :extra="extra" />
      </template>
    </div>
    <template #footer>
      <ElButton @click="visible = false">关闭</ElButton>
      <ElButton type="primary" :loading="busy" :disabled="!selected.length" @click="add">
        加进联系人{{ selected.length ? `（${selected.length}）` : '' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
