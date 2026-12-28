<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { ArrowDown } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import InboundHistory from '../inbound-list/modules/inbound-history.vue';
import { sequenceTone } from '../sequence-list/sequence-status';
import EvidencePanel from './modules/evidence-panel.vue';
import LetterPanel from './modules/letter-panel.vue';
import ReviewNotes from './modules/review-notes.vue';
import SuperPanel from './modules/super-panel.vue';
import ValuesPanel from './modules/values-panel.vue';
import { provideSequenceReview, useSequenceReview } from './use-sequence-review';

const router = useRouter();
const review = useSequenceReview();
provideSequenceReview(review);
const {
  canView,
  canChange,
  loading,
  busy,
  errorMessage,
  saveError,
  detail,
  generation,
  isSuper,
  reviewing,
  sendingLabel,
  load,
  approve,
  rewrite,
  regenerate,
  withNote
} = review;

const canStop = computed(() => canChange.value && ['ACTIVE', 'PAUSED'].includes(detail.value?.status ?? ''));

/** DeepSeek 写的、翻的，审核前先看见提醒；已经选了发英文版就不用说译文了 */
const cautions = computed(() => {
  const { SUPER, TRANSLATE } = generation.value?.cautions ?? {};
  const local = detail.value?.local_language && detail.value.send_english ? '' : TRANSLATE;
  return reviewing.value ? [SUPER, local].filter(line => line) : [];
});

const facts = computed(() => {
  const current = detail.value;
  if (!current) return [];
  return [
    {
      label: '收件人',
      value:
        current.email_status === 'VALID' ? current.to_email : `${current.to_email}（${current.email_status_label}）`
    },
    { label: '发件', value: current.mailbox || '—' },
    ...(current.reply_to ? [{ label: '回复到', value: current.reply_to }] : []),
    isSuper.value
      ? { label: '类型', value: current.kind_label }
      : { label: '模板', value: `${current.template_version ?? '—'}（${current.language_code}）` },
    { label: '发出的是', value: sendingLabel.value },
    ...(current.reviewed_at
      ? [{ label: '审核', value: `${current.reviewed_by_name} 于 ${formatDateTime(current.reviewed_at)}` }]
      : [])
  ];
});

const back = () => router.push({ name: 'outreach-sequences' });

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看开发信" :image-size="72" />
  <PageState v-else :loading="loading" :error="errorMessage" error-title="开发信加载失败" @retry="load">
    <section v-if="detail" class="review-page" aria-label="审核开发信">
      <!-- 头部不跟着内容滚动，审核按钮一直看得见 -->
      <DetailHeader
        class="shrink-0"
        :title="`${detail.company_name} · ${detail.contact_name || detail.to_email}`"
        :status="{ label: detail.status_label, tone: sequenceTone(detail.status) }"
        :facts="facts"
      >
        <template #actions>
          <ElButton @click="back">返回</ElButton>
          <ElButton :loading="loading" @click="load">刷新</ElButton>
          <template v-if="reviewing">
            <ElButton v-if="isSuper" :disabled="!!busy" :loading="busy === 'regenerate'" @click="rewrite">
              换个写法
            </ElButton>
            <ElDropdown v-else trigger="click" :disabled="!!busy" @command="regenerate($event === 'research')">
              <ElButton :loading="busy === 'regenerate'" :disabled="!!busy">
                重新生成
                <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
              </ElButton>
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem command="fill">只重新填空（1 次 AI）</ElDropdownItem>
                  <ElDropdownItem command="research">重新研究再填空（2 次 AI）</ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
            <ElButton :disabled="!!busy" :loading="busy === 'discard'" @click="withNote('discard')">放弃</ElButton>
            <ElButton
              type="primary"
              data-testid="approve"
              :disabled="!!busy"
              :loading="busy === 'approve'"
              @click="approve"
            >
              通过并排队
            </ElButton>
          </template>
          <ElButton
            v-if="canStop"
            type="danger"
            plain
            data-testid="stop"
            :disabled="!!busy"
            :loading="busy === 'stop'"
            @click="withNote('stop')"
          >
            停止发送
          </ElButton>
        </template>
      </DetailHeader>
      <ElAlert
        v-if="saveError"
        class="shrink-0"
        data-testid="save-error"
        type="error"
        show-icon
        :title="saveError"
        @close="saveError = ''"
      />
      <ElAlert
        v-for="line in cautions"
        :key="line"
        class="shrink-0"
        data-testid="caution"
        type="warning"
        show-icon
        :closable="false"
        :title="line"
      />
      <ReviewNotes class="shrink-0" />
      <div class="review-grid">
        <aside class="review-side">
          <SuperPanel v-if="isSuper" />
          <ValuesPanel v-else />
          <EvidencePanel />
          <PagePanel title="收到的邮件"><InboundHistory :contact-id="detail.contact_id" /></PagePanel>
        </aside>
        <LetterPanel />
      </div>
    </section>
    <template #actions><ElButton @click="back">返回列表</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
.review-page {
  display: flex;
  height: 100%;
  flex-direction: column;
  gap: 12px;
}

// 左边填空和依据、右边信，各自滚动，改填空时一直能对着信看
.review-grid {
  display: grid;
  min-height: 0;
  flex: 1;
  grid-template-columns: 372px minmax(0, 1fr);
  gap: 12px;
}

.review-side {
  display: flex;
  min-height: 0;
  flex-direction: column;
  gap: 12px;
  overflow: auto;

  > * {
    flex: none;
  }
}

@media (max-width: 1100px) {
  .review-grid {
    display: flex;
    flex-direction: column;
    overflow: auto;

    > * {
      flex: none;
      overflow: visible;
    }
  }
}
</style>
