<!-- 平台域「标准节点库」：左 FaSidePanel 基线版本 + 右 FaSearchBar 单行可展开筛选 + FaTableHeader 节点批量定标 -->
<template>
  <div class="fa-full-height node-library-page">
    <FaWorkbench :side-width="340">
      <template #side>
        <FaSidePanel title="基线版本" class="version-side-panel">
          <template #actions>
            <div class="flex items-center gap-1">
              <ElButton
                v-if="checkPerm('module_platform:node_library:create')"
                type="primary"
                size="small"
                plain
                @click="openCreateDraft"
              >
                新建草稿
              </ElButton>
              <ElButton size="small" :loading="versionsLoading" @click="loadVersions">刷新</ElButton>
            </div>
          </template>

          <div v-if="!versions.length && !versionsLoading" class="version-empty">
            <p class="font-medium text-g-700 mb-1">暂无标准节点基线版本</p>
            <p v-if="isDevEnv">
              开发测试环境可执行
              <code>scripts/seed_test_baseline_v09.py --env dev --execute --confirm wdgc_supervision_test</code>
              初始化 <code>v0.9-test-sa</code>；正式生产须按门禁 G-01 录入经负责人签认的正式基线。
            </p>
            <p v-else>
              请按上线门禁 G-01 录入经项目负责人签认的正式基线版本。
            </p>
          </div>

          <div
            v-for="row in versions"
            :key="row.id"
            class="version-row"
            :class="{ 'is-active': currentVersion?.id === row.id }"
            @click="selectVersion(row)"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="version-code truncate">{{ row.version_code }}</span>
              <FaStatusTag
                :type="row.status === 1 ? 'success' : row.status === 0 ? 'warning' : 'info'"
                :label="row.status === 1 ? '已发布' : row.status === 0 ? '草稿' : '已归档'"
              />
            </div>
            <div class="version-name truncate" :title="row.name">{{ row.name }}</div>
            <div class="mt-1.5 flex items-center justify-between gap-2 text-xs">
              <div class="flex items-center gap-1.5 text-g-500">
                <span>{{ row.current_node_count }} 条</span>
                <span>·</span>
                <ElTag v-if="row.unlabeled_count > 0" type="danger" size="small">
                  未标 {{ row.unlabeled_count }}
                </ElTag>
                <ElTag v-else type="success" size="small">全标齐</ElTag>
              </div>
              <div class="flex items-center gap-1" @click.stop>
                <ElButton
                  v-if="row.status === 1 && checkPerm('module_platform:node_library:create')"
                  link
                  type="primary"
                  size="small"
                  @click="openClone(row)"
                >
                  复制草稿
                </ElButton>
                <ElButton
                  v-if="row.status === 0 && checkPerm('module_platform:node_library:publish')"
                  link
                  type="success"
                  size="small"
                  @click="handlePublish(row)"
                >
                  发布
                </ElButton>
              </div>
            </div>
          </div>
        </FaSidePanel>
      </template>

      <div class="fa-card node-main-card">
        <div
          v-if="!currentVersion"
          class="flex-1 flex flex-col items-center justify-center h-full text-gray-400 select-none"
        >
          <p class="text-sm">请从左侧选择一个标准节点基线版本</p>
          <p class="text-xs mt-1 opacity-70">
            DEC-005 §五：后端未标 min_duty_role 拒收（409），支持复制已发布版本为新草稿后批量定标
          </p>
        </div>

        <div v-else class="flex flex-col h-full min-w-0 min-h-0">
          <!-- 标准单行可展开查询栏（对齐 user/role/dict 等页面） -->
          <FaSearchBar
            v-show="showSearchBar"
            v-model="filters"
            :items="nodeSearchItems"
            :span="6"
            :is-expand="false"
            :show-expand="true"
            :show-reset="true"
            :show-search="true"
            :default-expanded="false"
            @search="handleSearchNodes"
            @reset="resetNodeFilters"
          />

          <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
            <FaTableHeader
              v-model:showSearchBar="showSearchBar"
              layout="search,refresh,fullscreen"
              :loading="nodesLoading"
              @refresh="handleSearchNodes"
            >
              <template #left>
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-medium text-sm">{{ currentVersion.version_code }}</span>
                  <FaStatusTag
                    :type="isDraft ? 'warning' : currentVersion.status === 1 ? 'success' : 'info'"
                    :label="isDraft ? '草稿可编辑' : currentVersion.status === 1 ? '已发布只读' : '已归档只读'"
                  />
                  <span class="text-xs text-g-500">筛选 {{ nodes.length }} 条</span>

                  <template v-if="isDraft && checkPerm('module_platform:node_library:update')">
                    <ElDivider direction="vertical" />
                    <span class="text-xs text-g-600">已选 {{ selectedNodeCodes.length }} 项</span>
                    <ElSelect
                      v-model="batchRole"
                      placeholder="目标 min_duty_role"
                      size="small"
                      style="width: 176px"
                    >
                      <ElOption label="SA（监理员起）" value="SA" />
                      <ElOption label="SP（专监起）" value="SP" />
                      <ElOption label="SZ（仅总监）" value="SZ" />
                      <ElOption label="清空为未标注 (NULL)" value="__CLEAR__" />
                    </ElSelect>
                    <ElButton
                      type="primary"
                      size="small"
                      :disabled="selectedNodeCodes.length === 0 || !batchRole"
                      :loading="batchSubmitting"
                      @click="submitBatchDutyRole"
                    >
                      批量设置角色
                    </ElButton>
                  </template>

                  <template
                    v-else-if="
                      currentVersion.status === 1 && checkPerm('module_platform:node_library:create')
                    "
                  >
                    <ElDivider direction="vertical" />
                    <ElButton type="primary" size="small" plain @click="openClone(currentVersion)">
                      复制为新草稿以定标
                    </ElButton>
                  </template>
                </div>
              </template>
            </FaTableHeader>

            <ElTable
              v-loading="nodesLoading"
              :data="nodes"
              border
              height="100%"
              class="mt-3 flex-1"
              row-key="node_code"
              @selection-change="handleSelectionChange"
            >
              <ElTableColumn type="selection" width="48" :selectable="() => isDraft" />
              <ElTableColumn prop="node_code" label="节点编号" width="110" />
              <ElTableColumn prop="category_code" label="危大类" width="84" align="center" />
              <ElTableColumn prop="stage_code" label="阶段" width="80" align="center" />
              <ElTableColumn prop="capture_mode" label="形态" width="76" align="center">
                <template #default="{ row }">
                  <ElTag size="small" :type="row.capture_mode === 'V' ? 'warning' : 'info'">
                    {{ row.capture_mode }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="process_name"
                label="工序 / 节点名称"
                min-width="240"
                show-overflow-tooltip
              />
              <ElTableColumn label="最低履职角色 (min_duty_role)" width="180" align="center">
                <template #default="{ row }">
                  <ElSelect
                    v-if="isDraft && checkPerm('module_platform:node_library:update')"
                    :model-value="row.min_duty_role ?? undefined"
                    placeholder="未标注"
                    clearable
                    size="small"
                    style="width: 136px"
                    @change="(val: unknown) => handleSingleDutyRoleChange(row as StandardNodeItem, val)"
                  >
                    <ElOption label="SA 监理员" value="SA" />
                    <ElOption label="SP 专监" value="SP" />
                    <ElOption label="SZ 总监" value="SZ" />
                  </ElSelect>
                  <template v-else>
                    <ElTag v-if="row.min_duty_role" size="small" type="primary">
                      {{ row.min_duty_role }}
                    </ElTag>
                    <ElTag v-else size="small" type="danger">未标注</ElTag>
                  </template>
                </template>
              </ElTableColumn>
            </ElTable>
          </ElCard>
        </div>
      </div>
    </FaWorkbench>

    <!-- 新建空草稿弹窗 -->
    <FaDialog
      v-model="createVisible"
      title="新建基线草稿版本"
      form-mode="create"
      confirm-text="创建草稿"
      :confirm-loading="createSubmitting"
      size="md"
      @cancel="createVisible = false"
      @confirm="submitCreateDraft"
    >
      <ElForm label-width="100px">
        <ElFormItem label="版本编码" required>
          <ElInput v-model="createForm.version_code" placeholder="如 2026-12-05-v1-draft" maxlength="32" />
        </ElFormItem>
        <ElFormItem label="版本名称" required>
          <ElInput v-model="createForm.name" placeholder="请输入版本名称" maxlength="128" />
        </ElFormItem>
        <ElFormItem label="来源依据">
          <ElInput v-model="createForm.source_basis" placeholder="如 DEC-005" maxlength="255" />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="createForm.remark" type="textarea" :rows="2" placeholder="可空" />
        </ElFormItem>
      </ElForm>
    </FaDialog>

    <!-- 复制已发布版本为新草稿弹窗 -->
    <FaDialog
      v-model="cloneVisible"
      :title="`复制基线为新草稿 · 源版本 ${cloneSource?.version_code ?? ''}`"
      form-mode="create"
      confirm-text="复制为草稿"
      :confirm-loading="cloneSubmitting"
      size="md"
      @cancel="cloneVisible = false"
      @confirm="submitClone"
    >
      <ElForm label-width="100px">
        <ElFormItem label="新版本编码" required>
          <ElInput v-model="cloneForm.version_code" placeholder="如 v1.0-prod-draft" maxlength="32" />
        </ElFormItem>
        <ElFormItem label="新版本名称" required>
          <ElInput v-model="cloneForm.name" placeholder="请输入新草稿名称" maxlength="128" />
        </ElFormItem>
        <ElFormItem label="来源依据">
          <ElInput v-model="cloneForm.source_basis" placeholder="留空沿用源版本" maxlength="255" />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="cloneForm.remark" type="textarea" :rows="2" placeholder="可空" />
        </ElFormItem>
      </ElForm>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import NodeLibraryAPI, {
  type BaselineVersionItem,
  type DutyRoleFilter,
  type DutyRoleValue,
  type StandardNodeItem,
} from "@/api/module_platform/nodeLibrary";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { confirmAction } from "@/hooks/core/useConfirm";
import { checkPerm } from "@/utils/checkPerm";
import { ElMessage } from "element-plus";

defineOptions({
  name: "PlatformNodeLibrary",
  inheritAttrs: false,
});

const CATEGORY_OPTIONS = [
  { value: "01", label: "01 基坑工程" },
  { value: "02", label: "02 模板支撑" },
  { value: "03", label: "03 起重吊装" },
  { value: "04", label: "04 脚手架" },
  { value: "05", label: "05 拆除工程" },
  { value: "06", label: "06 暗挖工程" },
  { value: "07", label: "07 幕墙工程" },
  { value: "08", label: "08 钢结构" },
  { value: "09", label: "09 人工挖孔桩" },
  { value: "10", label: "10 水下作业" },
  { value: "11", label: "11 装配式安装" },
] as const;

const STAGE_OPTIONS = [
  { value: "01", label: "01 施工准备" },
  { value: "02", label: "02 施工过程" },
  { value: "03", label: "03 验收阶段" },
] as const;

const CAPTURE_MODE_OPTIONS = [
  { value: "V", label: "V 音视频+照" },
  { value: "P", label: "P 仅照片" },
] as const;

const DUTY_ROLE_FILTER_OPTIONS = [
  { value: "UNLABELED", label: "未标注 (NULL)" },
  { value: "SA", label: "SA 监理员" },
  { value: "SP", label: "SP 专监" },
  { value: "SZ", label: "SZ 总监" },
] as const;

const showSearchBar = ref(true);
const isDevEnv = computed(() => Boolean(import.meta.env.DEV));
const versions = ref<BaselineVersionItem[]>([]);
const versionsLoading = ref(false);
const currentVersion = ref<BaselineVersionItem | null>(null);
const isDraft = computed(() => currentVersion.value?.status === 0);

const nodes = ref<StandardNodeItem[]>([]);
const nodesLoading = ref(false);
const nodesRequestSeq = ref(0);
const selectedNodeCodes = ref<string[]>([]);
const batchRole = ref<DutyRoleValue | "__CLEAR__" | "">("SA");
const batchSubmitting = ref(false);

const filters = ref<{
  category_code?: string;
  stage_code?: string;
  capture_mode?: "V" | "P";
  min_duty_role?: DutyRoleFilter;
  keyword?: string;
}>({
  category_code: undefined,
  min_duty_role: undefined,
  keyword: undefined,
  stage_code: undefined,
  capture_mode: undefined,
});

// 默认收起时仅展示前 3 个常用项（1 行完结），点「展开」显示阶段与形态
const nodeSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: "危大类",
    key: "category_code",
    type: "select",
    props: { placeholder: "全部(01~11)", options: CATEGORY_OPTIONS, clearable: true },
    span: 6,
  },
  {
    label: "履职角色",
    key: "min_duty_role",
    type: "select",
    props: { placeholder: "全部角色", options: DUTY_ROLE_FILTER_OPTIONS, clearable: true },
    span: 6,
  },
  {
    label: "关键字",
    key: "keyword",
    type: "input",
    props: { placeholder: "编号(A-1-1)或工序名", clearable: true },
    span: 6,
  },
  {
    label: "施工阶段",
    key: "stage_code",
    type: "select",
    props: { placeholder: "全部阶段", options: STAGE_OPTIONS, clearable: true },
    span: 6,
  },
  {
    label: "采集形态",
    key: "capture_mode",
    type: "select",
    props: { placeholder: "全部形态", options: CAPTURE_MODE_OPTIONS, clearable: true },
    span: 6,
  },
]);

