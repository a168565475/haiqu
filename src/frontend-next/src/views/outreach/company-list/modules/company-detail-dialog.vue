<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import InboundHistory from '../../InboundHistory.vue';
import { gradeSourceLabel, gradeTone, siteHref, socialNames } from '../lead-display';
import { useLeadDetailContext } from '../use-lead-detail';
import { useLeadPermissions } from '../use-lead-permissions';
import CompanyContacts from './company-contacts.vue';
import CompanyResearch from './company-research.vue';
import CompanyScore from './company-score.vue';
import CompanyVerify from './company-verify.vue';

/** 客户详情：资料、联系人、官网核验、评分、往来邮件；常用操作固定在窗口底部 */
defineProps<{ canFind: boolean }>();

const router = useRouter();
const { detail, detailVisible, detailLoading, unfitVisible, verifyBusy, verifying, reverify, restore, openGrade } =
  useLeadDetailContext();
const { canChange, canFindSimilar } = useLeadPermissions();

const unfit = computed(() => detail.value?.status === 'DISQUALIFIED');
/** 不开发：同行工厂，有自己的工厂（业务员甲 2026-12-24） */
const statusText = computed(() => {
  const company = detail.value;
  if (!company?.unfit_reason_label) return company?.status_label;
  const why = [company.unfit_reason_label, company.unfit_note].filter(Boolean).join('，');
  const who = [company.unfit_by_name, formatDate(company.unfit_at)].filter(Boolean).join(' ');
  return `${company.status_label}：${why}（${who}）`;
});

const facts = computed(() => {
  const company = detail.value;
  if (!company) return [];
  return [
    { label: '国家', value: company.country_code },
    { label: '类型', value: company.company_type_label },
    { label: '状态', value: statusText.value },
    { label: '负责人', value: company.owner?.display_name },
    { label: '来源', value: company.import_file_name || '手工新建' }
  ];
});

const socials = computed(() =>
  Object.entries(detail.value?.social_links ?? {}).flatMap(([key, link]) => (link ? [{ key, ...link }] : []))
);

const go = (name: string, query: Record<string, string>) => router.push({ name, query });
</script>

<template>
  <AppWindowDialog v-model="detailVisible" :title="detail?.name || '客户'" :width="1040" :auto-max-height-ratio="0.9">
    <div v-loading="detailLoading" class="min-h-160px">
      <div v-if="detail" class="flex-col gap-20px">
        <dl class="facts">
          <div class="col-span-2">
            <dt>官网</dt>
            <dd class="flex flex-wrap items-center gap-x-10px gap-y-4px">
              <a
                v-if="detail.website_url"
                class="text-primary"
                :href="siteHref(detail.website_url)"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ detail.website_url }}
              </a>
              <template v-else>—</template>
              <template v-for="item in socials" :key="item.key">
                <a class="text-primary" :href="item.url" target="_blank" rel="noopener noreferrer">
                  {{ socialNames[item.key] }}
                </a>
                <StatusTag v-if="item.source === 'AI 搜索'" tone="waiting" label="待核对" />
              </template>
            </dd>
          </div>
          <div>
            <dt>等级</dt>
            <dd>
              <StatusTag v-if="detail.grade" :tone="gradeTone(detail.grade)" :label="detail.grade_label" />
              <template v-else>—</template>
              <span v-if="detail.grade_source" class="ml-6px text-secondary">
                {{ gradeSourceLabel[detail.grade_source] }}
              </span>
            </dd>
          </div>
          <div v-for="fact in facts" :key="fact.label">
            <dt>{{ fact.label }}</dt>
            <dd>{{ fact.value || '—' }}</dd>
          </div>
          <div v-if="detail.product_categories?.length" class="col-span-3">
            <dt>产品</dt>
            <dd>{{ detail.product_categories.join('、') }}</dd>
          </div>
          <div class="col-span-3">
            <dt>备注</dt>
            <dd class="whitespace-pre-wrap">{{ detail.notes || '—' }}</dd>
          </div>
        </dl>

        <CompanyResearch :key="detail.id" :company-id="detail.id" />
        <CompanyContacts :company="detail" :can-find="canFind" />
        <CompanyVerify :company="detail" />
        <CompanyScore v-if="detail.verify_result?.score" :score="detail.verify_result.score" />
        <section>
          <h3 class="mb-8px text-15px font-600">收到的邮件</h3>
          <InboundHistory :company-id="detail.id" />
        </section>
      </div>
    </div>
    <template v-if="detail" #footer>
      <ElButton v-if="canChange" :loading="verifyBusy || verifying" @click="reverify">
        {{ verifying ? detail.verify_status_label : '重新核验' }}
      </ElButton>
      <ElButton v-if="canChange" :disabled="verifyBusy" @click="openGrade">人工定级</ElButton>
      <ElButton v-if="canChange && unfit" :loading="verifyBusy" @click="restore">恢复</ElButton>
      <ElButton v-else-if="canChange" :disabled="verifyBusy" @click="unfitVisible = true">不合适</ElButton>
      <ElButton v-if="canFindSimilar" @click="go('outreach-search', { similar: detail.id })">找同类</ElButton>
      <ElButton @click="detailVisible = false">关闭</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 24px;

  > div {
    display: flex;
    gap: 12px;
    min-width: 0;
  }

  dt {
    width: 48px;
    flex: none;
    color: var(--erp-color-text-secondary);
  }

  dd {
    min-width: 0;
    flex: 1;
    overflow-wrap: anywhere;
  }
}
</style>
