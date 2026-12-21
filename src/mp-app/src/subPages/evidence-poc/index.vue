<script setup lang="ts">
import type { CapturedPhotoItem, CapturedVideoResult, EvidencePocUploadState } from '@/utils/evidenceCapture'
import type { EvidenceUploadProgress, EvidenceUploadResult, EvidenceUploadTask } from '@/utils/evidenceUpload'
import { computed, ref, shallowRef } from 'vue'
import { buildEvidencePocSummary, capturePhotoFromCamera, captureVideoFromCamera, uploadCapturedEvidence } from '@/utils/evidenceCapture'

definePage({
  name: 'evidence-poc',
  style: { navigationBarTitleText: '真机证据 PoC' },
})

const projectIdInput = ref('')
const deviceText = ref('')
const networkText = ref('未知')
const networkType = ref('unknown')
const locationText = ref('未测试')
const locationStatus = ref<'untested' | 'success' | 'failed'>('untested')
const locationAccuracyMeters = ref<number>()
const busyAction = ref('')
const operationError = ref('')
const mediaKind = ref<'photo' | 'video'>()
const currentFile = ref<CapturedPhotoItem | CapturedVideoResult>()
const capturedAt = ref<string>()
const progress = ref<EvidenceUploadProgress>({ received: 0, total: 0, percent: 0 })
const uploadState = ref<EvidencePocUploadState>('idle')
const uploadResult = ref<EvidenceUploadResult>()
const activeTask = shallowRef<EvidenceUploadTask>()
const uploading = ref(false)
const cancelRequested = ref(false)
const statusText = ref('请先拍摄照片或录制视频')

const busy = computed(() => busyAction.value !== '')
const currentVideo = computed(() => mediaKind.value === 'video' ? currentFile.value as CapturedVideoResult : undefined)
const compressionText = computed(() => {
  const file = currentVideo.value
  if (!file)
    return ''
  if (!file.compressed && file.originalSize > 0 && file.originalSize <= 5 * 1024 * 1024)
    return '原片≤5MiB，常规模式无需压缩'
  if (!file.compressed)
    return '未执行压缩或压缩不可用'
  if (file.originalSize <= 0)
    return '原片体积未知，无法计算压缩率'
  return `压缩后 / 原片：${(file.size / file.originalSize * 100).toFixed(1)}%`
})

function errorText(error: unknown): string {
  const value = error as { message?: string, errMsg?: string } | null
  return value?.message || value?.errMsg || String(error)
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0)
    return '未知'
  if (bytes < 1024)
    return `${bytes} B`
  if (bytes < 1024 * 1024)
    return `${(bytes / 1024).toFixed(1)} KiB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MiB`
}

function refreshNetwork() {
  uni.getNetworkType({
    success: (result) => {
      networkType.value = result.networkType
      networkText.value = result.networkType
    },
    fail: (error) => {
      networkType.value = 'unavailable'
      networkText.value = `读取失败：${errorText(error)}`
    },
  })
}

function resetCapture() {
  currentFile.value = undefined
  capturedAt.value = undefined
  mediaKind.value = undefined
  uploadResult.value = undefined
  uploadState.value = 'idle'
  progress.value = { received: 0, total: 0, percent: 0 }
  operationError.value = ''
  statusText.value = '正在调用相机，请留意相机/麦克风授权'
}

async function handlePhoto() {
  if (busy.value || uploading.value)
    return
  resetCapture()
  busyAction.value = 'capture'
  try {
    const files = await capturePhotoFromCamera(1)
    const file = files[0]
    if (!file)
      throw new Error('未获取到拍摄照片')
    currentFile.value = file
    capturedAt.value = new Date().toISOString()
    mediaKind.value = 'photo'
    uploadState.value = 'ready'
    statusText.value = '照片采集成功，可检查翻拍清晰度后上传'
  }
  catch (error) {
    operationError.value = errorText(error)
    statusText.value = '照片采集未完成'
  }
  finally {
    busyAction.value = ''
  }
}

async function handleVideo(maxDurationSec: 30 | 60) {
  if (busy.value || uploading.value)
    return
  resetCapture()
  busyAction.value = 'capture'
  try {
    const file = await captureVideoFromCamera({ maxDurationSec, camera: 'back', compress: true, forceCompress: true })
    currentFile.value = file
    capturedAt.value = new Date().toISOString()
    mediaKind.value = 'video'
    uploadState.value = 'ready'
    statusText.value = `${maxDurationSec}s 档位录像完成，可播放检查并上传`
  }
  catch (error) {
    operationError.value = errorText(error)
    statusText.value = `${maxDurationSec}s 档位录像未完成`
  }
  finally {
    busyAction.value = ''
  }
}

