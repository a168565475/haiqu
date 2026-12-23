<script setup lang="ts">
import { computed } from 'vue';
import { useAccessContext } from '../access-context';
import { auditNames } from '../access-text';

/** 只读窗口内容：员工有效权限、授权变更详情 */
const { text, dialogs } = useAccessContext();
const { dialog, dialogError, subject, effective, auditDetail } = dialogs;

const effectiveRows = computed(() =>
  Object.entries(effective.value?.actions || {}).map(([code, entry]) => ({
    code,
    label: text.permissionLabel(code),
    scope: text.effectiveDescription(entry),
    sources: entry.sources.map(source => text.sourceDescription(code, source))
  }))
);
const auditSides = computed(() => {
  if (!auditDetail.value) return [];
  return [
    { title: '变更前', rows: text.auditRows(auditDetail.value.before_data) },
    { title: '变更后', rows: text.auditRows(auditDetail.value.after_data) }
  ];
});
</script>

<template>
  <template v-if="dialog === 'effective'">
    <p>员工：{{ subject?.display_name }}</p>
    <p v-if="!effective && !dialogError" role="status">正在读取有效权限…</p>
    <template v-if="effective">
      <ElAlert v-if="effective.is_superuser" title="超级管理员拥有全部业务权限。" type="info" :closable="false" />
      <ElTable v-else :data="effectiveRows" row-key="code" max-height="420" empty-text="当前没有角色操作授权。">
        <ElTableColumn prop="label" label="操作" min-width="220" />
        <ElTableColumn prop="scope" label="有效范围" min-width="180" />
        <ElTableColumn label="授权角色" min-width="220">
          <template #default="{ row }">
            <span v-for="(source, index) in row.sources" :key="index" class="block">{{ source }}</span>
          </template>
        </ElTableColumn>
      </ElTable>
      <h3 class="mt-12px font-600">旧授权来源（{{ effective.legacy_sources.length }}）</h3>
      <p v-if="!effective.legacy_sources.length" class="text-secondary">没有旧的直接或分组授权。</p>
      <p v-for="(source, index) in effective.legacy_sources" :key="index">
        {{ source.type === 'DIRECT' ? '直接授权' : source.name || '历史角色' }} ·
        {{ text.permissionLabel(source.permission) }}
      </p>
    </template>
  </template>

  <template v-else-if="auditDetail">
    <p>{{ auditNames[auditDetail.action] || '授权变更' }} · {{ auditDetail.actor_name_snapshot }}</p>
    <div class="grid grid-cols-2 gap-16px">
      <section v-for="side in auditSides" :key="side.title">
        <h3 class="mb-4px font-600">{{ side.title }}</h3>
        <dl v-for="row in side.rows" :key="row.label" class="audit-value">
          <dt class="text-12px text-secondary">{{ row.label }}</dt>
          <dd class="whitespace-pre-line break-words">{{ row.value }}</dd>
        </dl>
        <p v-if="!side.rows.length" class="text-secondary">无</p>
      </section>
    </div>
  </template>
</template>

<style scoped lang="scss">
.audit-value {
  padding: 6px 0;
  border-bottom: 1px solid var(--erp-color-border-subtle);
}
</style>
