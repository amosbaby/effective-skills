---
name: impl-trace
description: 实现需求时在代码里埋 `@impl REQ-xxxx` 锚点、写 `.trace/REQ-xxxx.yaml`，交付时产出「决策与假设清单」+「三分钟导览」+ 分级 review 指引，让人不读 diff 也能判断风险；反向也用于定位——被问到某个业务逻辑在哪、为什么这么写、线上报错从哪查时，按 .trace → @impl → 测试名 → 代码的顺序检索而不是盲搜。Use this skill whenever implementing a requirement that has a REQ id, writing a PR/commit for business-logic changes, or when the user asks 这个逻辑在哪 / 为什么这么写 / 这块是怎么实现的 / where is X implemented / why was this done this way / 帮我定位这个 bug. Also use when finishing an AI-generated feature and the user needs to review it — the decision list this produces is what they should read instead of the diff.
---

# impl-trace：实现留痕、交付留图、出事留路

## 为什么存在

代码能回答"做了什么"，永远回答不了"为什么这么做、当时假设了什么、还有哪些方案被放弃了"。AI 生成速度上去之后，这部分信息的丢失速度也同步上去了。

这个 skill 做三件事：
1. **让位置可推导**——不用搜就知道去哪找。
2. **让意图可回溯**——三个月后还能知道为什么。
3. **让评审可分级**——人的注意力花在会出错的地方，而不是均匀摊在 diff 上。

前置：需求应该已经有 `REQ-xxxx` ID（见 `req-index`）。没有 ID 就先补一个，不要在无索引状态下实现。

## A. 实现阶段

### 1. 埋 @impl 锚点

在**业务规则真正落地的那一行附近**写注释：

```go
// @impl REQ-0012 取消订单时回滚库存，幂等靠 cancel_token 去重
func (s *OrderService) rollbackInventory(ctx context.Context, o *Order) error {
```

```tsx
// @impl REQ-0013 取消后列表状态实时更新
const { data } = useOrderList({ subscribe: true })
```

要点：

- **只标决策点和规则点，不标管道代码。** 每个文件都有锚点等于没有锚点。一条需求通常 1–3 个锚点：主规则、关键分支、副作用边界。
- 注释里带**一句为什么**，不要只有 ID。ID 告诉你去哪，那句话省掉一次通读。
- 重构时锚点跟着逻辑走。如果规则被拆成两处，锚点也变两处，并更新 trace 文件。
- 一处代码同时实现多条需求就写多个：`// @impl REQ-0012 REQ-0019`。

这个约定的全部价值在于：**「这个逻辑在哪」退化成一次 grep**。比任何文档都便宜，也不会腐烂。

### 2. 测试名带业务语言 + ID

```ts
describe('REQ-0012 订单取消库存回滚', () => {
  it('取消未发货订单后可用库存增加对应数量', ...)
  it('重复调用取消接口库存不再变化', ...)
})
```

好处不是验证——是线上出问题时，你从"哪条业务规则被破坏"直接跳到文件，而不是从症状猜代码。测试成了可执行的规格加定位器。

### 3. commit trailer

```
feat(order): 取消订单回滚库存

Req: REQ-0012
Session: <会话链接或 id>
```

`git blame` → commit → 需求 → 当时的 AI 会话，这条链是唯一能还原意图的东西。

### 4. 分层可预测性

找逻辑难的一大根因是 AI 爱把东西放哪就放哪。实现前先确认仓库既有的分层约定（仓库自己的前端/编码规范文档或 skill 就以它为准），把新代码放进**能被推导出来的位置**：业务规则进 domain / rules 层，副作用进 adapter 层，不要图省事塞进就近的 controller。

位置可推导优于位置可搜索，差一个数量级。

### 5. 可观测性也带 ID

span 名和结构化日志用**业务步骤命名**而非技术命名，并带上需求 ID：

```go
span := tracer.Start(ctx, "order.cancel.rollback_inventory")
log.Info("inventory rolled back", "req", "REQ-0012", "order_id", o.ID, "delta", n)
```

线上报错时 trace 直接告诉你代码路径，跳过"猜在哪"这一步。T2 需求必须做这一条。

## B. 交付阶段

每条需求实现完，产出 `.trace/REQ-xxxx.yaml`，并在 PR / 对话里给出决策清单和导览。

### .trace/REQ-0012.yaml

