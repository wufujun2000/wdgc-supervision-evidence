<script setup lang="ts">
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { ref } from 'vue'
import { validatePaperDocNo } from '@/adapter'
import { toCnIsoNow } from '@/utils/date'
import { capturePhotoFromCamera } from '@/utils/evidenceCapture'

const props = withDefaults(defineProps<{
  paperDocs: LocalDraftMedia[]
  title?: string
  defaultDocPrefix?: string
  disabled?: boolean
}>(), {
  title: '纸质单据现场翻拍',
  defaultDocPrefix: 'DOC',
  disabled: false,
})

const emit = defineEmits<{
  'update:paperDocs': [value: LocalDraftMedia[]]
}>()

const docNo = ref('')
const capturing = ref(false)

async function handleShootPaper() {
  if (props.disabled || capturing.value)
    return
  const cleanNo = docNo.value.trim()
  const docErr = validatePaperDocNo(cleanNo)
  if (docErr) {
    uni.showToast({ title: docErr, icon: 'none' })
    return
  }
  capturing.value = true
  try {
    const items = await capturePhotoFromCamera(1)
    const next = [...props.paperDocs]
    for (const item of items) {
      const pageIndex = next.filter(d => d.docNo === cleanNo).length + 1
      next.push({
        id: `paper-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        mediaType: 'paper',
        tempFilePath: item.tempFilePath,
        sizeBytes: item.size,
        docNo: cleanNo,
        pageIndex,
        title: `单据 ${cleanNo} 第${pageIndex}页`,
        capturedAtIso: toCnIsoNow(),
      })
    }
    emit('update:paperDocs', next)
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

function removeDoc(id: string) {
  emit('update:paperDocs', props.paperDocs.filter(d => d.id !== id))
}
</script>

<template>
  <view class="paper-box">
    <view class="paper-box__head">
      <text class="paper-box__title">
        {{ props.title }}
      </text>
      <text class="paper-box__rule">
        统一相机翻拍(.JPG)
      </text>
    </view>
    <view class="paper-box__row">
      <view class="paper-input">
        <wd-input v-model="docNo" :placeholder="`单据编号（如 ${props.defaultDocPrefix}-2026-001）`" clearable no-border />
      </view>
      <wd-button type="primary" plain size="small" :loading="capturing" :disabled="props.disabled" @click="handleShootPaper">
        翻拍单据
      </wd-button>
    </view>
    <view v-if="props.paperDocs.length > 0" class="paper-list">
      <view v-for="doc in props.paperDocs" :key="doc.id" class="paper-item">
        <text class="paper-item__name">
          {{ doc.title }}
        </text>
        <text class="paper-item__del" @click="removeDoc(doc.id)">
          移除
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.paper-box {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 14rpx;
  padding: 18rpx;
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
    font-size: 26rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__rule {
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__row {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 12rpx;
  }
}

.paper-input {
  flex: 1;
  background-color: #ffffff;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 6rpx 14rpx;
}

.paper-list {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
}

.paper-item {
  background-color: #ffffff;
  border: 1rpx solid $border-divider;
  border-radius: 10rpx;
  padding: 10rpx 14rpx;
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;

  &__name {
    font-size: 23rpx;
    color: $text-primary;
  }

  &__del {
    font-size: 22rpx;
    color: $status-danger;
  }
}
</style>
