<script setup lang="ts">
import type { ConstructionStageCode, NonCatalogSubdirKey, ProjectRoleCode } from '@/constants/enums'
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref, watch } from 'vue'
import CameraWorkbench from '@/components/capture/CameraWorkbench.vue'
import { CONSTRUCTION_STAGE, NON_CATALOG_SUBDIRS } from '@/constants/enums'

const props = defineProps<{
  show: boolean
  projectRole: ProjectRoleCode | null
  submitting: boolean
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'submit': [payload: {
    subdirKey: NonCatalogSubdirKey
    stageCode: ConstructionStageCode
    drafts: LocalDraftMedia[]
    coreRiskBrief: string
    siteLocationDesc: string
    relatedDocNos: string
    supervisionInspectNo: string
    supplementNote: string
  }]
}>()

const subdirKey = ref<NonCatalogSubdirKey>('emergency')
const stageCode = ref<ConstructionStageCode>('02')
const coreRiskBrief = ref('')
const siteLocationDesc = ref('')
const relatedDocNos = ref('')
const supervisionInspectNo = ref('')
const supplementNote = ref('')
const drafts = ref<LocalDraftMedia[]>([])

const availableSubdirs = computed(() =>
  Object.values(NON_CATALOG_SUBDIRS).filter(item =>
    !item.szSpOnly || props.projectRole === 'SZ' || props.projectRole === 'SP',
  ),
)

watch(() => props.show, (open) => {
  if (open) {
    subdirKey.value = 'emergency'
    stageCode.value = '02'
    coreRiskBrief.value = ''
    siteLocationDesc.value = ''
    relatedDocNos.value = ''
    supervisionInspectNo.value = ''
    supplementNote.value = ''
    drafts.value = []
  }
})

function handleSubmit() {
  if (props.submitting)
    return
  if (!coreRiskBrief.value.trim()) {
    uni.showToast({ title: '请填写核心风险简述（B010）', icon: 'none' })
    return
  }
  if (!siteLocationDesc.value.trim()) {
    uni.showToast({ title: '请填写现场部位描述', icon: 'none' })
    return
  }
  if (drafts.value.length === 0) {
    uni.showToast({ title: '请先通过现场相机实拍至少 1 件影像', icon: 'none' })
    return
  }
  uni.showModal({
    title: '确认固化 00 非清单影像',
    content: `场景：${NON_CATALOG_SUBDIRS[subdirKey.value].label}\n阶段：${CONSTRUCTION_STAGE[stageCode.value].label}\n\n提交后即永久存证锁定、不可删除修改，请确认节点与影像无误。`,
    confirmText: '确认固化',
    cancelText: '再检查',
    success: (res) => {
      if (!res.confirm)
        return
      emit('submit', {
        subdirKey: subdirKey.value,
        stageCode: stageCode.value,
        drafts: [...drafts.value],
        coreRiskBrief: coreRiskBrief.value.trim(),
        siteLocationDesc: siteLocationDesc.value.trim(),
        relatedDocNos: relatedDocNos.value.trim(),
        supervisionInspectNo: supervisionInspectNo.value.trim(),
        supplementNote: supplementNote.value.trim(),
      })
    },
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
    <view class="sp-popup">
      <view class="sp-popup__head">
        <text class="sp-popup__title">
          新增 00 非清单专项取证
        </text>
        <text class="sp-popup__sub">
          固定归入 00_非清单影像，不写入整改标识，不计入节点分母
        </text>
      </view>
      <scroll-view scroll-y class="sp-popup__body">
        <view class="field-group">
          <text class="field-label">
            专项场景目录
          </text>
          <view class="chip-row">
            <view
              v-for="item in availableSubdirs"
              :key="item.key"
              class="chip"
              :class="{ 'chip--active': subdirKey === item.key }"
              @click="subdirKey = item.key"
            >
              <text>{{ item.label }}</text>
            </view>
          </view>
        </view>
        <view class="field-group">
          <text class="field-label">
            所属施工阶段（必填 B003）
          </text>
          <view class="chip-row">
            <view
              v-for="stage in Object.values(CONSTRUCTION_STAGE)"
              :key="stage.code"
              class="chip"
              :class="{ 'chip--active': stageCode === stage.code }"
              @click="stageCode = stage.code"
            >
              <text>{{ stage.label }}</text>
            </view>
          </view>
        </view>
        <view class="input-box">
          <text class="field-label">
            核心风险简述（必填 B010）
          </text>
          <wd-input v-model="coreRiskBrief" :maxlength="256" placeholder="简述演练/督查/事故情况" clearable no-border />
        </view>
        <view class="input-box">
          <text class="field-label">
            现场部位描述（必填）
          </text>
          <wd-input v-model="siteLocationDesc" placeholder="如 1#基坑北侧应急集合区" clearable no-border />
        </view>
        <view class="input-box">
          <text class="field-label">
            监管督查编号 / 关联单据号（选填）
          </text>
          <wd-input v-model="supervisionInspectNo" placeholder="督查文号（选填）" clearable no-border />
          <wd-input v-model="relatedDocNos" placeholder="关联单据号，英文逗号分隔（选填）" clearable no-border />
        </view>
        <view class="input-box">
          <text class="field-label">
            补充说明（B104，最多 50 字）
          </text>
          <wd-input v-model="supplementNote" :maxlength="50" placeholder="选填补充" clearable no-border />
        </view>
        <CameraWorkbench v-model:drafts="drafts" capture-mode="V" title="拍摄专项现场影像" :disabled="props.submitting" />
      </scroll-view>
      <wd-button type="primary" block :loading="props.submitting" @click="handleSubmit">
        确认提交并永久固化
      </wd-button>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.sp-popup {
  height: 100%;
  padding: 28rpx 24rpx calc(28rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 14rpx;

  &__head {
    display: flex;
    flex-direction: column;
    gap: 4rpx;
    padding-right: 48rpx;
  }

  &__title {
    font-size: 30rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__sub {
    font-size: 21rpx;
    color: $text-tertiary;
  }

  &__body {
    flex: 1;
    min-height: 0;
  }
}

.field-group {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
  margin-bottom: 14rpx;
}

.field-label {
  font-size: 21rpx;
  color: $text-tertiary;
}

.chip-row {
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  gap: 10rpx;
}

.chip {
  padding: 10rpx 18rpx;
  border-radius: 10rpx;
  border: 1rpx solid $border-card;
  background-color: $bg-subcard;
  font-size: 23rpx;
  color: $text-secondary;

  &--active {
    border-color: $brand-primary;
    background-color: $brand-primary-soft;
    color: $brand-primary;
    font-weight: 600;
  }
}

.input-box {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 10rpx 14rpx;
  margin-bottom: 12rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;
}
</style>
