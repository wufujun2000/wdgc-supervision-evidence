<script setup lang="ts">
import type { ProjectNodeWorkbenchOut } from '@/api/module_tenant'

const props = defineProps<{
  workbench: ProjectNodeWorkbenchOut | null
  queueCount: number
  hasSiteDuty: boolean
}>()

const emit = defineEmits<{
  goSelectNode: []
  goRectify: []
  goSpecial: []
  goQueue: []
}>()
</script>

<template>
  <view class="stats-stack">
    <view class="stats-card">
      <view class="stat-item">
        <text class="stat-item__num stat-item__num--blue">
          {{ props.workbench?.pending ?? 0 }}
        </text>
        <text class="stat-item__label">
          待留证
        </text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-item__num stat-item__num--orange">
          {{ props.workbench?.pending_rectify ?? 0 }}
        </text>
        <text class="stat-item__label">
          待整改
        </text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-item__num stat-item__num--green">
          {{ props.workbench?.closed ?? 0 }}
        </text>
        <text class="stat-item__label">
          已闭环
        </text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-item__num">
          {{ Math.round((props.workbench?.completion_rate ?? 0) * 100) }}%
        </text>
        <text class="stat-item__label">
          完整度
        </text>
      </view>
    </view>

    <view v-if="props.hasSiteDuty" class="entry-grid">
      <view class="entry-tile" @click="emit('goSelectNode')">
        <view class="entry-tile__icon entry-tile__icon--blue">
          <wd-icon name="add-circle" size="20px" color="#2d69c1" />
        </view>
        <text class="entry-tile__title">
          选加节点
        </text>
        <text class="entry-tile__sub">
          标准/扩展
        </text>
      </view>
      <view class="entry-tile" @click="emit('goRectify')">
        <view class="entry-tile__icon entry-tile__icon--orange">
          <wd-icon name="warning" size="20px" color="#d97706" />
        </view>
        <text class="entry-tile__title">
          隐患复查
        </text>
        <text class="entry-tile__sub">
          4项齐件销项
        </text>
      </view>
      <view class="entry-tile" @click="emit('goSpecial')">
        <view class="entry-tile__icon entry-tile__icon--purple">
          <wd-icon name="camera" size="20px" color="#6b52c9" />
        </view>
        <text class="entry-tile__title">
          专项取证
        </text>
        <text class="entry-tile__sub">
          00非清单
        </text>
      </view>
      <view class="entry-tile" @click="emit('goQueue')">
        <view class="entry-tile__icon entry-tile__icon--green">
          <wd-icon name="upload" size="20px" color="#2b9b83" />
        </view>
        <text class="entry-tile__title">
          上传队列
        </text>
        <text class="entry-tile__sub">
          {{ props.queueCount > 0 ? `${props.queueCount}项待传` : '2MB分片' }}
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.stats-stack {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}

.stats-card {
  @include card-surface;
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  padding: 24rpx 12rpx;
}

.stat-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6rpx;

  &__num {
    font-size: 38rpx;
    font-weight: 700;
    color: $text-primary;
    line-height: 1.1;

    &--blue {
      color: $brand-primary;
    }

    &--orange {
      color: $status-warning;
    }

    &--green {
      color: $status-success;
    }
  }

  &__label {
    font-size: 22rpx;
    color: $text-secondary;
  }
}

.stat-divider {
  width: 1rpx;
  height: 44rpx;
  background-color: $border-divider;
}

.entry-grid {
  display: flex;
  flex-direction: row;
  gap: 14rpx;
}

.entry-tile {
  flex: 1;
  @include card-surface;
  padding: 20rpx 10rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8rpx;

  &__icon {
    width: 68rpx;
    height: 68rpx;
    border-radius: 16rpx;
    display: flex;
    align-items: center;
    justify-content: center;

    &--blue {
      background-color: $soft-blue-bg;
    }

    &--orange {
      background-color: $soft-orange-bg;
    }

    &--purple {
      background-color: $soft-purple-bg;
    }

    &--green {
      background-color: $soft-green-bg;
    }
  }

  &__title {
    font-size: 24rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__sub {
    font-size: 19rpx;
    color: $text-tertiary;
  }
}
</style>
