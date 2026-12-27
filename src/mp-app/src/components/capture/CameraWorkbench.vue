<script setup lang="ts">
import type { CaptureModeCode } from '@/constants/enums'
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref } from 'vue'
import { canRecordVideoInWorkbench } from '@/adapter'
import { toCnIsoNow } from '@/utils/date'
import { capturePhotoFromCamera, captureVideoFromCamera, EVIDENCE_CAPTURE_LIMITS } from '@/utils/evidenceCapture'

const props = withDefaults(defineProps<{
  captureMode: CaptureModeCode
  drafts: LocalDraftMedia[]
  title?: string
  allowVideo?: boolean
  /** 隐患整改/复查场景显式解锁 P 类节点视频录制（T-0037-E-P0-01 / DEC-005） */
  unlockVideo?: boolean
  disabled?: boolean
}>(), {
  title: '现场相机实拍',
  allowVideo: true,
  unlockVideo: false,
  disabled: false,
})

const emit = defineEmits<{
  'update:drafts': [value: LocalDraftMedia[]]
}>()

const capturing = ref(false)
const canShootVideo = computed(() =>
  canRecordVideoInWorkbench({
    captureMode: props.captureMode,
    allowVideo: props.allowVideo,
    unlockVideo: props.unlockVideo,
  }),
)

async function handleTakePhoto() {
  if (props.disabled || capturing.value)
    return
  capturing.value = true
  try {
    const items = await capturePhotoFromCamera(1)
    const next = [...props.drafts]
    for (const item of items) {
      next.push({
        id: `photo-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        mediaType: 'photo',
        tempFilePath: item.tempFilePath,
        sizeBytes: item.size,
        title: `现场照片 ${next.length + 1}`,
        capturedAtIso: toCnIsoNow(),
      })
    }
    emit('update:drafts', next)
  }
  catch (err) {
    const msg = (err as { errMsg?: string, message?: string })?.message || (err as { errMsg?: string })?.errMsg || ''
    if (msg && !msg.includes('cancel'))
      uni.showToast({ title: msg, icon: 'none' })
  }
  finally {
    capturing.value = false
  }
}

async function handleTakeVideo() {
  if (props.disabled || capturing.value)
    return
  capturing.value = true
  try {
    const res = await captureVideoFromCamera({
      maxDurationSec: EVIDENCE_CAPTURE_LIMITS.RECOMMENDED_VIDEO_DURATION_SEC,
      camera: 'back',
      compress: true,
    })
    emit('update:drafts', [
      ...props.drafts,
      {
        id: `video-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        mediaType: 'video',
        tempFilePath: res.tempFilePath,
        sizeBytes: res.size,
        originalSizeBytes: res.originalSize,
        durationSec: Math.round(res.duration),
        compressed: res.compressed,
        title: `现场录像 ${props.drafts.length + 1} (${Math.round(res.duration)}s)`,
        capturedAtIso: toCnIsoNow(),
      },
    ])
  }
  catch (err) {
    const msg = (err as { errMsg?: string, message?: string })?.message || (err as { errMsg?: string })?.errMsg || ''
    if (msg && !msg.includes('cancel'))
      uni.showToast({ title: msg, icon: 'none' })
  }
  finally {
    capturing.value = false
  }
}

function removeDraft(id: string) {
  emit('update:drafts', props.drafts.filter(d => d.id !== id))
}

function formatMb(bytes: number): string {
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}
</script>

<template>
  <view class="cam-box">
    <view class="cam-box__head">
      <text class="cam-box__title">
        {{ props.title }}
      </text>
      <text class="cam-box__rule">
        仅调用原生相机，禁从相册选图
      </text>
    </view>

    <view class="cam-box__actions">
      <wd-button type="primary" plain size="small" :loading="capturing" :disabled="props.disabled" @click="handleTakePhoto">
        拍现场照片
      </wd-button>
      <wd-button v-if="canShootVideo" type="primary" size="small" :loading="capturing" :disabled="props.disabled" @click="handleTakeVideo">
        录现场视频（推荐30s/上限60s）
      </wd-button>
    </view>

    <view v-if="props.drafts.length > 0" class="draft-list">
      <view v-for="d in props.drafts" :key="d.id" class="draft-item">
        <view class="draft-item__info">
          <wd-tag :type="d.mediaType === 'video' ? 'warning' : 'primary'" size="small">
            {{ d.mediaType === 'video' ? '视频' : '照片' }}
          </wd-tag>
          <text class="draft-item__title">
            {{ d.title }}
          </text>
          <text class="draft-item__size">
            {{ formatMb(d.sizeBytes) }}{{ d.sizeBytes > EVIDENCE_CAPTURE_LIMITS.CHUNK_UPLOAD_THRESHOLD_BYTES ? ' · 2MB分片' : '' }}
          </text>
        </view>
        <text class="draft-item__del" @click="removeDraft(d.id)">
          移除
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.cam-box {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 14rpx;
  padding: 18rpx;
  display: flex;
  flex-direction: column;
  gap: 14rpx;

  &__head {
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
    gap: 10rpx;
  }

  &__title {
    font-size: 26rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__rule {
    font-size: 20rpx;
    color: $status-warning;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 14rpx;
  }
}

.draft-list {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
}

.draft-item {
  background-color: #ffffff;
  border: 1rpx solid $border-divider;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;
  gap: 10rpx;

  &__info {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
    min-width: 0;
    flex: 1;
  }

  &__title {
    font-size: 23rpx;
    color: $text-primary;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__size {
    font-size: 20rpx;
    color: $text-tertiary;
    flex-shrink: 0;
  }

  &__del {
    font-size: 22rpx;
    color: $status-danger;
    flex-shrink: 0;
  }
}
</style>
