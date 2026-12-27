<script setup lang="ts">
import type { AdaptedMediaItem } from '@/adapter'
import { ATTACH_TAG, getStageLabel, MEDIA_TYPE } from '@/constants/enums'

const props = defineProps<{
  item: AdaptedMediaItem
}>()

const emit = defineEmits<{
  preview: [item: AdaptedMediaItem]
  verifyHash: [mediaId: number]
}>()
</script>

<template>
  <view class="special-card">
    <view class="special-card__top">
      <wd-tag type="warning" size="small">
        {{ props.item.nonlist_scene || '00非清单' }}
      </wd-tag>
      <wd-tag v-if="props.item.attach_tag" :type="ATTACH_TAG[props.item.attach_tag].tagType" size="small">
        {{ ATTACH_TAG[props.item.attach_tag].label }}
      </wd-tag>
      <wd-tag v-if="props.item.sha256_tampered" type="danger" size="small">
        哈希异常
      </wd-tag>
      <text class="special-card__stage">
        {{ getStageLabel(props.item.stage_code) }}
      </text>
    </view>
    <text class="special-card__title">
      {{ props.item.core_risk_brief }}
    </text>
    <text class="special-card__file">
      {{ props.item.filename || MEDIA_TYPE[props.item.media_type].label }}
    </text>
    <text class="special-card__meta">
      工号 {{ props.item.shooter_emp_no }} · {{ props.item.shot_at_display }} · {{ props.item.status === 'sealed' ? '已固化' : '草稿' }}
    </text>
    <view class="special-card__actions">
      <wd-button size="small" plain :disabled="props.item.sha256_tampered" @click="emit('preview', props.item)">
        {{ props.item.sha256_tampered ? '篡改已阻断预览' : '受控预览' }}
      </wd-button>
      <wd-button size="small" plain type="info" @click="emit('verifyHash', props.item.id)">
        即时哈希核验
      </wd-button>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.special-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 10rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 8rpx;
  }

  &__stage {
    margin-left: auto;
    font-size: 21rpx;
    color: $text-tertiary;
  }

  &__title {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__file {
    font-family: monospace;
    font-size: 21rpx;
    color: $text-secondary;
    word-break: break-all;
  }

  &__meta {
    font-size: 21rpx;
    color: $text-tertiary;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 12rpx;
  }
}
</style>
