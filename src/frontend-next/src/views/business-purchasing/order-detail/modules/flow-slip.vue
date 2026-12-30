<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { reviewContract, sendSignedContract } from '@/api/businessPurchasing';
import { formatDateTime } from '@/utils/format';
import type { BizFile, OrderAction, OrderDetail, Versioned } from '@/types/businessPurchasing';
import { bizError, isStale } from '../../shared/biz-access';
import FilePicker from '../../shared/file-picker.vue';
import { flowSteps } from './flow';

/** 别在合同旁边的流转单：一步一行，轮到哪一步，要按的就在那一行 */
const props = defineProps<{ order: OrderDetail; etag: string; busy: string }>();
const emit = defineEmits<{
  changed: [result: Versioned<OrderDetail>];
  stale: [];
  supplier: [];
  generate: [];
  download: [version: number, kind: 'pdf' | 'xlsx'];
}>();

const can = (action: OrderAction) => props.order.allowed_actions.includes(action);
const steps = computed(() => flowSteps(props.order));
const latest = computed(() => props.order.contracts[0]);
const older = computed(() => props.order.contracts.slice(1));
const showOlder = ref(false);

/** 盖章合同在这里直接传；交上去以后还能换，审过了就不能动 */
const files = ref<BizFile[]>([]);
const replacing = ref(false);
watch(
  () => props.order,
  order => {
    files.value = [...order.review.files];
    replacing.value = false;
  },
  { immediate: true }
);
const uploading = computed(() => can('submit_review') && (props.order.review.status !== 'PENDING' || replacing.value));

const working = ref('');
async function run(name: string, action: () => Promise<Versioned<OrderDetail>>, done: string) {
  if (working.value) return;
  working.value = name;
  try {
    emit('changed', await action());
    ElMessage.success(done);
  } catch (error) {
    if (isStale(error)) emit('stale');
    else ElMessage.error(bizError(error, '操作失败，请重试。'));
  } finally {
    working.value = '';
  }
}
/** 旧合同只存图，不用审核 */
const old = computed(() => Boolean(props.order.imported_from));
const changed = computed(
  () => files.value.map(file => file.id).join() !== props.order.review.files.map(file => file.id).join()
);
function send() {
  if (!old.value && !files.value.length) {
    ElMessage.warning('先传供应商盖过章的合同图片。');
    return;
  }
  const ids = files.value.map(file => file.id);
  run('send', () => sendSignedContract(props.order.id, ids, props.etag), old.value ? '盖章合同已保存。' : '已交审核。');
}
const approve = () => run('approve', () => reviewContract(props.order.id, props.etag), '审核通过。');
async function reject() {
  const answer = await ElMessageBox.prompt('退回的原因', `退回 ${props.order.order_no} 的盖章合同`, {
    inputValidator: value => Boolean(value?.trim()) || '请填写原因。',
    confirmButtonText: '退回',
    cancelButtonText: '取消'
  }).catch(() => null);
  if (!answer) return;
  const reason = (answer as { value: string }).value;
  await run('reject', () => reviewContract(props.order.id, props.etag, reason), '已退回。');
}
</script>

