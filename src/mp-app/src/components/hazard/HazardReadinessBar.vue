<script setup lang="ts">
import type { HazardReadiness } from '@/adapter'
import { HAZARD_STEP_LABELS } from '@/adapter'

const props = defineProps<{
  readiness: HazardReadiness
}>()
</script>

<template>
  <view class="ready-card">
    <view class="ready-card__head">
      <text class="ready-card__title">
        销项 4 项必齐已固化材料
      </text>
      <wd-tag :type="props.readiness.allReady ? 'success' : 'warning'" size="small">
        {{ props.readiness.readyCount }} / 4 已齐备
      </wd-tag>
    </view>
    <text class="ready-card__hint">
      仅统计本节点 status=sealed、未删除、未篡改的已固化记录；草稿与过程补拍不计入。
    </text>
    <view class="ready-grid">
      <view class="ready-chip" :class="props.readiness.hasQzMedia ? 'ready-chip--ok' : ''">
        <text class="ready-chip__label">
          {{ HAZARD_STEP_LABELS.qz_media }}
        </text>
        <text class="ready-chip__val">
          {{ props.readiness.qzMediaCount }} 件
        </text>
      </view>
      <view class="ready-chip" :class="props.readiness.hasQzPaper ? 'ready-chip--ok' : ''">
        <text class="ready-chip__label">
          {{ HAZARD_STEP_LABELS.qz_paper }}
        </text>
        <text class="ready-chip__val">
          {{ props.readiness.qzPaperCount }} 件
        </text>
      </view>
      <view class="ready-chip" :class="props.readiness.hasHwMedia ? 'ready-chip--ok' : ''">
        <text class="ready-chip__label">
          {{ HAZARD_STEP_LABELS.hw_media }}
        </text>
        <text class="ready-chip__val">
          {{ props.readiness.hwMediaCount }} 件
        </text>
      </view>
      <view class="ready-chip" :class="props.readiness.hasHwPaper ? 'ready-chip--ok' : ''">
        <text class="ready-chip__label">
          {{ HAZARD_STEP_LABELS.hw_paper }}
        </text>
        <text class="ready-chip__val">
          {{ props.readiness.hwPaperCount }} 件
        </text>
      </view>
    </view>
    <text v-if="props.readiness.gzCount > 0" class="ready-card__gz">
      另已固化过程补拍（_GZ，可选）：{{ props.readiness.gzCount }} 件
    </text>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.ready-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 12rpx;

  &__head {
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
  }

  &__title {
    font-size: 27rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__hint {
    font-size: 20rpx;
    color: $text-tertiary;
    line-height: 1.45;
  }

  &__gz {
    font-size: 21rpx;
    color: $brand-primary;
  }
}

.ready-grid {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
}

.ready-chip {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 12rpx 16rpx;
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;

  &--ok {
    background-color: $status-success-bg;
    border-color: #bce5d7;
  }

  &__label {
    font-size: 23rpx;
    color: $text-primary;
  }

  &__val {
    font-size: 22rpx;
    font-weight: 600;
    color: $text-secondary;
  }
}
</style>
