<script setup lang="ts">
import type { AdaptedMediaItem, AdaptedNodeTask } from '@/adapter'
import type { ProjectNodeReviewOut } from '@/api/module_tenant'
import { ref } from 'vue'
import { ATTACH_TAG, getStatusLabel, MEDIA_TYPE } from '@/constants/enums'
import { formatDateTime } from '@/utils/date'

const props = defineProps<{
  show: boolean
  task: AdaptedNodeTask | null
  mediaItems: AdaptedMediaItem[]
  reviews: ProjectNodeReviewOut[]
  canComment: boolean
  submitting: boolean
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'submitComment': [content: string, onSuccess?: () => void]
  'previewMedia': [item: AdaptedMediaItem]
  'verifyHash': [mediaId: number]
}>()

const commentText = ref('')

function handleSubmit() {
  const clean = commentText.value.trim()
  if (!clean) {
    uni.showToast({ title: '请填写审阅批注内容', icon: 'none' })
    return
  }
  emit('submitComment', clean, () => {
    commentText.value = ''
  })
}
</script>

<template>
  <wd-popup
    :model-value="props.show"
    position="bottom"
    round
    closable
    custom-style="height: 86vh; display: flex; flex-direction: column;"
    @close="emit('update:show', false)"
  >
    <view v-if="props.task" class="drawer">
      <view class="drawer__head">
        <text class="drawer__code">
          {{ props.task.node_code }} · {{ getStatusLabel(props.task.node_status) }}
        </text>
        <text class="drawer__title">
          {{ props.task.process_name }}
        </text>
        <text class="drawer__hint">
          总监只追加批注、绝不回退或修改节点状态（已停工/已竣工仍允许批注）。
        </text>
      </view>

      <scroll-view scroll-y class="drawer__body">
        <view v-if="props.task.submit_note" class="note-card">
          <text class="note-card__label">
            原提交/隐患说明（submit_note）
          </text>
          <text class="note-card__val">
            {{ props.task.submit_note }}
          </text>
        </view>
        <view v-if="props.task.rectify_note" class="note-card note-card--ok">
          <text class="note-card__label">
            复查销项说明（rectify_note）
          </text>
          <text class="note-card__val">
            {{ props.task.rectify_note }}
          </text>
        </view>

        <text class="sub-head">
          存证列表（{{ props.mediaItems.length }}）
        </text>
        <view v-for="m in props.mediaItems" :key="m.id" class="media-item">
          <view class="media-item__top">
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
          <text class="media-item__name">
            {{ m.filename || MEDIA_TYPE[m.media_type].label }}
          </text>
          <text class="media-item__hash">
            SHA256: {{ m.sha256_hash.slice(0, 18) }}…
          </text>
          <view class="media-item__actions">
            <wd-button size="small" plain :disabled="m.sha256_tampered" @click="emit('previewMedia', m)">
              {{ m.sha256_tampered ? '篡改已阻断预览' : '受控预览' }}
            </wd-button>
            <wd-button size="small" plain type="info" @click="emit('verifyHash', m.id)">
              即时哈希核验
            </wd-button>
          </view>
        </view>

        <text class="sub-head">
          历史批注（{{ props.reviews.length }}）
        </text>
        <view v-if="props.reviews.length === 0" class="empty-tip">
          暂无历史批注
        </view>
        <view v-for="r in props.reviews" :key="r.id" class="review-box">
          <text class="review-box__meta">
            {{ r.reviewer_role }} · {{ formatDateTime(r.created_time) }}
          </text>
          <text class="review-box__text">
            {{ r.content }}
          </text>
        </view>
      </scroll-view>

      <view v-if="props.canComment" class="drawer__foot">
        <wd-textarea
          v-model="commentText"
          :maxlength="500"
          show-word-limit
          auto-height
          placeholder="填写总监只读审阅批注（最多 500 字）"
        />
        <wd-button type="primary" block :loading="props.submitting" @click="handleSubmit">
          追加审阅批注
        </wd-button>
      </view>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.drawer {
  height: 100%;
  padding: 28rpx 24rpx calc(24rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 12rpx;

  &__head {
    display: flex;
    flex-direction: column;
    gap: 4rpx;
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

  &__hint {
    font-size: 21rpx;
    color: $text-secondary;
  }

  &__body {
    flex: 1;
    min-height: 0;
  }

  &__foot {
    border-top: 1rpx solid $border-divider;
    padding-top: 12rpx;
    display: flex;
    flex-direction: column;
    gap: 10rpx;
  }
}

.note-card {
  background-color: $soft-orange-bg;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  margin-bottom: 10rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &--ok {
    background-color: $soft-green-bg;
  }

  &__label {
    font-size: 20rpx;
    color: $text-secondary;
    font-weight: 600;
  }

  &__val {
    font-size: 23rpx;
    color: $text-primary;
  }
}

.sub-head {
  display: block;
  font-size: 25rpx;
  font-weight: 700;
  color: $text-primary;
  margin: 12rpx 0 8rpx;
}

.media-item {
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  margin-bottom: 10rpx;
  display: flex;
  flex-direction: column;
  gap: 6rpx;

  &__top {
    display: flex;
    flex-direction: row;
    gap: 8rpx;
  }

  &__name {
    font-size: 23rpx;
    font-weight: 600;
    word-break: break-all;
  }

  &__hash {
    font-family: monospace;
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 12rpx;
  }
}

.empty-tip {
  font-size: 22rpx;
  color: $text-tertiary;
}

.review-box {
  background-color: $bg-subcard;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  margin-bottom: 8rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &__meta {
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__text {
    font-size: 23rpx;
    color: $text-primary;
  }
}
</style>