async function loadVersions() {
  versionsLoading.value = true;
  try {
    const res = await NodeLibraryAPI.listVersions();
    const list = res.data?.data ?? [];
    versions.value = list;
    if (currentVersion.value) {
      const updated = list.find((item) => item.id === currentVersion.value?.id) ?? null;
      currentVersion.value = updated;
    } else {
      const first = list[0];
      if (first) {
        await selectVersion(first);
      }
    }
  } finally {
    versionsLoading.value = false;
  }
}

async function selectVersion(version: BaselineVersionItem) {
  currentVersion.value = version;
  selectedNodeCodes.value = [];
  await loadNodes(version.id);
}

async function loadNodes(versionId: number) {
  const reqSeq = ++nodesRequestSeq.value;
  nodesLoading.value = true;
  try {
    const res = await NodeLibraryAPI.listNodes(versionId, {
      category_code: filters.value.category_code || undefined,
      stage_code: filters.value.stage_code || undefined,
      capture_mode: filters.value.capture_mode || undefined,
      min_duty_role: filters.value.min_duty_role || undefined,
      keyword: filters.value.keyword?.trim() || undefined,
    });
    if (reqSeq !== nodesRequestSeq.value || currentVersion.value?.id !== versionId) {
      return;
    }
    nodes.value = res.data?.data ?? [];
    selectedNodeCodes.value = [];
  } finally {
    if (reqSeq === nodesRequestSeq.value) {
      nodesLoading.value = false;
    }
  }
}

