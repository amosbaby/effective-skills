---
name: req-index
description: 把 PRD / Figma / 设计稿 / 测试用例 / 需求单拆解成带稳定 ID 的原子需求清单（REQUIREMENTS.md + .trace/index.yaml），并单独产出「待澄清」与「我做的假设」两份清单交给人拍板。Use this skill BEFORE writing any implementation code whenever the user hands over a PRD, 需求文档, 产品文档, Figma 链接/设计稿, 测试用例, Jira/Linear/Asana 工单, or says things like 帮我实现这个需求 / 按这个文档开发 / 分析一下这个 PRD / implement this spec / build this feature from the design — even if they only paste a link and say "做一下". Also use when an existing feature has no requirement index and the user is about to extend it. Do not skip this and go straight to coding — the ID scheme produced here is what every later lookup, trace file, commit trailer and code review depends on.
---

# req-index：需求原子化与索引前置

## 为什么存在

AI 接手打字之后，程序员对系统的理解不再是敲代码的副产品。如果开工时没有把需求拆成可寻址的单元，后期"这个业务逻辑在哪、为什么这么写"只能靠考古。这个 skill 的产出物是整条链路的地址簿：后续的 `@impl` 锚点、`.trace/` 文件、commit trailer、测试命名、code review 分级，全部引用这里生成的 ID。

同等重要的是另一件事：**把人的注意力从 diff 拉到决策上**。需求层是边界、粒度、优先级最看得清的地方。在这一层拍板一次，胜过在代码里补救十次。

## 工作流

### 1. 读全部输入源，不要只读 PRD

按需要取用：

- 文档 / PRD：直接读；Notion 用 `notion-fetch`，Confluence 用 Atlassian MCP。
- Figma：用 `get_design_context` / `get_metadata` 拿结构，记录 **node id**，它是后面唯一稳定的引用。不要用"第二个弹窗"这种描述。
- 测试用例：这是最接近验收标准的东西，优先级高于 PRD 的散文描述。冲突时以测试用例为准，并把冲突记入「待澄清」。
- 现有代码：如果是在已有功能上迭代，先 `grep -rn "@impl"` 和看 `.trace/`，复用已有 ID，不要重复造。

### 2. 拆成原子需求

原子性判据（三条都要满足）：

- 描述的是**一个可观察的行为**，而不是一个模块或一个页面。
- 能被**一条验收断言**判定通过/失败。
- 拆开后不会出现"必须和另一条一起上线才有意义"的情况；如果会，那就是一条。

粒度自检：一条需求对应的实现通常落在 1 个 PR 内。如果你写出 "REQ-0007 实现订单模块"，那不是需求，是章节标题——继续拆。

反过来也别过拆：`按钮改成蓝色` 和 `按钮文案改成"取消订单"` 是同一条 UI 调整，不值得两个 ID。

### 3. 分配 ID

- 格式 `REQ-<4位数字>`，全仓库单调递增，**永不复用、永不重编号**。
- 下一个可用号 = `.trace/index.yaml` 里最大号 + 1。仓库里没有 `.trace/` 就从 `REQ-0001` 开始并创建它。
- 需求作废时状态改成 `dropped`，号码留在原地当墓碑。改需求内容时保留 ID 并在 `history` 里追加一行——ID 的价值全在于稳定。

### 4. 定风险档位

档位决定后面 review 时人要逐行读还是扫一眼。不分档的真实后果是每个 PR 都读不动，于是每个 PR 都不读。

| 档 | 含义 | 后续 review 强度 |
|---|---|---|
| T0 | 纯机械：文案、样式、配置、纯展示 | 扫一眼 |
| T1 | 常规业务逻辑，错了可回滚 | 读决策清单 + 测试 |
| T2 | 触及金额/计费、权限与鉴权、数据迁移、对外 API 契约、PII、幂等与并发 | 逐行读，且必须人工确认 |

**任何涉及钱、权限、数据不可逆变更的一律 T2**，不要因为改动看起来小就降档。

