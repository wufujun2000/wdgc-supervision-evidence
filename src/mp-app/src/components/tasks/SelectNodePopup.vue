<script setup lang="ts">
import type { AdaptedCatalogNode } from '@/adapter'
import { computed, ref, watch } from 'vue'
import { CAPTURE_MODE, getCategoryShort, getStageLabel, PROJECT_ROLE } from '@/constants/enums'

const props = defineProps<{
  show: boolean
  nodes: AdaptedCatalogNode[]
  baselineCode: string
  loading: boolean
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'search': [keyword: string]
  'submit': [payload: { node: AdaptedCatalogNode, sitePart: string, description: string }]
}>()

const keyword = ref('')
const selectedKey = ref('')
const sitePart = ref('')
const description = ref('')

const selectedNode = computed(() => props.nodes.find(n => n.key === selectedKey.value) ?? null)

watch(() => props.show, (open) => {
  if (open) {
    selectedKey.value = ''
    sitePart.value = ''
    description.value = ''
  }
})

function handleSelect(node: AdaptedCatalogNode) {
  if (!node.selectable) {
    const tip = !node.min_duty_role
      ? '该节点尚未标注最低履职角色，暂不可选加。'
      : `该节点要求【${PROJECT_ROLE[node.min_duty_role].short}】及以上或对应危大类专监选加。`
    uni.showToast({ title: tip, icon: 'none' })
    return
  }
  selectedKey.value = node.key
}

function handleSubmit() {
  if (!selectedNode.value) {
    uni.showToast({ title: '请先选择一条标准或扩展节点', icon: 'none' })
    return
  }
  if (!sitePart.value.trim()) {
    uni.showToast({ title: '请填写工点/部位名称（如 1#基坑东侧）', icon: 'none' })
    return
  }
  emit('submit', {
    node: selectedNode.value,
    sitePart: sitePart.value.trim(),
    description: description.value.trim(),
  })
}
</script>

<template>
  <wd-popup
    :model-value="props.show"
    position="bottom"
    round
    closable
    custom-style="height: 82vh; display: flex; flex-direction: column;"
    @close="emit('update:show', false)"
  >
    <view class="select-popup">
      <view class="select-popup__head">
        <text class="select-popup__title">
          按工点部位选加节点
        </text>
        <text class="select-popup__sub">
          锁定基线 {{ props.baselineCode || '-' }}（含本企启用扩展）
        </text>
      </view>

      <wd-search
        v-model="keyword"
        placeholder="输入节点编码或工序关键词"
        hide-cancel
        @search="emit('search', keyword)"
        @clear="emit('search', '')"
      />

      <scroll-view scroll-y class="select-popup__list">
        <view v-if="props.loading" class="select-popup__hint">
          加载节点目录中...
        </view>
        <view v-else-if="props.nodes.length === 0" class="select-popup__hint">
          未匹配到节点条目
        </view>
        <view
          v-for="node in props.nodes"
          v-else
          :key="node.key"
          class="catalog-item"
          :class="{
            'catalog-item--active': selectedKey === node.key,
            'catalog-item--disabled': !node.selectable,
          }"
          @click="handleSelect(node)"
        >
          <view class="catalog-item__top">
            <text class="catalog-code">
              {{ node.node_code }}
            </text>
            <wd-tag :type="node.node_source === 'tenant_ext' ? 'warning' : 'primary'" size="small">
              {{ node.node_source === 'tenant_ext' ? '企业扩展' : '标准基线' }}
            </wd-tag>
            <wd-tag type="default" size="small">
              {{ CAPTURE_MODE[node.capture_mode].short }}
            </wd-tag>
            <text class="catalog-role">
              {{ node.min_duty_role ? `门槛:${PROJECT_ROLE[node.min_duty_role].short}` : '未定标' }}
            </text>
          </view>
          <text class="catalog-name">
            {{ node.process_name }}
          </text>
          <text class="catalog-meta">
            {{ getCategoryShort(node.category_code) }} · {{ getStageLabel(node.stage_code) }}
          </text>
        </view>
      </scroll-view>

      <view class="select-popup__foot">
        <view class="form-line">
          <wd-input v-model="sitePart" placeholder="必填：工点/部位（如 1#基坑东侧）" clearable no-border />
        </view>
        <view class="form-line">
          <wd-input v-model="description" placeholder="选填：备注说明" clearable no-border />
        </view>
        <wd-button type="primary" block :disabled="!selectedNode" @click="handleSubmit">
          确认选加到本项目
        </wd-button>
      </view>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.select-popup {
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: 28rpx 24rpx calc(28rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  gap: 14rpx;

  &__head {
    display: flex;
    flex-direction: column;
    gap: 4rpx;
    padding-right: 48rpx;
  }

  &__title {
    font-size: 31rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__sub {
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__list {
    flex: 1;
    min-height: 0;
  }

  &__hint {
    text-align: center;
    padding: 40rpx 0;
    font-size: 24rpx;
    color: $text-tertiary;
  }

  &__foot {
    border-top: 1rpx solid $border-divider;
    padding-top: 14rpx;
    display: flex;
    flex-direction: column;
    gap: 10rpx;
  }
}

.catalog-item {
  border: 1rpx solid $border-card;
  border-radius: 12rpx;
  padding: 16rpx 18rpx;
  margin-bottom: 12rpx;
  background-color: $bg-card;
  display: flex;
  flex-direction: column;
  gap: 6rpx;

  &--active {
    border-color: $brand-primary;
    background-color: $brand-primary-soft;
  }

  &--disabled {
    opacity: 0.6;
  }

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 8rpx;
  }
}

.catalog-code {
  font-family: monospace;
  font-size: 22rpx;
  font-weight: 600;
  color: $text-primary;
}

.catalog-role {
  margin-left: auto;
  font-size: 20rpx;
  color: $text-secondary;
}

.catalog-name {
  font-size: 26rpx;
  font-weight: 600;
  color: $text-primary;
}

.catalog-meta {
  font-size: 21rpx;
  color: $text-tertiary;
}

.form-line {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 10rpx 16rpx;
}
</style>
