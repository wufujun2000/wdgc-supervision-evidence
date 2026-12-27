<script setup lang="ts">
import type { AdaptedNodeTask } from '@/adapter'
import { getCategoryShort, getStageLabel, getStatusLabel } from '@/constants/enums'

const props = defineProps<{
  task: AdaptedNodeTask
  sealedCount: number
  tamperedCount: number
  reviewCount: number
}>()

const emit = defineEmits<{
  open: [task: AdaptedNodeTask]
}>()
</script>

<template>
  <view class="rev-card" @click="emit('open', props.task)">
    <view class="rev-card__top">
      <text class="rev-card__code">
        {{ props.task.node_code }}
      </text>
      <wd-tag :type="props.task.node_status === 'closed_normal' || props.task.node_status === 'closed_rectified' ? 'success' : 'warning'" size="small">
        {{ getStatusLabel(props.task.node_status) }}
      </wd-tag>
      <wd-tag v-if="props.tamperedCount > 0" type="danger" size="small">
        {{ props.tamperedCount }}件异常
      </wd-tag>
    </view>
    <text class="rev-card__title">
      {{ props.task.process_name }}
    </text>
    <text class="rev-card__meta">
      {{ getCategoryShort(props.task.category_code) }} · {{ getStageLabel(props.task.stage_code) }} · {{ props.task.site_part }}
    </text>
    <view class="rev-card__foot">
      <text class="rev-card__stat">
        {{ props.sealedCount }} 件已固化 · {{ props.reviewCount }} 条批注
      </text>
      <text class="rev-card__action">
        审阅批注 ›
      </text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.rev-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 8rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 8rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    font-weight: 600;
    color: $brand-primary;
  }

  &__title {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__meta {
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__foot {
    border-top: 1rpx solid $border-divider;
    padding-top: 10rpx;
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
  }

  &__stat {
    font-size: 21rpx;
    color: $text-tertiary;
  }

  &__action {
    font-size: 23rpx;
    font-weight: 600;
    color: $brand-primary;
  }
}
</style>
