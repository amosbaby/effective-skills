# 附录 D–G（判断方法 / 处理手段 / 已知的坑 / 报告模板）

## 附录 D：未使用原因的判断方法

| 类别 | 判断方法 | 结论 |
|---|---|---|
| 手动型 | frontmatter 有 `disable-model-invocation: true`；或只用 `/` 调用（看 `slash` 统计） | 零调用正常，零常驻成本，不动 |
| 被引用 | grep 全局/项目 CLAUDE.md、hooks、定时任务、其他 skill 是否点名；是否由 SessionStart hook 注入 | 保留 |
| 新装未满周期 | 安装/同步时间晚于统计起点（目录 mtime、plugin 版本记录）；取不到则「未知，不处理」 | 下周期再判 |
| 角色/场景不匹配 | 描述面向别的角色或技术栈；项目里没有对应文件/场景 | 候选：降级或关闭 |
| 触发问题 | 描述缺少用户真实说法（中英文短语）、太泛/太窄；被更高频同类抢路由；**描述被预算截断** | 候选：改 description，或先解决预算 |
| 重复/被替代 | 有同名或功能重叠副本 | 保留一份，其余关闭 |
| 依赖失效 | 依赖的 MCP / CLI / 服务已下线或未连接 | 修依赖或关闭 |
| 真没用 | 以上都不是，且 >90 天零调用 | 候选：关闭或归档 |

## 附录 E：处理手段、键名规则与限制

**Skill**
- `skillOverrides` 四个值：`on` / `name-only`（只留名字，仍可手动调用）/ `user-invocable-only`（对模型隐藏，`/` 菜单仍可用，最贴近「手动型」）/ `off`。
- 推荐：低频但仍想手动用 → `name-only` 或 `user-invocable-only`；确认废弃 → `off`；改描述补真实触发词（针对「触发问题」）；或 `mv` 到 `~/.claude/skills-archive/`。
- 键名：用户/项目级用**裸名**（桌面和 CLI 都实测有效）；claude.ai 同步的用 **`anthropic-skills:名字`**——官方文档未写此键名；实测：**CLI（`claude -p`）里 `off` 生效，桌面会话里无效**（桌面新会话里已设 off 的 `anthropic-skills:incident-management` 等仍在列表；桌面的 `anthropic-skills:*` 来自应用自己的 skills-plugin 目录，且含 `skills/synced/` 下没有的内置项），桌面要关只能去 claude.ai 侧。`enabledPlugins` 停用 `@synced` plugin 同样只影响 CLI（桌面新会话不加载它们（2026-11-30 实测；11-20 前桌面曾调用过 plugin 版，行为可能随版本变化，以当次实测为准））。**以你本机、你实际使用的入口为准验证**；**plugin 内的 skill（`plugin:skill`）不受 `skillOverrides` 控制**（官方文档明确），只能停整个 plugin。
- 同名的 `anthropic-skills:x` 与 `x:x` 可能同时存在（同步副本 + plugin 副本）：前者可用上面的键关；后者要在 claude.ai/组织侧或停 plugin。
- `/skills` 菜单会把改动写到 `.claude/settings.local.json`（项目级），与本流程写的用户级不同。
- **不推荐**（需用户明确要求才做，且不属于附录 C 的可写键）：调高 `skillListingBudgetFraction`（只是让更多描述进上下文，等于加成本）；`syncClaudeAiSkills: false`（会让所有同步 skill 消失，并把已同步的移入 `.trash`）。

**Plugin**
- 推荐：`claude plugin disable <id>`（或 `/plugin`、附录 C 把 `enabledPlugins` 设 false），可逆。
- 捆绑 MCP 的 plugin：停用会连带断开 MCP；仍需要那个 MCP，先 `claude mcp add --scope user …` 单独加好。被组织强制的不能停。
- `claude plugin uninstall` 默认会删除该 plugin 的数据目录，要用就加 `--keep-data`，且别说它「可逆」。

**MCP / claude.ai 连接器**
- 推荐顺序：先关「零调用且功能重复」，再关「零调用」。
- 手段：桌面端 `set_session_connector_enabled`（**同时成为所有新会话的默认值**，单独确认）或 claude.ai 的 Connectors 设置；用户级 MCP 优先「禁用 / 降级到项目级」，不要 `remove`；plugin 自带 MCP 随 plugin 开关。

## 附录 F：已知的坑（来自真实清理）
1. 直接 grep 会话日志里的 `mcp__` 会把「工具清单文本」算成调用，数字虚高几千倍；只能解析真正的 `tool_use` 块。
2. 不同写入方的 transcript 里 `tool_use` 的键顺序不同（有的是 `id,input,name,type`），用正则依赖顺序会静默漏计，**必须 `json.loads` 后读字段**（附录 A 已处理）。曾因此把在用的 MCP 误判成零调用。
3. macOS 多进程脚本必须保留 `if __name__ == '__main__':`。
4. `skillUsage.usageCount` 是累计值，不是周期内次数，甚至可能小于窗口内日志计数（实测某 skill 累计 123、30 天日志 282）；以日志为准。
4b. 第一版扫描脚本用 `TS.search` 取「行内第一个 timestamp」，会误判时间窗，曾把一个其实 30 天未用的 skill 判成「近 3 天用过」；现在改为只读顶层 `timestamp` 字段。结论冲突时用 `json.loads` 重算。
4c. 桌面端与 CLI 的 skill 来源不同（见附录 E），在其中一边验证通过不代表另一边也通过。
5. 对 skill 的「最近几天刚用过」要看日志；曾有一个被判为 36 天未用的 skill 其实 3 天内用过，及时撤回。
6. 桌面端关连接器后，同一会话的工具名单要到当前回合结束才更新。
7. 验证 skill 开关别 grep debug 日志（见第 8 步）。

## 附录 G：报告模板

精简模板（正文以结论为先，总长建议 ≤ 2 屏；细节一律进附录，可另存文件）：

```
## 1. 结论（≤5 行）
常驻总量（估算）｜是否超预算（或「未检出」）｜值得动的项数与可省量｜最大头是什么｜其余是否都在用
## 2. 建议动作（表，≤15 行，按可省量排序；**为空是合法结果**，已被治理过的环境常常如此，写「无」，不要凑数）
# | 做什么(可逆) | 影响入口(CLI/桌面/两者) | 省≈N token(估算/实测) | 备注 / 回滚(批次编号)
## 3. 常驻成本 Top 5（无论是否在用）
对象 | 估算 token | 周期使用 | 为什么动 / 不动
## 4. 不动与待观察（4~5 条要点）
手动型 / 被引用 / 新装 / 组织强制 / 待观察（零调用但无法判定安装时间或统计口径冲突，写明下次复审看什么）
## 5. 冗余与需人工确认（只留真正要人处理的 3~4 条）
## 附录（可另存文件）
完整体检表（skill 数/字符/预算、MCP 工具数、各部分 token、覆盖天数、验证覆盖范围）｜使用情况明细（Skill / MCP / Slash 前列，未映射 UUID 单列）｜自检对账｜环境与 `claude -p` 次数｜术语说明
```