function handleLocation() {
  if (busy.value || uploading.value)
    return
  busyAction.value = 'location'
  locationText.value = '正在请求定位授权'
  uni.getLocation({
    type: 'gcj02',
    success: (result) => {
      locationStatus.value = 'success'
      locationAccuracyMeters.value = Number.isFinite(result.accuracy) ? Math.round(result.accuracy) : undefined
      const accuracy = locationAccuracyMeters.value === undefined ? '' : `，精度约 ${locationAccuracyMeters.value}m`
      locationText.value = `定位授权成功${accuracy}（未复制经纬度）`
    },
    fail: (error) => {
      locationStatus.value = 'failed'
      locationAccuracyMeters.value = undefined
      locationText.value = `定位授权失败：${errorText(error)}`
    },
    complete: () => busyAction.value = '',
  })
}

async function handleUpload() {
  const file = currentFile.value
  const projectId = Number(projectIdInput.value)
  if (!file || uploading.value)
    return
  if (!Number.isSafeInteger(projectId) || projectId <= 0) {
    operationError.value = '请输入正整数项目 ID'
    return
  }

  operationError.value = ''
  uploadResult.value = undefined
  uploadState.value = 'uploading'
  progress.value = { received: 0, total: 0, percent: 0 }
  uploading.value = true
  cancelRequested.value = false
  statusText.value = '正在计算文件 SHA256 并初始化/恢复上传会话'
  const task = uploadCapturedEvidence(projectId, file, {
    onProgress: value => progress.value = value,
  })
  activeTask.value = task
  try {
    uploadResult.value = await task
    uploadState.value = 'done'
    statusText.value = '上传完成，已获取远端对象信息'
  }
  catch (error) {
    uploadState.value = cancelRequested.value ? 'cancelled' : 'interrupted'
    if (cancelRequested.value) {
      statusText.value = '已取消；再次上传将先查询既有会话与服务端 received_chunks'
    }
    else {
      statusText.value = '上传未完成，请检查网络后重试；详细错误仅显示在本页'
      operationError.value = errorText(error)
    }
  }
  finally {
    activeTask.value = undefined
    uploading.value = false
    cancelRequested.value = false
  }
}

async function handleCancel() {
  if (!activeTask.value)
    return
  cancelRequested.value = true
  statusText.value = '正在取消当前请求，上传会话保留'
  await activeTask.value.cancel()
}

function copySummary() {
  const summary = buildEvidencePocSummary({
    capturedAt: capturedAt.value,
    summaryCreatedAt: new Date().toISOString(),
    device: deviceText.value,
    network: networkType.value,
    projectId: Number(projectIdInput.value) || null,
    media: mediaKind.value,
    file: currentFile.value,
    location: {
      status: locationStatus.value,
      accuracyMeters: locationAccuracyMeters.value,
    },
    upload: uploadResult.value,
    uploadState: uploadState.value,
    progress: progress.value,
  })
  uni.setClipboardData({
    data: JSON.stringify(summary, null, 2),
    success: () => uni.showToast({ title: '实测摘要已复制', icon: 'none' }),
  })
}

// #ifdef MP-WEIXIN
const systemInfo = uni.getSystemInfoSync()
const sdkVersion = (systemInfo as { SDKVersion?: string }).SDKVersion || '未知'
deviceText.value = `${systemInfo.model || systemInfo.platform || '未知设备'} · ${systemInfo.system || '未知系统'} · 基础库 ${sdkVersion}`
refreshNetwork()
// #endif
</script>

