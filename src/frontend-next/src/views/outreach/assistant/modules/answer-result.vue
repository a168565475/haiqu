<script setup lang="ts">
import { ElMessage } from 'element-plus';
import { CopyDocument } from '@element-plus/icons-vue';
import { assistantPosterUrl } from '@/api/outreach';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantMessage } from '@/types/outreach';
import { splitSource } from '../../assistantSource';
import { host, languageName } from '../assistant-display';

defineProps<{ message: AssistantMessage; threadId: string }>();
const emit = defineEmits<{ method: [id: string] }>();

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success('已复制');
  } catch {
    ElMessage.error('复制失败');
  }
}
</script>

<template>
  <div class="answer">
    <ElAlert
      v-for="item in message.result.warnings"
      :key="item"
      type="warning"
      show-icon
      :closable="false"
      :title="item"
    />
    <section>
      <h3>
        结论
        <StatusTag v-if="message.result.stage" tone="active" :label="message.result.stage" />
      </h3>
      <p class="whitespace-pre-wrap text-15px leading-24px">{{ message.result.conclusion }}</p>
    </section>

    <section v-if="message.result.draft">
      <h3>
        {{ message.result.second_draft ? '第 1 条' : '草稿' }}
        <span v-if="message.result.draft_language" class="text-secondary font-400">
          {{ languageName(message.result.draft_language) }}
        </span>
        <ElButton class="ml-auto" size="small" :icon="CopyDocument" @click="copy(message.result.draft)">复制</ElButton>
      </h3>
      <pre class="draft">{{ message.result.draft }}</pre>
    </section>

    <section v-if="message.result.second_draft">
      <h3>
        第 2 条
        <span class="text-secondary font-400">隔几天没回复再发</span>
        <ElButton class="ml-auto" size="small" :icon="CopyDocument" @click="copy(message.result.second_draft)">
          复制
        </ElButton>
      </h3>
      <pre class="draft">{{ message.result.second_draft }}</pre>
      <template v-if="message.result.poster">
        <img
          class="poster"
          :src="assistantPosterUrl(threadId, message.id)"
          :alt="message.result.poster.texts.headline.join(' ')"
        />
        <p class="flex gap-16px">
          <a class="text-primary" :href="assistantPosterUrl(threadId, message.id, { download: true })" download>
            下载横版
          </a>
          <a
            class="text-primary"
            :href="assistantPosterUrl(threadId, message.id, { tall: true, download: true })"
            download
          >
            下载竖版（发 WhatsApp）
          </a>
        </p>
      </template>
    </section>

    <section v-if="message.result.explanation">
      <h3>中文拆解</h3>
      <p class="whitespace-pre-wrap">{{ message.result.explanation }}</p>
    </section>

    <div
      v-if="message.result.next_actions?.length || message.result.missing?.length"
      class="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-20px"
    >
      <section v-if="message.result.next_actions?.length">
        <h3>下一步</h3>
        <ol class="list-decimal pl-20px">
          <li v-for="(item, index) in message.result.next_actions" :key="index">{{ item }}</li>
        </ol>
      </section>
      <section v-if="message.result.missing?.length">
        <h3>还缺</h3>
        <ul class="list-disc pl-20px">
          <li v-for="(item, index) in message.result.missing" :key="index">{{ item }}</li>
        </ul>
      </section>
    </div>

    <section v-if="message.result.evidence?.length">
      <h3>依据</h3>
      <ul class="list-disc pl-20px">
        <li v-for="(item, index) in message.result.evidence" :key="index">
          {{ item.point }}
          <template v-for="(part, partIndex) in splitSource(item.source)" :key="partIndex">
            <a
              v-if="part.url"
              class="mr-8px text-12px text-primary hover:underline"
              :href="part.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ part.text }}
            </a>
            <span v-else class="mr-8px text-12px text-secondary">{{ part.text }}</span>
          </template>
        </li>
      </ul>
    </section>

    <dl v-if="message.methods.length || message.kb_refs.length || message.sources.length" class="refs">
      <template v-if="message.methods.length">
        <dt>方法</dt>
        <dd>
          <button
            v-for="item in message.methods"
            :key="item.id"
            type="button"
            class="text-primary hover:underline"
            @click="emit('method', item.id)"
          >
            {{ item.id }} {{ item.title }}
          </button>
        </dd>
      </template>
      <template v-if="message.kb_refs.length">
        <dt>知识库</dt>
        <dd>
          <span v-for="item in message.kb_refs" :key="item.id">{{ item.title }}</span>
        </dd>
      </template>
      <template v-if="message.sources.length">
        <dt>网页</dt>
        <dd>
          <a
            v-for="url in message.sources"
            :key="url"
            class="text-primary hover:underline"
            :href="url"
            target="_blank"
            rel="noopener noreferrer"
          >
            {{ host(url) }}
          </a>
        </dd>
      </template>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.poster {
  display: block;
  width: 100%;
  max-width: 640px;
  aspect-ratio: 5 / 2;
  margin: 12px 0 8px;
}

.answer {
  display: flex;
  flex-direction: column;
  gap: 16px;
  line-height: 22px;
}

h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 24px;
  margin-bottom: 4px;
  font-weight: 600;
}

.draft {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: 6px;
  background: var(--erp-color-subtle);
  font: inherit;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.refs {
  display: grid;
  gap: 4px 12px;
  padding-top: 12px;
  border-top: 1px solid var(--erp-color-border);
  font-size: 12px;
  grid-template-columns: 40px minmax(0, 1fr);

  dt {
    color: var(--erp-color-text-secondary);
  }

  dd {
    display: flex;
    flex-wrap: wrap;
    gap: 0 16px;
  }
}
</style>