function handleSearchNodes() {
  if (!currentVersion.value) return;
  void loadNodes(currentVersion.value.id);
}

function resetNodeFilters() {
  filters.value = {
    category_code: undefined,
    min_duty_role: undefined,
    keyword: undefined,
    stage_code: undefined,
    capture_mode: undefined,
  };
  if (currentVersion.value) {
    void loadNodes(currentVersion.value.id);
  }
}

function handleSelectionChange(rows: StandardNodeItem[]) {
  selectedNodeCodes.value = rows.map((r) => r.node_code);
}

async function handleSingleDutyRoleChange(row: StandardNodeItem, val: unknown) {
  if (!currentVersion.value || !isDraft.value) return;
  const nextRole = (val === "SA" || val === "SP" || val === "SZ" ? val : null) as DutyRoleValue | null;
  await NodeLibraryAPI.updateNodeDutyRole(currentVersion.value.id, row.node_code, nextRole);
  row.min_duty_role = nextRole;
  ElMessage.success(`节点 ${row.node_code} 已更新`);
  await loadVersions();
}

async function submitBatchDutyRole() {
  if (!currentVersion.value || !isDraft.value) return;
  if (selectedNodeCodes.value.length === 0 || !batchRole.value) {
    ElMessage.warning("请先勾选节点并选择目标角色");
    return;
  }
  const targetRole: DutyRoleValue | null = batchRole.value === "__CLEAR__" ? null : batchRole.value;
  batchSubmitting.value = true;
  try {
    const versionId = currentVersion.value.id;
    const res = await NodeLibraryAPI.batchUpdateDutyRole(versionId, {
      node_codes: selectedNodeCodes.value,
      min_duty_role: targetRole,
    });
    const updatedCount = res.data?.data?.updated_count ?? selectedNodeCodes.value.length;
    ElMessage.success(`已批量更新 ${updatedCount} 条节点 min_duty_role`);
    await Promise.all([loadVersions(), loadNodes(versionId)]);
  } finally {
    batchSubmitting.value = false;
  }
}

