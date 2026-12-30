<script setup lang="ts">
import { computed, reactive, ref, useTemplateRef } from 'vue';
import { ElMessage } from 'element-plus';
import {
  applySampleFee,
  createBizSample,
  fetchBizSample,
  fetchOffsetOrders,
  fetchSampleSheet,
  newSubmitKey,
  updateBizSample
} from '@/api/businessPurchasing';
import { downloadBlob } from '@/utils/download';
import { formatDate } from '@/utils/format';
import type { BizFile, BizOptions, Sample, SampleRefund } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import ApplyDialog from '../../shared/apply-dialog.vue';
import { bizError, isConflict, isStale } from '../../shared/biz-access';
import { removeSample } from '../../shared/delete';
import FilePicker from '../../shared/file-picker.vue';
import { paymentTone, today, yuan } from '../../shared/payment-status';
import { searchByPinyin } from '../../shared/pinyin-search';
import StaffSelect from '../../shared/staff-select.vue';

/** 一张样品单：上面是登记，下面是印给工厂的 */
const props = defineProps<{ options: BizOptions }>();
const emit = defineEmits<{ saved: [] }>();

const empty = () => ({
  sample_no: '',
  name: '',
  supplier: null as string | null,
  purchaser: null as string | null,
  salesperson: null as string | null,
  quantity: '1',
  fee: '',
  ordered_on: today() as string | null,
  due_on: null as string | null,
  is_ordered: null as boolean | null,
  refund: '' as SampleRefund,
  refunded_on: null as string | null,
  offset_order: null as string | null,
  remark: '',
  model_no: '',
  coating: '',
  packing: '',
  specification: '',
  print_note: ''
});
const form = reactive(empty());
const images = ref<BizFile[]>([]);
const sample = ref<Sample>();
const visible = ref(false);
const loading = ref(false);
const busy = ref('');
const error = ref('');
const applyDialog = useTemplateRef<InstanceType<typeof ApplyDialog>>('applyDialog');
let key = '';

const can = (action: Sample['allowed_actions'][number]) =>
  sample.value?.allowed_actions.includes(action) ?? action === 'edit';
/** 申请过样品费，供应商和金额就定了 */
const locked = computed(() => Boolean(sample.value?.payment_status));
const paid = computed(() => Boolean(sample.value?.fee_paid_on));
const REFUNDS: { value: SampleRefund; label: string }[] = [
  { value: 'WAITING', label: '待退' },
  { value: 'REFUNDED', label: '已退' },
  { value: 'OFFSET', label: '抵货款' },
  { value: 'NOT_NEEDED', label: '不用退' }
];

const keyword = ref('');
const suppliers = computed(() =>
  searchByPinyin(
    props.options.suppliers.filter(row => !row.is_disabled || row.id === form.supplier),
    keyword.value,
    row => [row.full_name, row.short_name]
  )
);
const staff = computed(() => ({
  purchaser: props.options.employees.filter(row => row.jobs.includes('purchaser')),
  salesperson: props.options.employees.filter(row => row.jobs.includes('salesperson'))
}));

const orders = ref<{ id: string; order_no: string; product_name: string }[]>([]);
async function readOrders() {
  if (!sample.value || !paid.value || !can('edit')) return;
  orders.value = await fetchOffsetOrders(sample.value.id).catch(() => []);
}

function show(data: Sample) {
  sample.value = data;
  Object.keys(form).forEach(name => {
    if (name in data) Object.assign(form, { [name]: data[name as keyof Sample] });
  });
  Object.assign(form, {
    purchaser: data.people.purchaser?.id ?? null,
    salesperson: data.people.salesperson?.id ?? null,
    quantity: data.quantity === null ? '' : String(data.quantity),
    fee: data.fee === null ? '' : String(Number(data.fee)),
    offset_order: data.offset_order?.id ?? null
  });
  images.value = data.images;
}

async function open(id = '') {
  Object.assign(form, empty());
  const me = props.options.employees.find(row => row.id === props.options.me);
  if (me?.jobs.includes('salesperson')) form.salesperson = me.id;
  if (me?.jobs.includes('purchaser')) form.purchaser = me.id;
  images.value = [];
  orders.value = [];
  sample.value = undefined;
  error.value = '';
  key = newSubmitKey();
  visible.value = true;
  if (!id) return;
  loading.value = true;
  try {
    show(await fetchBizSample(id));
    await readOrders();
  } catch (cause) {
    error.value = bizError(cause, '样品单加载失败，请重试。');
  } finally {
    loading.value = false;
  }
}

const number = (text: string) => (text.trim() ? Number(text.replace(/[,，\s¥￥]/g, '')) : null);
function problem() {
  if (!form.sample_no.trim()) return '请填写样品单编号。';
  if (!form.name.trim()) return '请填写样品名称。';
  if ([form.quantity, form.fee].some(text => Number.isNaN(number(text)))) return '数量和样品费要填数字。';
  if (form.refund === 'OFFSET' && !form.offset_order) return '请选择抵哪张订单的货款。';
  return '';
}

