<script setup lang="ts">
import { computed, reactive, watch } from 'vue';
import { sequencePosterUrl } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import PagePanel from '@/components/page/page-panel.vue';
import { injectSequenceReview } from '../use-sequence-review';

/** 超级开发信：业务员给的指令、痛点的依据、海报上的字和照片 */
const { id, detail, generation, reviewing, busy, savePoster } = injectSequenceReview();

const pain = computed(() => generation.value?.super?.pain);
const poster = computed(() => detail.value?.poster);
const isWebUrl = (url: string) => /^https?:\/\//i.test(url);

const form = reactive({ photo: '', kicker: '', first: '', second: '', sub: '' });
const saved = computed(() => {
  const value = poster.value;
  return {
    photo: value?.photo ?? '',
    kicker: value?.kicker ?? '',
    first: value?.headline[0] ?? '',
    second: value?.headline[1] ?? '',
    sub: value?.sub ?? ''
  };
});
const dirty = computed(() =>
  (Object.keys(form) as (keyof typeof form)[]).some(name => form[name].trim() !== saved.value[name])
);
const complete = computed(() => Object.values(form).every(value => value.trim()));
const reset = () => Object.assign(form, saved.value);
watch(saved, reset, { immediate: true });
useUnsavedChanges(() => dirty.value);

function save() {
  return savePoster({
    photo: form.photo,
    kicker: form.kicker.trim(),
    headline: [form.first.trim(), form.second.trim()],
    sub: form.sub.trim()
  });
}

const download = (tall: boolean) =>
  sequencePosterUrl(id.value, { version: poster.value?.version ?? '', tall, download: true });
</script>

<template>
  <PagePanel title="指令">
    <p class="leading-22px">{{ generation?.instruction_zh }}</p>
    <ul v-if="pain?.proof.length" class="mt-10px flex-col gap-6px">
      <li v-for="item in pain.proof" :key="item.url + item.text_zh" class="text-secondary">
        依据：{{ item.text_zh }}
        <a
          v-if="isWebUrl(item.url)"
          class="text-12px text-primary"
          :href="item.url"
          target="_blank"
          rel="noopener noreferrer"
        >
          网页
        </a>
      </li>
    </ul>
    <p v-else-if="pain?.own" class="mt-10px text-secondary">痛点是业务员自己写的</p>
  </PagePanel>
  <PagePanel v-if="poster" title="海报">
    <template #actions>
      <template v-if="dirty && reviewing">
        <ElButton :disabled="!!busy" @click="reset">撤销</ElButton>
        <ElButton type="primary" plain :loading="busy === 'poster'" :disabled="!!busy || !complete" @click="save">
          更新海报
        </ElButton>
      </template>
      <ElDropdown v-else trigger="click">
        <ElButton>下载</ElButton>
        <template #dropdown>
          <ElDropdownMenu>
            <a :href="download(false)" download><ElDropdownItem>横版</ElDropdownItem></a>
            <a :href="download(true)" download><ElDropdownItem>竖版（发 WhatsApp）</ElDropdownItem></a>
          </ElDropdownMenu>
        </template>
      </ElDropdown>
    </template>
    <ElForm label-position="top" :disabled="!reviewing || !!busy" @submit.prevent>
      <ElFormItem v-if="poster.photos.length > 1" label="照片">
        <ElSelect v-model="form.photo" aria-label="海报照片">
          <ElOption v-for="item in poster.photos" :key="item.id" :label="item.caption" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="小标题">
        <ElInput v-model="form.kicker" aria-label="海报小标题" maxlength="40" show-word-limit />
      </ElFormItem>
      <ElFormItem label="标题（两行）">
        <div class="w-full flex-col gap-6px">
          <ElInput v-model="form.first" aria-label="海报标题第一行" maxlength="19" show-word-limit />
          <ElInput v-model="form.second" aria-label="海报标题第二行" maxlength="19" show-word-limit />
        </div>
      </ElFormItem>
      <ElFormItem label="说明">
        <ElInput
          v-model="form.sub"
          aria-label="海报说明"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 3 }"
          maxlength="80"
          show-word-limit
        />
      </ElFormItem>
    </ElForm>
  </PagePanel>
</template>
