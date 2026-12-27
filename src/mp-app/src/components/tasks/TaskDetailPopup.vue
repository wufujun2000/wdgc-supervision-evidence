<script setup lang="ts">
import type { AdaptedMediaItem, AdaptedNodeTask } from '@/adapter'
import type { ProjectNodeReviewOut } from '@/api/module_tenant'
import { ATTACH_TAG, getCategoryShort, getStageLabel, getStatusLabel, MEDIA_TYPE } from '@/constants/enums'
import { formatDateTime } from '@/utils/date'

const props = defineProps<{
  show: boolean
  task: AdaptedNodeTask | null
  mediaItems: AdaptedMediaItem[]
  reviews: ProjectNodeReviewOut[]
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'previewMedia': [item: AdaptedMediaItem]
  'verifyHash': [mediaId: number]
}>()
</script>

<template>
  <wd-popup
    :model-value="props.show"
    position="bottom"
    round
    closable
    custom-style="height: 78vh; display: flex; flex-direction: column;"
    @close="emit('update:show', false)"
  >
    <view v-if="props.task" class="detail-popup">
      <view class="detail-popup__head">
        <text class="detail-popup__code">
          {{ props.task.node_code }} · {{ getStatusLabel(props.task.node_status) }}
        </text>
        <text class="detail-popup__title">
          {{ props.task.process_name }}
        </text>
        <text class="detail-popup__meta">
          {{ getCategoryShort(props.task.category_code) }} · {{ getStageLabel(props.task.stage_code) }} · {{ props.task.site_part }}
        </text>
      </view>

      <scroll-view scroll-y class="detail-popup__body">
        <view v-if="props.task.submit_note" class="note-box">
          <text class="note-box__label">
            提交 / 隐患说明（submit_note）：
          </text>
          <text class="note-box__val">
            {{ props.task.submit_note }}
          </text>
        </view>
        <view v-if="props.task.rectify_note" class="note-box note-box--ok">
          <text class="note-box__label">
            复查销项说明（rectify_note）：
          </text>
          <text class="note-box__val">
            {{ props.task.rectify_note }}
          </text>
        </view>

        <view class="section-head">
          <text class="section-head__title">
            存证媒体（{{ props.mediaItems.length }}）
          </text>
        </view>
        <view v-if="props.mediaItems.length === 0" class="empty-tip">
          暂无已固化媒体记录
        </view>
        <view v-for="m in props.mediaItems" :key="m.id" class="media-card">
          <view class="media-card__top">
            <wd-tag :type="m.status === 'sealed' ? 'success' : 'warning'" size="small">
              {{ m.status === 'sealed' ? '已固化' : '草稿' }}
            </wd-tag>
            <wd-tag v-if="m.attach_tag" :type="ATTACH_TAG[m.attach_tag].tagType" size="small">
              {{ ATTACH_TAG[m.attach_tag].label }}
            </wd-tag>
            <wd-tag v-if="m.sha256_tampered" type="danger" size="small">
              哈希异常
            </wd-tag>
          </view>
          <text class="media-card__name">
            {{ m.filename || MEDIA_TYPE[m.media_type].label }}
          </text>
          <text class="media-card__meta">
            SHA256: {{ m.sha256_hash.slice(0, 16) }}… · {{ m.shot_at_display }}
          </text>
          <view class="media-card__actions">
            <wd-button
              size="small"
              plain
              :type="m.sha256_tampered ? 'default' : 'primary'"
              :disabled="m.sha256_tampered"
              @click="emit('previewMedia', m)"
            >
              {{ m.sha256_tampered ? '篡改已阻断预览' : '受控预览' }}
            </wd-button>
            <wd-button size="small" plain type="info" @click="emit('verifyHash', m.id)">
              即时哈希核验
            </wd-button>
          </view>
        </view>

        <view class="section-head">
          <text class="section-head__title">
            总监批注（{{ props.reviews.length }}）
          </text>
        </view>
        <view v-if="props.reviews.length === 0" class="empty-tip">
          暂无总监审阅批注
        </view>
        <view v-for="rev in props.reviews" :key="rev.id" class="review-item">
          <text class="review-item__meta">
            {{ rev.reviewer_role }} · {{ formatDateTime(rev.created_time) }}
          </text>
          <text class="review-item__text">
            {{ rev.content }}
          </text>
        </view>
      </scroll-view>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.detail-popup {
  height: 100%;
  padding: 28rpx 24rpx calc(28rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 14rpx;

  &__head {
    display: flex;
    flex-direction: column;
    gap: 6rpx;
    padding-right: 48rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    color: $brand-primary;
    font-weight: 600;
  }

  &__title {
    font-size: 30rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__meta {
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__body {
    flex: 1;
    min-height: 0;
  }
}

.note-box {
  background-color: $soft-orange-bg;
  border-radius: 12rpx;
  padding: 14rpx 16rpx;
  margin-bottom: 12rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &--ok {
    background-color: $soft-green-bg;
  }

  &__label {
    font-size: 21rpx;
    color: $text-secondary;
    font-weight: 600;
  }

  &__val {
    font-size: 24rpx;
    color: $text-primary;
    line-height: 1.5;
  }
}

.section-head {
  padding: 14rpx 0 8rpx;

  &__title {
    font-size: 26rpx;
    font-weight: 700;
    color: $text-primary;
  }
}

.empty-tip {
  font-size: 23rpx;
  color: $text-tertiary;
  padding: 12rpx 0;
}

.media-card {
  border: 1rpx solid $border-card;
  border-radius: 12rpx;
  padding: 14rpx 16rpx;
  margin-bottom: 12rpx;
  display: flex;
  flex-direction: column;
  gap: 8rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 8rpx;
  }

  &__name {
    font-size: 24rpx;
    font-weight: 600;
    color: $text-primary;
    word-break: break-all;
  }

  &__meta {
    font-family: monospace;
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 12rpx;
    margin-top: 4rpx;
  }
}

.review-item {
  background-color: $bg-subcard;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  margin-bottom: 10rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &__meta {
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__text {
    font-size: 24rpx;
    color: $text-primary;
    line-height: 1.5;
  }
}
</style>