async function run(name: string, action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = name;
  error.value = '';
  try {
    await action();
  } catch (cause) {
    if (isConflict(cause)) key = newSubmitKey();
    error.value = isStale(cause) ? '别人刚改过这张样品单，请关掉重新打开再改。' : bizError(cause, '操作失败，请重试。');
  } finally {
    busy.value = '';
  }
}

async function persist(): Promise<Sample | null> {
  error.value = problem();
  if (error.value) return null;
  const body = {
    ...form,
    quantity: number(form.quantity),
    fee: number(form.fee),
    offset_order: form.refund === 'OFFSET' ? form.offset_order : null,
    image_ids: images.value.map(file => file.id)
  };
  const saved = sample.value ? await updateBizSample(sample.value, body) : await createBizSample(body, key);
  show(saved);
  emit('saved');
  return saved;
}

const save = () =>
  run('save', async () => {
    if (!(await persist())) return;
    visible.value = false;
    ElMessage.success('样品单已保存。');
  });

/** 先存一遍，免得申请的金额、印出来的单子和页面上的不一样 */
const apply = () =>
  run('apply', async () => {
    const saved = await persist();
    if (!saved?.fee) return;
    applyDialog.value?.open({
      title: `申请样品费 ${saved.sample_no}`,
      facts: [
        { label: '样品', text: saved.name || '—' },
        { label: '供应商', text: saved.supplier_name || '—' }
      ],
      amount: Number(saved.fee).toFixed(2),
      hasAccount: saved.has_account,
      done: '已申请，等付款。',
      submit: async ({ note, account }, submitKey) => {
        show(await applySampleFee(saved.id, { note, account }, submitKey));
        emit('saved');
      }
    });
  });
const print = (kind: 'pdf' | 'xlsx') =>
  run(kind, async () => {
    const saved = can('edit') ? await persist() : sample.value;
    if (!saved) return;
    const { blob, filename } = await fetchSampleSheet(saved.id, kind);
    downloadBlob(blob, filename ?? `样品单.${kind}`);
  });