// ─── 新建空草稿 ───
const createVisible = ref(false);
const createSubmitting = ref(false);
const createForm = ref({
  version_code: "",
  name: "",
  source_basis: "",
  remark: "",
});

function openCreateDraft() {
  createForm.value = { version_code: "", name: "", source_basis: "", remark: "" };
  createVisible.value = true;
}

async function submitCreateDraft() {
  const code = createForm.value.version_code.trim();
  const name = createForm.value.name.trim();
  if (!code || !name) {
    ElMessage.warning("请填写版本编码与版本名称");
    return;
  }
  createSubmitting.value = true;
  try {
    const res = await NodeLibraryAPI.createDraftVersion({
      version_code: code,
      name,
      source_basis: createForm.value.source_basis.trim() || undefined,
      remark: createForm.value.remark.trim() || undefined,
    });
    createVisible.value = false;
    ElMessage.success("创建基线草稿成功");
    await loadVersions();
    const created = res.data?.data;
    if (created) {
      await selectVersion(created);
    }
  } finally {
    createSubmitting.value = false;
  }
}

// ─── 复制已发布版本为新草稿 ───
const cloneVisible = ref(false);
const cloneSubmitting = ref(false);
const cloneSource = ref<BaselineVersionItem | null>(null);
const cloneForm = ref({
  version_code: "",
  name: "",
  source_basis: "",
  remark: "",
});

