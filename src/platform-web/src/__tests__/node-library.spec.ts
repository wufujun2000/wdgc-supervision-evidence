import { computed, onMounted, ref } from "vue";
import { flushPromises, shallowMount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { BaselineVersionItem, StandardNodeItem } from "@/api/module_platform/nodeLibrary";

const api = vi.hoisted(() => ({
  listVersions: vi.fn(),
  createDraftVersion: vi.fn(),
  cloneVersion: vi.fn(),
  publishVersion: vi.fn(),
  listNodes: vi.fn(),
  updateNodeDutyRole: vi.fn(),
  batchUpdateDutyRole: vi.fn(),
}));
const confirm = vi.hoisted(() => ({ action: vi.fn() }));
const message = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
}));

vi.mock("@/api/module_platform/nodeLibrary", () => ({ default: api }));
vi.mock("@/components/forms/fa-search-bar/index.vue", () => ({ default: { template: "<div />" } }));
vi.mock("@/components/tables/fa-table-header/index.vue", () => ({
  default: { template: "<div><slot name='left' /><slot /></div>" },
}));
vi.mock("@/hooks/core/useConfirm", () => ({ confirmAction: confirm.action }));
vi.mock("@/utils/checkPerm", () => ({ checkPerm: () => true }));
vi.mock("element-plus", () => ({ ElMessage: message }));

function deferred<T>() {
  return Promise.withResolvers<T>();
}

type ApiResponse<T> = { data: { data: T } };
const response = <T>(data: T): ApiResponse<T> => ({ data: { data } });

const publishedV1: BaselineVersionItem = {
  id: 1,
  version_code: "v0.9-test-sa",
  name: "TEST 临时基线",
  status: 1,
  source_basis: "DEC-005",
  node_count: 2,
  v_count: 1,
  p_count: 1,
  published_time: "2026-12-05T10:00:00Z",
  current_node_count: 2,
  labeled_count: 2,
  unlabeled_count: 0,
};

const clonedDraftV2: BaselineVersionItem = {
  id: 2,
  version_code: "v1.0-prod-draft",
  name: "正式定标草稿",
  status: 0,
  source_basis: "DEC-005",
  node_count: 0,
  v_count: 0,
  p_count: 0,
  published_time: null,
  current_node_count: 2,
  labeled_count: 1,
  unlabeled_count: 1,
};

const sampleNode = (code: string, versionId: number, role: "SA" | "SP" | "SZ" | null): StandardNodeItem => ({
  id: versionId * 100,
  version_id: versionId,
  node_code: code,
  volume: 1,
  seq: 1,
  category_code: "01",
  stage_code: "01",
  capture_mode: "P",
  min_duty_role: role,
  process_name: `工序 ${code}`,
  status: 0,
});

let wrapper: VueWrapper | undefined;

async function mountPage() {
  Object.assign(globalThis, { ref, computed, onMounted });
  const { default: NodeLibraryPage } = await import("@views/module_platform/node_library/index.vue");
  wrapper = shallowMount(NodeLibraryPage, {
    global: {
      stubs: {
        ElAlert: true,
        ElCard: { template: "<div><slot name='header' /><slot /></div>" },
        ElTable: true,
        ElTableColumn: true,
        ElButton: true,
        ElSelect: true,
        ElOption: true,
        ElInput: true,
        ElTag: true,
        ElForm: true,
        ElFormItem: true,
        ElDivider: true,
        FaDialog: true,
        FaSearchBar: true,
        FaSidePanel: { template: "<div><slot name='actions' /><slot /></div>" },
        FaStatusTag: true,
        FaTableHeader: { template: "<div><slot name='left' /><slot /></div>" },
        FaWorkbench: { template: "<div><slot name='side' /><slot /></div>" },
      },
    },
  });
  await flushPromises();
  return wrapper.vm as unknown as {
    versions: BaselineVersionItem[];
    currentVersion: BaselineVersionItem | null;
    isDraft: boolean;
    nodes: StandardNodeItem[];
    selectedNodeCodes: string[];
    batchRole: "SA" | "SP" | "SZ" | "__CLEAR__" | "";
    cloneForm: { version_code: string; name: string; source_basis: string; remark: string };
    selectVersion(v: BaselineVersionItem): Promise<void>;
    openClone(v: BaselineVersionItem): void;
    submitClone(): Promise<void>;
    handleSelectionChange(rows: StandardNodeItem[]): void;
    submitBatchDutyRole(): Promise<void>;
  };
}

