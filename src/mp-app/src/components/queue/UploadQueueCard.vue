<script setup lang="ts">
import type { UploadQueueItem } from '@/store/uploadQueueStore'
import { computed } from 'vue'

const props = defineProps<{
  item: UploadQueueItem
}>()

const emit = defineEmits<{
  resume: [id: string]
  pause: [id: string]
  remove: [id: string]
}>()

const statusMeta = computed(() => {
  switch (props.item.status) {
    case 'uploading':
      return { label: '分片上传中', type: 'primary' as const }
    case 'completed':
      return { label: '已固化完成', type: 'success' as const }
    case 'uploaded_pending_seal':
      return { label: '分片已传待固化', type: 'warning' as const }
    case 'failed':
      return { label: '中断待续传', type: 'danger' as const }
    case 'paused':
    default:
      return { label: '已暂停', type: 'warning' as const }
  }
})
</script>

<template>
  <view class="q-card">
    <view class="q-card__top">
      <text class="q-card__code">
        {{ props.item.nodeCode }}
      </text>
      <wd-tag :type="statusMeta.type" size="small">
        {{ statusMeta.label }}
      </wd-tag>
      <text class="q-card__time">
        {{ props.item.updatedAt }}
      </text>
    </view>
    <text class="q-card__name">
      {{ props.item.fileName }}
    </text>
    <text class="q-card__meta">
      {{ (props.item.fileSizeBytes / 1024 / 1024).toFixed(2) }} MB · 2MB/片 · 已确认 {{ props.item.receivedChunks }}/{{ props.item.totalChunks }} 片（{{ props.item.percent }}%）
    </text>
    <wd-progress :percentage="props.item.percent" :color="props.item.status === 'failed' ? '#cf5a52' : '#2d69c1'" />
    <text v-if="props.item.errorReason" class="q-card__err">
      {{ props.item.errorReason }}
    </text>
    <view class="q-card__actions">
      <wd-button
        v-if="props.item.status === 'uploading'"
        size="small"
        plain
        type="warning"
        @click="emit('pause', props.item.id)"
      >
        暂停并保留会话
      </wd-button>
      <wd-button
        v-if="props.item.status === 'paused' || props.item.status === 'failed'"
        size="small"
        type="primary"
        @click="emit('resume', props.item.id)"
      >
        断点续传
      </wd-button>
      <wd-button
        v-if="props.item.status !== 'uploading'"
        size="small"
        plain
        type="default"
        @click="emit('remove', props.item.id)"
      >
        移除记录
      </wd-button>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.q-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 10rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    font-weight: 600;
    color: $brand-primary;
  }

  &__time {
    margin-left: auto;
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__name {
    font-size: 26rpx;
    font-weight: 600;
    color: $text-primary;
    word-break: break-all;
  }

  &__meta {
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__err {
    font-size: 21rpx;
    color: $status-danger;
    line-height: 1.45;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 12rpx;
  }
}
</style>
