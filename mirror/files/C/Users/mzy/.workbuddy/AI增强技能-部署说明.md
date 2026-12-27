# 18 个 AI 增强技能 · 已部署

2026-12-15 下载并部署，覆盖四类需求：许愿式 AI、听懂人话、变聪明、用起来不烧心。

## 装在哪

- **SA（SuperAgent）**：`~/.dsh/skills/<name>/`（24 个，原 6 + 新 18），已登记进能力总线 `capabilities.json`（10633 条），`register.py audit` 全绿
- **本助手**：`~/.workbuddy/skills/<name>/`（34 个，原 15 + 新 19），已挂进系统索引

## 四类技能清单

### 一、许愿式 AI（7 个，Parallax 流水线）
入口 `wish`：`许愿 → qstart 对齐 → qgo 放手执行 → bcheck 审查 → gclear 交接 → rcheck 对账 → xwrap 收尾`。

| 技能 | 作用 |
|---|---|
| `wish` | 一句话许愿入口，转发 qstart |
| `qstart` | 需求→调研→一次一问对齐→完整总览 |
| `qgo` | 方案过 bcheck(≥4分)→gclear→自主执行→rcheck→提交 |
| `bcheck` | 执行前独立对抗审查，全新上下文子代理 |
| `rcheck` | 执行后独立对账，逐条核对"已完成" |
| `gclear` | 精炼状态后同窗上下文交接（需 SA 原生 handoff 能力） |
| `xwrap` | 收尾：问题报告+todo+wrapup+scoped 提交 |

### 二、听懂人话（8 个，stop-wishing 反许愿套件）
入口 `stop-wishing`：把模糊需求变成确认卡，先解释再写码、改前备份、最小差异、证据汇报。

| 技能 | 作用 |
|---|---|
| `stop-wishing` | 主技能：澄清、需求卡、备份、最小差异、证据 |
| `stop-wishing-review` | 审查一次改动（Intent + Engineering 六维） |
| `stop-wishing-audit` | 全仓审计（架构/流程/风险，≤20 条发现） |
| `stop-wishing-debt` | 技术债台账 |
| `stop-wishing-spec` | 需求转带验收标准的 spec 卡 |
| `stop-wishing-tickets` | spec 拆票，维护 blocked_by 依赖 DAG |
| `stop-wishing-setup` | 项目协作约定与文档指针初始化 |
| `stop-wishing-report` | 交付结果渲染成结构化报告 |

### 三、变聪明（2 个）
- `wish-to-code`：小白模糊需求→可执行技术指令（技术栈+文件结构+每步 API+边界条件）
- `ambition`：100× 妄想杠杆+词汇升维+探索证伪分离+安全网验真，重塑成高标准任务书

### 四、不烧心（1 个）
- `bushaoxin`：良心掌柜规矩体，四档火候（微火/中火/大火/掌柜附体），吐槽即遥控器（"太烧了"降档、"淡了"升档）

## 怎么用

**SA 里**：直接说触发词（许愿 / stop-wishing / 许愿转技术 / 野心升维 / 不烧心），或用 `sactl`：
```
C:/Users/mzy/.workbuddy/binaries/node/versions/22.23.4-6/node.exe C:/Users/mzy/SuperAgent/sactl-fast.mjs find 许愿
C:/Users/mzy/.workbuddy/binaries/python/versions/3.13.12/python.exe C:/Users/mzy/SuperAgent/sactl.py show wish
```

**本助手里**：触发词直接生效，技能正文按需加载。

## 来源仓库

- `AI4XE/Parallax`（139★）
- `2huy4n/stop-wishing`
- `dx2020z/wish-to-code`
- `another-solution-lab/ambition-prompts`
- `eatmoreduck/bushaoxin`

> 注：github.com 直连被重置，改走 codeload.github.com 下载 zip 成功。gclear 的完整上下文交接依赖 SA 原生 `parallax_handoff` 工具，当前 SA 未装该原生 bundle，其余技能文本可正常加载使用。
