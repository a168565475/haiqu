<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FilterField from '@/components/list/filter-field.vue';
import { formatMoney } from '../../components/amount';
import { MAX_ATTACHMENTS, useDayForm } from '../use-day-form';
import type { DayTarget } from '../use-day-form';
import EvidenceImages from './evidence-images.vue';

/** 某人某天：上面是企微原始打卡，下面补录、扣款和预支 */
const props = defineProps<{ target: DayTarget | null; canWrite: boolean }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ changed: [] }>();

const statusOptions = [
  { value: '', label: '自动（按打卡判定）' },
  { value: 'NORMAL', label: '正常出勤' },
  { value: 'OUTSIDE', label: '外勤 / 出差' },
  { value: 'EXEMPT', label: '免扣 / 已核准' },
  { value: 'REST', label: '休息 / 轮休' },
  { value: 'LEAVE', label: '请假' },
  { value: 'HALF_LEAVE', label: '半天请假' },
  { value: 'ABSENT', label: '缺勤' }
];

const { form, attachments, saving, uploading, deletingId, error, uploadFiles, removeAttachment, save, restoreDefault } =
  useDayForm(open, {
    target: () => props.target,
    canWrite: () => props.canWrite,
    changed: () => emit('changed')
  });

const cell = computed(() => (props.target ? props.target.emp.cells[props.target.ymd] : undefined));
const punches = computed(() => cell.value?.raw_punches ?? []);
const dailyExceptions = computed(() => cell.value?.daily_summary?.exceptions ?? []);
const title = computed(() => {
  const suffix = props.canWrite ? '当日事件与考勤处理' : '当日考勤与事件记录';
  return `${props.target?.emp.name ?? ''} · ${props.target?.ymd ?? ''} ${suffix}`;
});
const records = computed(() =>
  [
    { label: '当日扣款', value: Number(form.fine_amount) > 0 ? `¥${formatMoney(form.fine_amount)}` : '' },
    { label: '扣款/事件说明', value: form.fine_reason },
    { label: '当日预支', value: Number(form.advance_amount) > 0 ? `¥${formatMoney(form.advance_amount)}` : '' },
    { label: '预支说明', value: form.advance_reason },
    { label: '备注', value: form.remark }
  ].filter(item => item.value)
);
</script>

<template>
  <AppWindowDialog v-model="open" :title="title" :width="680">
    <section class="raw-punches rounded-6px px-12px py-10px">
      <h3 class="mb-4px font-600">企业微信原始记录（只读留底）</h3>
      <p v-for="(punch, index) in punches" :key="index" class="flex gap-12px">
        <span>{{ punch.time }} · {{ punch.type || '打卡' }}</span>
        <span :class="punch.exceptions.length ? 'text-danger' : 'text-success'">
          {{ punch.exceptions.join('、') || '正常' }}
        </span>
      </p>
      <p v-if="!punches.length" class="text-secondary">当日暂无企业微信原始打卡流水</p>
      <p v-if="dailyExceptions.length" class="text-danger">日报异常：{{ dailyExceptions.join('、') }}</p>
    </section>

    <div v-if="canWrite" class="day-form mt-14px">
      <FilterField label="状态修正">
        <ElSelect v-model="form.status_override" aria-label="状态修正" :empty-values="[null, undefined]">
          <ElOption v-for="item in statusOptions" :key="item.value" v-bind="item" />
        </ElSelect>
      </FilterField>
      <FilterField label="补录上班（留空用原打卡）">
        <ElInput v-model="form.punch_in" aria-label="补录上班" placeholder="例如 08:00" />
      </FilterField>
      <FilterField label="补录下班（留空用原打卡）">
        <ElInput v-model="form.punch_out" aria-label="补录下班" placeholder="例如 17:30" />
      </FilterField>
      <FilterField label="出勤工时（留空自动算）">
        <ElInputNumber
          v-model="form.work_hours"
          class="!w-112px"
          aria-label="出勤工时"
          :controls="false"
          :min="0"
          :max="24"
          :step="0.5"
          :precision="2"
        />
      </FilterField>
      <FilterField label="当日扣款（元）">
        <ElInputNumber
          v-model="form.fine_amount"
          class="!w-112px"
          aria-label="当日扣款"
          :controls="false"
          :min="0"
          :max="100000"
          :step="10"
          :precision="2"
        />
      </FilterField>
      <FilterField class="is-wide" label="事件说明">
        <ElInput
          v-model="form.fine_reason"
          type="textarea"
          autosize
          maxlength="500"
          aria-label="事件说明"
          placeholder="当日发生了什么，如：未穿工服罚款、品质返工扣款、忘打卡已核实"
        />
      </FilterField>
      <FilterField label="当日预支（元）">
        <ElInputNumber
          v-model="form.advance_amount"
          class="!w-112px"
          aria-label="当日预支"
          :controls="false"
          :min="0"
          :max="100000"
          :step="100"
          :precision="2"
        />
      </FilterField>
      <FilterField class="is-wide" label="预支说明">
        <ElInput
          v-model="form.advance_reason"
          maxlength="500"
          aria-label="预支说明"
          placeholder="例如：微信转账预支、借条留底（借条可在下面上传）"
        />
      </FilterField>
      <p class="is-full text-12px text-secondary">扣款和预支月底自动汇总到工资表。</p>
      <FilterField class="is-full" label="现场/凭证图">
        <EvidenceImages
          :items="attachments"
          :limit="MAX_ATTACHMENTS"
          editable
          :uploading="uploading"
          :deleting-id="deletingId"
          @upload="uploadFiles"
          @remove="removeAttachment"
        />
      </FilterField>
      <FilterField class="is-full" label="内部备注">
        <ElInput v-model="form.remark" type="textarea" autosize maxlength="500" aria-label="内部备注" />
      </FilterField>
    </div>
    <section v-else-if="records.length || attachments.length" class="mt-14px">
      <h3 class="mb-4px font-600">行政处理、扣款与预支记录</h3>
      <p v-for="item in records" :key="item.label">
        <span class="text-secondary">{{ item.label }}：</span>
        {{ item.value }}
      </p>
      <EvidenceImages :items="attachments" :limit="MAX_ATTACHMENTS" />
    </section>
    <ElAlert v-if="error" class="mt-12px" type="error" :title="error" show-icon :closable="false" />

    <template #footer>
      <ElButton
        v-if="canWrite && cell?.has_override"
        class="mr-auto"
        type="danger"
        plain
        :loading="saving"
        @click="restoreDefault"
      >
        恢复默认
      </ElButton>
      <ElButton @click="open = false">关闭</ElButton>
      <ElButton v-if="canWrite" type="primary" :loading="saving" @click="save(false)">保存修正</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.raw-punches {
  background: var(--erp-color-subtle);
}

.day-form {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.is-wide {
  grid-column: span 2;
}

.is-full {
  grid-column: 1 / -1;
}
</style>