```yaml
req: REQ-0012
title: 订单取消时按原路退回已扣库存
tier: T2
status: done

# 位置地图
entry_points:
  - api/handler/order_cancel.go:34   # HTTP 入口
rule_sites:
  - domain/order/cancel.go:88        # @impl 主规则
  - domain/inventory/rollback.go:22  # @impl 幂等去重
side_effects:
  - adapter/spanner/inventory_repo.go  # 库存写入
tests:
  - domain/order/cancel_test.go       # REQ-0012 用例
migrations: []

# 意图记录
decisions:
  - chose: 用 cancel_token 做幂等键
    rejected: [基于 order.status 状态机判重]
    why: 状态机在并发取消下有 ABA 问题，token 天然唯一
    reversible: yes（换键需要一次数据回填）
  - chose: 库存回滚与订单状态更新放同一事务
    rejected: [异步事件补偿]
    why: PRD 要求列表立即一致，异步会出现中间态
    reversible: no（拆开需要引入补偿链路）

assumptions:
  - assumed: 库存以 SKU 为粒度，不区分仓库
    if_wrong: 需要记录原始扣减仓库，rollback.go 数据模型要改
    blast_radius: REQ-0012 全部实现

uncertain:
  - 部分发货订单取消时只回滚未发货部分——PRD 未明确，按此实现，请确认

# 三分钟导览（写给三个月后的你）
tour: |
  入口在 api/handler/order_cancel.go:34，校验后进 domain/order/cancel.go。
  关键判断点有两个：cancel.go:88 判断订单是否可取消（已发货直接拒绝），
  rollback.go:22 用 cancel_token 去重防止并发重复回滚。
  库存实际写入在 spanner/inventory_repo.go，同事务提交。
  如果线上出现库存回滚重复/丢失：先看 span order.cancel.rollback_inventory
  的 cancel_token 是否重复，再看 rollback.go:22 的去重分支。
```

### PR / 交付说明模板

```markdown
## REQ-0012 订单取消回滚库存 [T2]

### 你需要读的（约 2 分钟）
**做了哪些选择**
- 幂等键用 cancel_token，而不是订单状态机 —— 状态机在并发下有 ABA 问题
- 库存回滚与状态更新同事务，而不是异步补偿 —— PRD 要求立即一致

**我做的假设（错了请说）**
- 库存不区分仓库。若多仓，数据模型要改，影响本需求全部实现

**需要你拍板**
- 部分发货订单取消，只回滚未发货部分，PRD 未明确

### review 指引
- 逐行看：`domain/inventory/rollback.go`（幂等逻辑，T2 核心）
- 扫一眼：handler 层参数校验、测试文件
- 不用看：`*_gen.go`（代码生成）

### 位置地图
详见 `.trace/REQ-0012.yaml`
```

顺序是刻意的：**决策和假设放最前，diff 放最后。** 人的第一分钟应该花在假设清单上，因为 bug 长在那里。

## C. 定位模式（被问"这在哪 / 为什么"时）

不要一上来 grep 业务关键词全仓乱翻。按顺序：

1. **`.trace/index.yaml`** —— 从业务描述找到 REQ ID。
2. **`.trace/REQ-xxxx.yaml`** —— 直接给出 entry_points / rule_sites / tour。多数问题到这里就答完了，包括"为什么这么写"（看 decisions）。
3. **`grep -rn "@impl REQ-xxxx"`** —— trace 文件过期时，锚点是活的事实。
4. **测试名** —— `grep -rn "REQ-xxxx" --include="*_test.*"`，从断言反推行为。
5. **可观测性** —— 有线上 trace / 日志就从 span 名和 req 字段反查代码路径。
6. **最后才读代码**。

如果 1–2 步找不到（老代码没索引），如实说明并**顺手补一份 trace 文件**，这样下次就有了。逐步给存量代码上索引比一次性补全现实得多。

排查线上 bug 时同理：把症状 + trace 索引一起给出，让检索从需求索引出发，而不是盲搜。

## 反模式

- 每个文件顶部都写 `@impl`。锚点密度过高等于噪音，只标规则点。
- trace 文件写成 diff 的复述。它记的是**代码里读不出来的东西**：被放弃的方案、假设、不确定项。代码能表达的不要重复。
- `decisions` 只写选了什么，不写放弃了什么。被放弃的方案才是这份记录的价值所在。
- 假设清单写"无"。PRD 从不覆盖并发、幂等、失败回滚、权限边界、空态、时区——一定有假设，只是没写下来。
- 一个 PR 打包多条需求。理解的丢失是批量大小的函数，一需求一 PR。
- 重构时把 `@impl` 注释删掉或留在原地。锚点必须跟着逻辑走，否则索引失真比没索引更糟。
