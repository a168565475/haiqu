<script setup lang="ts">
import { computed, ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { OutreachContact, SuperPain } from '@/types/outreach';
import { OWN_PAIN, useSuperLetter } from '../use-super-letter';

/** 超级开发信：点选组成一段指令，AI 按它写两封 */
const props = defineProps<{ companyId: string; companyName: string; contact: OutreachContact }>();
const emit = defineEmits<{ close: []; started: [] }>();

const {
  page,
  loading,
  busy,
  failure,
  form,
  sentence,
  pains,
  finding,
  product,
  followUp,
  ready,
  choosePain,
  findPains,
  fillFromSentence,
  submit
} = useSuperLetter(props.companyId, props.contact.id);

const writing = ref(false);
const visible = computed({ get: () => true, set: () => emit('close') });
const title = computed(() => `超级开发信：${props.companyName} · ${props.contact.full_name || props.contact.email}`);
const productGroups = computed(() => {
  const all = page.value?.products ?? [];
  return [
    { label: '有照片', items: all.filter(item => item.has_photo) },
    { label: '没有照片', items: all.filter(item => !item.has_photo) }
  ].filter(group => group.items.length);
});
const fitTones: Record<SuperPain['fit'], StatusTone> = { STRONG: 'done', WEAK: 'waiting', NONE: 'neutral' };

async function start() {
  if (!(await submit())) return;
  emit('started');
  emit('close');
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="760" :close-on-click-modal="false">
    <div v-loading="loading" class="super-form min-h-200px">
      <ElAlert v-if="failure" type="error" show-icon :closable="false" :title="failure" />
      <ElAlert v-if="page?.blocked_reason" type="warning" show-icon :closable="false" :title="page.blocked_reason" />

      <template v-if="page">
        <div v-if="writing" class="line" data-testid="super-sentence">
          <ElInput
            v-model="sentence"
            class="field"
            aria-label="自己写一句"
            maxlength="500"
            placeholder="例如：抓座布撕裂这个点，给他推夹棉椅，用低起订量吸引"
            @keyup.enter="sentence.trim() && fillFromSentence()"
          />
          <ElButton
            type="primary"
            plain
            :loading="busy === 'sentence'"
            :disabled="!sentence.trim() || !!busy"
            @click="fillFromSentence"
          >
            填进下面
          </ElButton>
        </div>

        <section aria-label="抓住的痛点">
          <div class="mb-6px flex-y-center gap-8px">
            <h3 class="font-600">抓住的痛点</h3>
            <span v-if="finding" class="text-secondary" role="status">正在从差评、官网里找…</span>
            <ElButton
              v-else
              class="ml-auto"
              size="small"
              :loading="busy === 'pains'"
              :disabled="!!busy || Boolean(page.blocked_reason)"
              @click="findPains(true)"
            >
              重新找
            </ElButton>
          </div>
          <p v-if="page.pains.error" class="mb-6px text-danger">{{ page.pains.error }}</p>
          <p v-else-if="page.pains.status === 'DONE' && !pains.length" class="mb-6px text-warning">没找到合适的痛点</p>
          <ElRadioGroup
            class="pains"
            :model-value="form.pain"
            aria-label="痛点"
            @update:model-value="choosePain(Number($event))"
          >
            <ElRadio v-for="(item, index) in pains" :key="item.problem_zh" :value="index" class="pain">
              <span class="pain-text" :title="item.proof[0]?.text">{{ item.problem_zh }}</span>
              <StatusTag :tone="fitTones[item.fit]" :label="item.fit_label" />
              <a
                v-if="item.proof[0]?.url"
                class="text-12px text-primary"
                :href="item.proof[0].url"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
              >
                网页
              </a>
            </ElRadio>
            <ElRadio :value="OWN_PAIN" class="pain">
              自己写
              <ElInput
                v-if="form.pain === OWN_PAIN"
                v-model="form.own_pain"
                class="w-420px!"
                aria-label="自己写痛点"
                maxlength="300"
              />
            </ElRadio>
          </ElRadioGroup>
        </section>

        <div class="line">
          <span>给他推</span>
          <ElSelect v-model="form.product" class="field" aria-label="主推产品" filterable placeholder="选择产品">
            <ElOptionGroup v-for="group in productGroups" :key="group.label" :label="group.label">
              <ElOption v-for="item in group.items" :key="item.value" :label="item.label" :value="item.value" />
            </ElOptionGroup>
          </ElSelect>
          <span>用</span>
          <ElSelect v-model="form.model" class="w-110px!" aria-label="卖法">
            <ElOption v-for="item in page.models" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
          <span>的卖法</span>
        </div>
        <div v-if="form.model === 'COMBO'" class="line">
          <span>搭配</span>
          <ElSelect v-model="form.second_product" class="field" aria-label="搭配产品" filterable placeholder="选择产品">
            <ElOption
              v-for="item in page.products"
              :key="item.value"
              :label="item.label"
              :value="item.value"
              :disabled="item.value === form.product"
            />
          </ElSelect>
        </div>
        <div class="line">
          <span>拿</span>
          <ElSelect v-model="form.hook" class="w-130px!" aria-label="吸引点">
            <ElOption v-for="item in page.hooks" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
          <span>吸引他，语气</span>
          <ElSelect v-model="form.tone" class="w-180px!" aria-label="语气">
            <ElOption v-for="item in page.tones" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </div>
        <div class="line">
          <span>第二封发</span>
          <ElSelect
            :model-value="followUp"
            class="w-110px!"
            aria-label="第二封发什么"
            @update:model-value="form.follow_up = $event"
          >
            <ElOption
              v-for="item in page.follow_ups"
              :key="item.value"
              :label="item.label"
              :value="item.value"
              :disabled="item.value === 'POSTER' && product?.has_photo === false"
            />
          </ElSelect>
          <span>隔</span>
          <ElInputNumber
            v-model="form.wait_days"
            class="w-110px!"
            aria-label="隔几个工作日"
            :min="1"
            :max="10"
            :value-on-clear="3"
            step-strictly
          />
          <span>个工作日，没回复才发</span>
        </div>
        <div class="line">
          <span>补充</span>
          <ElInput v-model="form.note" class="field" aria-label="补充" maxlength="300" />
        </div>
        <p v-if="page.conditions.length" class="text-secondary">我们的条件：{{ page.conditions.join('；') }}</p>
      </template>
    </div>
    <template #footer>
      <div class="flex gap-8px">
        <ElButton class="mr-auto" :disabled="!page" @click="writing = !writing">
          {{ writing ? '收起' : '自己写一句' }}
        </ElButton>
        <ElButton @click="emit('close')">取消</ElButton>
        <ElButton type="primary" :loading="busy === 'start'" :disabled="!ready || !!busy" @click="start">写信</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.super-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;

  > span {
    flex: none;
  }
}

.field {
  flex: 1 1 200px;
  width: auto !important;
}

.pains {
  display: flex;
  flex-direction: column;
  align-items: stretch;
}

.pain {
  height: auto;
  min-height: 32px;
  margin-right: 0;

  :deep(.el-radio__label) {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    white-space: normal;
  }
}
</style>