function openClone(source: BaselineVersionItem) {
  cloneSource.value = source;
  cloneForm.value = {
    version_code: `${source.version_code}-draft`.slice(0, 32),
    name: `${source.name}（修订草稿）`.slice(0, 128),
    source_basis: source.source_basis ?? "",
    remark: "",
  };
  cloneVisible.value = true;
}

async function submitClone() {
  if (!cloneSource.value) return;
  const code = cloneForm.value.version_code.trim();
  const name = cloneForm.value.name.trim();
  if (!code || !name) {
    ElMessage.warning("请填写新版本编码与名称");
    return;
  }
  cloneSubmitting.value = true;
  try {
    const res = await NodeLibraryAPI.cloneVersion(cloneSource.value.id, {
      version_code: code,
      name,
      source_basis: cloneForm.value.source_basis.trim() || undefined,
      remark: cloneForm.value.remark.trim() || undefined,
    });
    cloneVisible.value = false;
    ElMessage.success("复制新草稿成功");
    await loadVersions();
    const cloned = res.data?.data;
    if (cloned) {
      await selectVersion(cloned);
    }
  } finally {
    cloneSubmitting.value = false;
  }
}

// ─── 发布版本 ───
async function handlePublish(row: BaselineVersionItem) {
  const hint =
    row.unlabeled_count > 0
      ? `注意：当前仍有 ${row.unlabeled_count} 条节点未标 min_duty_role（未标注节点项目现场将拒收）。确认立即发布 ${row.version_code}？发布后只读冻结。`
      : `确认发布基线版本 ${row.version_code}？发布后节点行只读冻结，后续调整须复制为新草稿。`;
  await confirmAction(hint, "发布标准节点基线");
  const res = await NodeLibraryAPI.publishVersion(row.id);
  ElMessage.success(`基线 ${row.version_code} 已发布`);
  await loadVersions();
  const published = res.data?.data;
  if (published && currentVersion.value?.id === published.id) {
    currentVersion.value = published;
  }
}

onMounted(() => {
  void loadVersions();
});
</script>

<style lang="scss" scoped>
.version-side-panel {
  width: 100%;
  height: 100%;
}

.node-main-card {
  box-sizing: border-box;
  height: 100%;
  padding: 12px 16px;
}

.version-row {
  padding: 10px;
  cursor: pointer;
  border-radius: var(--fa-radius-sm, 8px);
}

.version-row + .version-row {
  margin-top: 4px;
}

.version-row:hover {
  background: var(--el-fill-color-light);
}

.version-row.is-active {
  background: var(--el-color-primary-light-9);
}

.version-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.version-name {
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.version-empty {
  padding: 16px 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
</style>