async function remove() {
  if (!sample.value || !(await removeSample(sample.value.id))) return;
  visible.value = false;
  emit('saved');
}
/** 只有已退、抵货款才有返还日期 */
function changeRefund() {
  form.refunded_on = ['REFUNDED', 'OFFSET'].includes(form.refund) ? (form.refunded_on ?? today()) : null;
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="sample ? `样品单 ${sample.sample_no}` : '新建样品单'"
    :width="820"
    :close-on-click-modal="false"
  >
    <ElForm v-loading="loading" label-position="top" :disabled="!can('edit')" @submit.prevent>
      <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
      <div class="sample-grid">
        <ElFormItem label="样品单编号" required>
          <ElInput v-model="form.sample_no" maxlength="50" aria-label="样品单编号" />
        </ElFormItem>
        <ElFormItem v-if="options.sees_supplier" label="供应商" class="is-wide">
          <ElSelect
            v-model="form.supplier"
            filterable
            clearable
            :disabled="locked"
            :filter-method="(text: string) => (keyword = text)"
            placeholder="打名称、简称或拼音首字母"
            aria-label="供应商"
            @visible-change="keyword = ''"
          >
            <ElOption v-for="row in suppliers" :key="row.id" :label="row.full_name" :value="row.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="采购">
          <StaffSelect
            v-model="form.purchaser"
            :staff="staff.purchaser"
            :current="sample?.people.purchaser"
            label="采购"
          />
        </ElFormItem>
        <ElFormItem label="业务">
          <StaffSelect
            v-model="form.salesperson"
            :staff="staff.salesperson"
            :current="sample?.people.salesperson"
            label="业务"
          />
        </ElFormItem>
        <ElFormItem label="样品名称" class="is-wide" required>
          <ElInput v-model="form.name" maxlength="200" aria-label="样品名称" />
        </ElFormItem>
        <ElFormItem label="数量"><ElInput v-model="form.quantity" inputmode="numeric" aria-label="数量" /></ElFormItem>
        <ElFormItem label="样品费（免费填 0）">
          <ElInput v-model="form.fee" inputmode="decimal" :disabled="locked" aria-label="样品费" />
        </ElFormItem>
        <ElFormItem label="下单日期">
          <ElDatePicker v-model="form.ordered_on" class="w-full!" value-format="YYYY-MM-DD" />
        </ElFormItem>
        <ElFormItem label="样品交期">
          <ElDatePicker v-model="form.due_on" class="w-full!" value-format="YYYY-MM-DD" />
        </ElFormItem>
      </div>

      <div v-if="sample" class="mb-16px flex-y-center gap-12px" data-testid="fee-state">
        <span class="text-secondary">样品费</span>
        <template v-if="paid">{{ formatDate(sample.fee_paid_on) }} 付了 {{ yuan(sample.fee) }}</template>
        <StatusTag
          v-else-if="sample.payment_status"
          :label="sample.payment_label"
          :tone="paymentTone[sample.payment_status]"
        />
        <template v-else-if="Number(form.fee)">还没申请</template>
        <template v-else>不用付</template>
        <span v-if="sample.robot_error" class="robot-error">没发到钉钉群：{{ sample.robot_error }}</span>
        <ElButton
          v-if="can('edit') && !sample.payment_status && Number(form.fee)"
          size="small"
          :loading="busy === 'apply'"
          @click="apply"
        >
          申请样品费
        </ElButton>
      </div>

      <div class="sample-grid">
        <ElFormItem label="大货下单了吗">
          <ElSelect
            :model-value="form.is_ordered === null ? '' : form.is_ordered"
            aria-label="是否下单"
            @update:model-value="form.is_ordered = $event === '' ? null : $event"
          >
            <ElOption label="还没定" value="" />
            <ElOption label="下单了" :value="true" />
            <ElOption label="没下单" :value="false" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem v-if="paid" label="样品费返还">
          <ElSelect v-model="form.refund" clearable value-on-clear="" aria-label="样品费返还" @change="changeRefund">
            <ElOption v-for="row in REFUNDS" :key="row.value" :label="row.label" :value="row.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem v-if="paid && form.refund === 'OFFSET'" label="抵哪张订单" required>
          <ElSelect
            v-model="form.offset_order"
            filterable
            aria-label="抵哪张订单"
            no-data-text="这家供应商没有进行中的订单"
          >
            <ElOption
              v-for="row in orders"
              :key="row.id"
              :label="`${row.order_no} ${row.product_name}`"
              :value="row.id"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem v-if="paid && ['REFUNDED', 'OFFSET'].includes(form.refund)" label="返还日期">
          <ElDatePicker v-model="form.refunded_on" class="w-full!" value-format="YYYY-MM-DD" />
        </ElFormItem>
        <ElFormItem label="异常情况说明" class="is-full">
          <ElInput v-model="form.remark" type="textarea" autosize maxlength="5000" aria-label="异常情况说明" />
        </ElFormItem>
      </div>

      <h3 class="mb-12px mt-4px border-t-1 border-line border-solid pt-14px text-14px font-600">印给工厂的</h3>
      <div class="sample-grid">
        <ElFormItem label="产品型号"><ElInput v-model="form.model_no" maxlength="100" /></ElFormItem>
        <ElFormItem label="喷塑颜色"><ElInput v-model="form.coating" maxlength="200" /></ElFormItem>
        <ElFormItem label="包装"><ElInput v-model="form.packing" maxlength="500" /></ElFormItem>
        <ElFormItem label="备注"><ElInput v-model="form.print_note" maxlength="500" /></ElFormItem>
        <ElFormItem label="规格说明" class="is-full">
          <ElInput
            v-model="form.specification"
            type="textarea"
            :autosize="{ minRows: 3 }"
            maxlength="5000"
            placeholder="材质、尺寸、颜色、注意事项，一行一条"
            aria-label="规格说明"
          />
        </ElFormItem>
        <ElFormItem label="图片" class="is-full">
          <FilePicker v-model="images" label="样品图片" :limit="4" :readonly="!can('edit')" :pasting="visible" />
        </ElFormItem>
      </div>
    </ElForm>
    <template #footer>
      <div class="w-full flex-y-center">
        <div class="mr-auto flex gap-8px">
          <ElButton v-if="sample && can('edit')" type="danger" plain @click="remove">删除</ElButton>
          <template v-if="sample">
            <ElButton class="ml-0!" :loading="busy === 'pdf'" @click="print('pdf')">下载单子 PDF</ElButton>
            <ElButton class="ml-0!" :loading="busy === 'xlsx'" @click="print('xlsx')">Excel</ElButton>
          </template>
        </div>
        <ElButton @click="visible = false">{{ can('edit') ? '取消' : '关闭' }}</ElButton>
        <ElButton v-if="can('edit')" type="primary" :loading="busy === 'save'" :disabled="loading" @click="save">
          保存
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
  <ApplyDialog ref="applyDialog" />
</template>

<style scoped lang="scss">
.robot-error {
  color: var(--erp-color-danger);
}

.sample-grid {
  display: grid;
  gap: 0 16px;
  grid-template-columns: repeat(4, minmax(0, 1fr));

  .is-wide {
    grid-column: span 2;
  }

  .is-full {
    grid-column: 1 / -1;
  }
}
</style>