<template>
  <ol class="slip" aria-label="走到哪一步">
    <li
      v-for="step in steps"
      :key="step.key"
      :class="`is-${step.state}`"
      :aria-current="step.state === 'now' && 'step'"
    >
      <h3>{{ step.label }}</h3>
      <div class="what">
        <p v-if="step.key === 'supplier' && order.supplier_name">{{ order.supplier_name }}</p>
        <p v-if="step.key === 'contract' && latest">
          第 {{ latest.version_number }} 版
          <span v-if="step.state === 'now'" class="is-wrong">改过了，要重新生成</span>
        </p>
        <p v-if="step.key === 'review' && step.state === 'done'">通过</p>
        <p v-if="step.key === 'signed' && order.review.status === 'REJECTED'" class="is-wrong">
          {{ order.review.by }}退回：{{ order.review.reason }}
        </p>
        <p v-if="step.state === 'done' && step.who" class="who">{{ step.who }} {{ formatDateTime(step.on) }}</p>

        <template v-if="step.key === 'supplier' && step.state === 'now'">
          <ElButton v-if="can('choose_supplier')" type="primary" @click="emit('supplier')">选供应商</ElButton>
          <p v-else class="who">{{ step.waiting }}</p>
        </template>

        <template v-if="step.key === 'contract'">
          <div v-if="latest || (step.state === 'now' && can('generate'))" class="buttons">
            <ElButton
              v-if="step.state === 'now' && can('generate')"
              type="primary"
              :loading="busy === 'generate'"
              @click="emit('generate')"
            >
              {{ latest ? '重新生成' : '生成合同' }}
            </ElButton>
            <template v-if="latest">
              <ElButton
                :loading="busy === `pdf${latest.version_number}`"
                @click="emit('download', latest.version_number, 'pdf')"
              >
                PDF
              </ElButton>
              <ElButton
                :loading="busy === `xlsx${latest.version_number}`"
                @click="emit('download', latest.version_number, 'xlsx')"
              >
                Excel
              </ElButton>
            </template>
            <ElButton
              v-if="older.length"
              link
              type="primary"
              :aria-expanded="showOlder"
              @click="showOlder = !showOlder"
            >
              {{ showOlder ? '收起旧版' : `旧版 ${older.length} 份` }}
            </ElButton>
          </div>
          <p v-else-if="step.state === 'now'" class="who">{{ step.waiting }}</p>
          <ul v-if="showOlder" class="older">
            <li v-for="version in older" :key="version.version_number">
              <span>第 {{ version.version_number }} 版</span>
              <span class="who">{{ version.created_by }} {{ formatDateTime(version.created_at) }}</span>
              <ElButton link type="primary" @click="emit('download', version.version_number, 'pdf')">PDF</ElButton>
              <ElButton link type="primary" @click="emit('download', version.version_number, 'xlsx')">Excel</ElButton>
              <FilePicker v-if="version.signed.length" :model-value="version.signed" label="旧的盖章合同" readonly />
            </li>
          </ul>
        </template>

        <template v-if="step.key === 'signed'">
          <template v-if="uploading">
            <FilePicker v-model="files" label="盖章合同" :limit="20" :pasting="uploading" large />
            <div class="buttons">
              <ElButton v-if="!old || changed" type="primary" :loading="working === 'send'" @click="send">
                {{ old ? '保存图片' : '交经理审核' }}
              </ElButton>
              <ElButton v-if="replacing" @click="replacing = false">取消</ElButton>
            </div>
          </template>
          <template v-else>
            <FilePicker
              v-if="order.review.files.length"
              :model-value="order.review.files"
              label="盖章合同"
              readonly
              large
            />
            <p v-else-if="step.state === 'now'" class="who">{{ step.waiting }}</p>
            <ElButton v-if="can('submit_review')" link type="primary" @click="replacing = true">换图片</ElButton>
          </template>
        </template>

        <template v-if="step.key === 'review'">
          <div v-if="can('review_approve')" class="buttons">
            <ElButton type="primary" :loading="working === 'approve'" @click="approve">通过</ElButton>
            <ElButton :loading="working === 'reject'" @click="reject">退回</ElButton>
          </div>
          <p v-else-if="step.state === 'now'" class="who">{{ step.waiting }}</p>
          <ElButton v-else-if="can('review_reject')" link type="primary" @click="reject">改成退回</ElButton>
        </template>
      </div>
    </li>
  </ol>
</template>

<style scoped lang="scss">
.slip > li {
  position: relative;
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  border-bottom: 1px solid var(--erp-color-border);

  > h3 {
    padding: 10px 0 10px 16px;
    font-weight: 400;
    line-height: 22px;
  }

  // 正等着办的那一行：左边一道实线，字加粗，整张流转单上只有这一处
  &.is-now {
    box-shadow: inset 3px 0 0 var(--erp-color-primary);

    > h3 {
      font-weight: 600;
    }
  }

  &.is-later {
    color: var(--erp-color-text-muted);
  }
}

.what {
  display: grid;
  gap: 6px;
  justify-items: start;
  padding: 10px 16px 10px 8px;
  line-height: 22px;
}

.who {
  color: var(--erp-color-text-secondary);
}

.is-wrong {
  color: var(--erp-color-danger);
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;

  .el-button {
    margin-left: 0;
  }
}

.older li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 10px;

  .el-button {
    margin-left: 0;
  }
}
</style>