### 5. 产出三份东西

`REQUIREMENTS.md`（给人读）+ `.trace/index.yaml`（给工具和后续 agent 读）+ 对话里直接呈现的「待澄清 / 假设」。

**待澄清和假设是这个 skill 最重要的输出**，不是附录。Bug 几乎全部长在这两份清单里，而它们比 diff 小两个数量级。清单为空通常说明没认真找，而不是 PRD 写得完美——PRD 从不覆盖并发、幂等、失败回滚、权限边界、空态、超长输入、时区。挨个对照着找一遍。

### 6. 停下来等确认

拆完之后**不要直接开始写代码**。把清单和待澄清项交给人，明确问：ID 划分合理吗、优先级怎么排、这几个假设哪个不对。人确认后才进入实现（交给 `impl-trace`）。

例外：人明确说了"直接做"或者需求只有一条 T0，可以边做边把清单落盘。

## 输出模板

### REQUIREMENTS.md

```markdown
# <特性名> 需求索引

来源：<PRD 链接> / <Figma 文件 + node ids> / <测试用例来源>
生成时间：<date>

## 需求清单

| ID | 一句话行为 | 档位 | 来源 | 状态 |
|---|---|---|---|---|
| REQ-0012 | 订单取消时按原路退回已扣库存 | T2 | PRD §3.2 | todo |
| REQ-0013 | 取消后订单列表状态实时更新为「已取消」 | T1 | Figma 12:340 | todo |

## 详情

### REQ-0012 订单取消时按原路退回已扣库存
- **档位**：T2（涉及库存数据，且需要幂等）
- **来源**：PRD §3.2；测试用例 TC-088
- **验收**：取消一个已扣减 3 件库存的订单后，SKU 可用库存增加 3；重复调用取消接口库存不再变化
- **不包含**：不处理已发货订单的退货入库（另见 REQ-0019）
```

`不包含` 这一栏值得认真写。范围外的东西写清楚，比范围内的描述更能防止 AI 顺手多做。

### .trace/index.yaml

```yaml
version: 1
next_id: 14
requirements:
  - id: REQ-0012
    title: 订单取消时按原路退回已扣库存
    tier: T2
    status: todo          # todo | in_progress | done | dropped
    source:
      doc: "PRD §3.2"
      figma: null
      tests: [TC-088]
    acceptance: "取消后 SKU 可用库存 +3；重复取消幂等"
    excludes: ["已发货订单退货入库 -> REQ-0019"]
    history:
      - date: 2026-08-03
        note: created
```

### 待澄清 / 假设（写在对话里，同时落到 REQUIREMENTS.md 末尾）

```markdown
## 待澄清（需要你拍板）
1. REQ-0012：订单部分发货时取消，库存回滚整单还是仅未发货部分？PRD 未提及。
2. REQ-0013：列表实时更新是轮询还是推送？Figma 看不出来，影响后端是否要加事件。

## 我做的假设（错了请纠正）
1. 假设取消接口由前端直接调用，无需审批流。若需审批，REQ-0012 的时序完全不同。
   影响面：REQ-0012、REQ-0013 全部要重做。
2. 假设库存以 SKU 为粒度，不区分仓库。若多仓，回滚需要知道原始扣减仓库。
   影响面：REQ-0012 的数据模型。
```

每条假设都要带**影响面**。人凭影响面决定要不要花时间管它。

## 反模式

- 把 PRD 章节标题当需求条目——那是目录不是需求。
- ID 里编入模块名或日期（`REQ-ORDER-0012`、`REQ-20260803-1`）。模块会重构，日期会误导，纯序号最耐久。
- 待澄清清单只列一两条应付。找不到歧义等于没找。
- 拆完顺手就开始写代码，人还没看过清单。
- 需求描述里写实现方式（"用 Redis 缓存库存"）。需求写行为，实现选择留给 `impl-trace` 的决策清单，那样人才能看见你是在多个方案里选的。
