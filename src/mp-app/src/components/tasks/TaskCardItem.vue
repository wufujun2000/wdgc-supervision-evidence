<script setup lang="ts">
import type { AdaptedNodeTask, TaskActionGuard } from '@/adapter'
import { CAPTURE_MODE, getCategoryShort, getStageLabel, getStatusLabel } from '@/constants/enums'
import { isDeadlineOverdue } from '@/utils/date'

const props = defineProps<{
  task: AdaptedNodeTask
  guard: TaskActionGuard
  sealedCount: number
}>()

const emit = defineEmits<{
  openDetail: [taskId: number]
  goCapture: [taskId: number]
  goHazard: [taskId: number]
  voidTask: [task: AdaptedNodeTask]
}>()
</script>

<template>
  <view class="task-card">
    <view class="task-card__top" @click="emit('openDetail', props.task.id)">
      <text
        class="mode-badge"
        :class="props.task.capture_mode === 'V' ? 'mode-badge--v' : 'mode-badge--p'"
      >
        {{ CAPTURE_MODE[props.task.capture_mode].short }}
      </text>
      <text class="task-card__code">
        {{ props.task.node_code }}
      </text>
      <text v-if="props.task.node_source === 'tenant_ext'" class="ext-badge">
        扩展
      </text>
      <wd-tag v-if="props.task.node_status === 'closed_rectified'" type="success" size="small">
        隐患已销项
      </wd-tag>
      <wd-tag v-else-if="props.task.node_status === 'closed_normal'" type="success" size="small">
        正常闭环
      </wd-tag>
      <text v-else class="task-card__status">
        {{ getStatusLabel(props.task.node_status) }}
      </text>
    </view>

    <view class="task-card__title" @click="emit('openDetail', props.task.id)">
      {{ props.task.process_name }}
    </view>

    <view class="task-card__meta" @click="emit('openDetail', props.task.id)">
      <text>{{ getCategoryShort(props.task.category_code) }}</text>
      <text class="meta-dot">
        ｜
      </text>
      <text>{{ getStageLabel(props.task.stage_code) }}</text>
      <text class="meta-dot">
        ｜
      </text>
      <text>{{ props.task.site_part }}</text>
      <text class="meta-dot">
        ｜
      </text>
      <text>{{ props.sealedCount }} 件已固化</text>
    </view>

    <view class="task-card__bottom">
      <text
        v-if="props.task.node_status === 'pending_rectify' && isDeadlineOverdue(props.task.rectify_deadline)"
        class="task-card__overdue"
      >
        已超期（截止 {{ props.task.rectify_deadline }}）
      </text>
      <text
        v-else-if="props.task.node_status === 'pending_rectify' && props.task.rectify_deadline"
        class="task-card__time"
      >
        期限 {{ props.task.rectify_deadline }}
      </text>
      <text v-else-if="props.task.node_status === 'closed_rectified'" class="task-card__time">
        销项 {{ props.task.rectified_at_display || props.task.submitted_at_display }}
      </text>
      <text v-else-if="props.task.node_status === 'closed_normal'" class="task-card__time">
        闭环 {{ props.task.submitted_at_display || props.task.created_at_display }}
      </text>
      <text v-else class="task-card__time">
        创建 {{ props.task.created_at_display }}
      </text>

      <view class="task-card__actions">
        <text v-if="props.guard.canVoid" class="action-danger" @click="emit('voidTask', props.task)">
          作废
        </text>
        <text
          v-if="props.task.node_status === 'pending'"
          :class="props.guard.canCapture ? 'action-primary' : 'action-disabled'"
          @click="emit('goCapture', props.task.id)"
        >
          {{ props.guard.captureShortLabel }}
        </text>
        <text
          v-else-if="props.task.node_status === 'pending_rectify'"
          :class="props.guard.canRectify ? 'action-primary' : 'action-disabled'"
          @click="emit('goHazard', props.task.id)"
        >
          {{ props.guard.rectifyShortLabel }}
        </text>
        <text v-else class="action-primary" @click="emit('openDetail', props.task.id)">
          查看记录 ›
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.task-card {
  @include card-surface;
  padding: 20rpx 20rpx 16rpx;
  display: flex;
  flex-direction: column;
  gap: 10rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 8rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__status {
    margin-left: auto;
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__title {
    font-size: 28rpx;
    font-weight: 600;
    color: $text-primary;
    line-height: 1.4;
  }

  &__meta {
    display: flex;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    gap: 4rpx;
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__bottom {
    margin-top: 4rpx;
    padding-top: 12rpx;
    border-top: 1rpx solid $border-divider;
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
    gap: 12rpx;
  }

  &__overdue {
    font-size: 22rpx;
    font-weight: 600;
    color: $status-danger;
  }

  &__time {
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 20rpx;
    flex-shrink: 0;
  }
}

.mode-badge {
  font-size: 20rpx;
  padding: 4rpx 10rpx;
  border-radius: 6rpx;
  font-weight: 500;

  &--v {
    background-color: $soft-red-bg;
    color: $soft-red-fg;
  }

  &--p {
    background-color: $soft-blue-bg;
    color: $soft-blue-fg;
  }
}

.ext-badge {
  font-size: 19rpx;
  padding: 2rpx 8rpx;
  border-radius: 6rpx;
  background-color: $soft-purple-bg;
  color: $soft-purple-fg;
}

.meta-dot {
  color: $border-light;
}

.action-danger {
  font-size: 23rpx;
  color: $status-danger;
  font-weight: 500;
}

.action-primary {
  font-size: 23rpx;
  color: $brand-primary;
  font-weight: 600;
}

.action-disabled {
  font-size: 23rpx;
  color: $text-tertiary;
  font-weight: 500;
}
</style>