describe("platform node library page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
  });

  it("初始化加载版本并选中首个已发布版本（只读）", async () => {
    api.listVersions.mockResolvedValue(response([publishedV1]));
    api.listNodes.mockResolvedValue(response([sampleNode("A-1-1", 1, "SA")]));

    const vm = await mountPage();
    expect(vm.versions).toHaveLength(1);
    expect(vm.currentVersion?.id).toBe(1);
    expect(vm.isDraft).toBe(false);
    expect(vm.nodes.map((n) => n.node_code)).toEqual(["A-1-1"]);
  });

  it("复制已发布版本为新草稿后自动切换至草稿，并支持多选批量修改 min_duty_role", async () => {
    api.listVersions
      .mockResolvedValueOnce(response([publishedV1]))
      .mockResolvedValueOnce(response([clonedDraftV2, publishedV1]))
      .mockResolvedValueOnce(response([{ ...clonedDraftV2, labeled_count: 2, unlabeled_count: 0 }, publishedV1]));
    api.listNodes
      .mockResolvedValueOnce(response([sampleNode("A-1-1", 1, "SA"), sampleNode("A-1-2", 1, "SA")]))
      .mockResolvedValueOnce(response([sampleNode("A-1-1", 2, "SA"), sampleNode("A-1-2", 2, null)]))
      .mockResolvedValueOnce(response([sampleNode("A-1-1", 2, "SP"), sampleNode("A-1-2", 2, "SP")]));
    api.cloneVersion.mockResolvedValue(response(clonedDraftV2));
    api.batchUpdateDutyRole.mockResolvedValue(
      response({
        version_id: 2,
        updated_count: 2,
        min_duty_role: "SP",
        node_codes: ["A-1-1", "A-1-2"],
      })
    );

    const vm = await mountPage();
    vm.openClone(publishedV1);
    vm.cloneForm.version_code = "v1.0-prod-draft";
    vm.cloneForm.name = "正式定标草稿";
    await vm.submitClone();

    expect(api.cloneVersion).toHaveBeenCalledWith(1, {
      version_code: "v1.0-prod-draft",
      name: "正式定标草稿",
      source_basis: "DEC-005",
      remark: undefined,
    });
    expect(vm.currentVersion?.id).toBe(2);
    expect(vm.isDraft).toBe(true);

    vm.handleSelectionChange([sampleNode("A-1-1", 2, "SA"), sampleNode("A-1-2", 2, null)]);
    vm.batchRole = "SP";
    await vm.submitBatchDutyRole();

    expect(api.batchUpdateDutyRole).toHaveBeenCalledWith(2, {
      node_codes: ["A-1-1", "A-1-2"],
      min_duty_role: "SP",
    });
    expect(vm.nodes.every((n) => n.min_duty_role === "SP")).toBe(true);
  });

  it("已发布只读版本直接调用批量提交应被防护拦截且不请求后端", async () => {
    api.listVersions.mockResolvedValue(response([publishedV1]));
    api.listNodes.mockResolvedValue(response([sampleNode("A-1-1", 1, "SA")]));

    const vm = await mountPage();
    expect(vm.isDraft).toBe(false);
    vm.handleSelectionChange([sampleNode("A-1-1", 1, "SA")]);
    vm.batchRole = "SZ";
    await vm.submitBatchDutyRole();

    expect(api.batchUpdateDutyRole).not.toHaveBeenCalled();
  });

  it("快速切换版本时，旧版本慢响应不得覆盖当前版本节点列表", async () => {
    const slowV1 = deferred<ApiResponse<StandardNodeItem[]>>();
    const fastV2 = deferred<ApiResponse<StandardNodeItem[]>>();
    api.listVersions.mockResolvedValue(response([publishedV1, clonedDraftV2]));
    api.listNodes.mockImplementation((vid: number) => (vid === 1 ? slowV1.promise : fastV2.promise));

    const vm = await mountPage();
    const switchToV2 = vm.selectVersion(clonedDraftV2);
    fastV2.resolve(response([sampleNode("A-2-1", 2, "SZ")]));
    await switchToV2;

    slowV1.resolve(response([sampleNode("A-1-1", 1, "SA")]));
    await flushPromises();

    expect(vm.currentVersion?.id).toBe(2);
    expect(vm.nodes.map((n) => n.node_code)).toEqual(["A-2-1"]);
  });

  it("M-03：生产构建版本空态不得暴露测试脚本命令与测试库名", async () => {
    vi.stubEnv("DEV", false);
    try {
      api.listVersions.mockResolvedValue(response([]));
      await mountPage();
      const text = wrapper?.text() ?? "";
      expect(text).toContain("暂无标准节点基线版本");
      expect(text).toContain("G-01");
      expect(text).not.toContain("seed_test_baseline_v09.py");
      expect(text).not.toContain("wdgc_supervision_test");
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("L-01：右侧标题栏对已归档版本（status === 2）应正确显示已归档只读", async () => {
    const archivedV0: BaselineVersionItem = {
      ...publishedV1,
      id: 9,
      version_code: "v0.8-archived",
      status: 2,
    };
    api.listVersions.mockResolvedValue(response([archivedV0]));
    api.listNodes.mockResolvedValue(response([sampleNode("A-1-1", 9, "SA")]));

    await mountPage();
    const labels = wrapper?.findAll("fa-status-tag-stub").map((item) => item.attributes("label")) ?? [];
    expect(labels).toContain("已归档只读");
  });
});