<template>
  <view class="evidence-poc">
    <!-- #ifdef MP-WEIXIN -->
    <wd-cell-group border custom-class="evidence-poc__cell-group">
      <wd-cell title="设备/基础库" :value="deviceText" />
      <wd-cell title="当前网络" :value="networkText" />
      <wd-cell title="GPS 授权" :value="locationText" />
    </wd-cell-group>

    <view class="evidence-poc__actions evidence-poc__section">
      <wd-button plain block :disabled="busy || uploading" @click="refreshNetwork">
        刷新网络
      </wd-button>
      <wd-button plain block :loading="busyAction === 'location'" :disabled="uploading" @click="handleLocation">
        验证定位授权
      </wd-button>
    </view>

    <view class="evidence-poc__section">
      <wd-input v-model="projectIdInput" type="number" label="项目 ID" placeholder="请输入在监项目正整数 ID" :disabled="uploading" />
    </view>

    <view class="evidence-poc__capture">
      <wd-button type="primary" block :loading="busyAction === 'capture'" :disabled="uploading" @click="handlePhoto">
        强制相机拍摄纸质单据
      </wd-button>
      <view class="evidence-poc__actions">
        <wd-button plain block :disabled="busy || uploading" @click="handleVideo(30)">
          录制 30s 并压缩
        </wd-button>
        <wd-button plain block :disabled="busy || uploading" @click="handleVideo(60)">
          录制 60s 并压缩
        </wd-button>
      </view>
    </view>

    <view v-if="currentFile" class="evidence-poc__preview">
      <image
        v-if="mediaKind === 'photo'"
        :src="currentFile.tempFilePath"
        mode="widthFix"
        class="evidence-poc__media"
        show-menu-by-longpress
      />
      <video
        v-else
        :src="currentFile.tempFilePath"
        class="evidence-poc__media"
        controls
      />
      <view class="evidence-poc__meta">
        最终体积：{{ formatBytes(currentFile.size) }}
      </view>
      <view v-if="currentVideo" class="evidence-poc__meta evidence-poc__meta--spaced">
        原片体积：{{ formatBytes(currentVideo.originalSize) }}；时长：{{ currentVideo.duration }}s
      </view>
      <view v-if="compressionText" class="evidence-poc__meta evidence-poc__meta--spaced">
        {{ compressionText }}
      </view>
      <view v-if="currentVideo?.compressionError" class="evidence-poc__error">
        压缩失败：{{ currentVideo.compressionError }}
      </view>
    </view>

    <view v-if="uploading || progress.total > 0" class="evidence-poc__section">
      <progress :percent="progress.percent" stroke-width="4" active />
      <view class="evidence-poc__progress-text">
        {{ progress.received }}/{{ progress.total }} 片 · {{ progress.percent }}%
      </view>
    </view>

    <view class="evidence-poc__status">
      {{ statusText }}
    </view>
    <view v-if="operationError" class="evidence-poc__error">
      {{ operationError }}
    </view>

    <view class="evidence-poc__actions">
      <wd-button type="success" block :loading="uploading && !cancelRequested" :disabled="!currentFile || busy" @click="handleUpload">
        {{ uploadResult ? '重新上传' : '上传 / 恢复' }}
      </wd-button>
      <wd-button v-if="uploading" type="warning" plain block @click="handleCancel">
        取消并保留会话
      </wd-button>
    </view>

    <view v-if="uploadResult" class="evidence-poc__result">
      <view class="evidence-poc__result-line">
        对象键：{{ uploadResult.remoteKey || '-' }}
      </view>
      <view class="evidence-poc__result-line evidence-poc__result-line--spaced">
        VersionId：{{ uploadResult.remoteVersionId || '-' }}
      </view>
      <view class="evidence-poc__result-line evidence-poc__result-line--spaced">
        Legal Hold：{{ uploadResult.legalHoldStatus || '-' }}
      </view>
    </view>

    <wd-button v-if="currentFile" class="evidence-poc__copy" plain block @click="copySummary">
      复制实测摘要（不含密码、密钥、经纬度和本地路径）
    </wd-button>
    <!-- #endif -->

    <!-- #ifndef MP-WEIXIN -->
    <wd-empty tip="该诊断页仅支持微信小程序物理真机" />
    <!-- #endif -->
  </view>
</template>

<style lang="scss">
.evidence-poc {
  box-sizing: border-box;
  padding: 24rpx 32rpx 64rpx;

  &__cell-group,
  &__section,
  &__preview,
  &__capture {
    margin-bottom: 24rpx;
  }

  &__cell-group {
    overflow: hidden;
    border-radius: 24rpx;
  }

  &__actions {
    display: flex;
    gap: 16rpx;
  }

  &__capture {
    display: flex;
    flex-direction: column;
    gap: 16rpx;
  }

  &__preview,
  &__result {
    padding: 24rpx;
    border: 1rpx solid var(--wot-color-border, #e5e7eb);
    border-radius: 24rpx;
  }

  &__media {
    display: block;
    width: 100%;
    margin-bottom: 20rpx;
    border-radius: 16rpx;
  }

  &__meta,
  &__status {
    font-size: 28rpx;
    line-height: 1.6;
  }

  &__meta--spaced,
  &__progress-text {
    margin-top: 8rpx;
  }

  &__status,
  &__error {
    margin-bottom: 20rpx;
  }

  &__error {
    font-size: 26rpx;
    line-height: 1.5;
    color: var(--wot-color-danger, #f56c6c);
  }

  &__progress-text {
    font-size: 26rpx;
    text-align: center;
  }

  &__result {
    margin-top: 24rpx;
    font-size: 26rpx;
    line-height: 1.6;
  }

  &__result-line {
    word-break: break-all;
  }

  &__result-line--spaced {
    margin-top: 12rpx;
  }

  &__copy {
    margin-top: 24rpx;
  }
}
</style>
