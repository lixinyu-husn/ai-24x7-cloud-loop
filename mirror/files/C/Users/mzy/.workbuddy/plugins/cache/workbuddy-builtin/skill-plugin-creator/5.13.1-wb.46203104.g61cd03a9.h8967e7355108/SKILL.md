---
name: plugin-creator
description: |
  创建和维护 WorkBuddy 插件。插件是可安装、可分享的能力包，由技能（Skill）、连接器（MCP 服务）和命令行工具（CLI）组合而成。当用户想创建新插件、把已有的技能或 MCP 服务打包成插件、或修改自己创建的插件时使用。
  触发词：创建插件、做一个插件、生成插件、把技能打包成插件、把 MCP 做成插件、修改插件、编辑插件、create plugin、build a plugin、edit plugin。
description_en: |
  Create and maintain WorkBuddy plugins. A plugin is an installable, shareable capability pack that combines Skills, connectors (MCP services) and command-line tools (CLI). Use it when the user wants to create a new plugin, package existing Skills or MCP services into a plugin, or edit a plugin they created.
  Trigger phrases: create plugin, build a plugin, make a plugin, generate a plugin, package a skill as a plugin, turn an MCP into a plugin, edit plugin, modify plugin.
license: Internal
allowed-tools:
disable: false
---

# Plugin Creator

按 Agent Plugins 1.0.0 标准 + WorkBuddy `ai.workbuddy` 扩展（`ai-workbuddy.schema.json`）创建和维护用户本地的插件。

> 开始前完整阅读本文件。按顺序执行各步骤，只有确有理由不适用时才跳过。

## 基本概念

| 概念 | 说明 |
|---|---|
| 插件 | 可安装、可分享的能力包，是分发与安装的单位 |
| 技能 | `skills/<技能名>/SKILL.md`，教助手完成某类任务的说明，可附带脚本和参考资料 |
| 连接器 | **连接器 = MCP 服务**。运行配置写在 `mcp.json`，展示与授权信息写在 `plugin.json` 的 `connectors[]` |
| 命令行工具 | `ai.workbuddy/cli.json`，插件携带的本地可执行程序，声明安装、登录和状态检查方式。它不是连接器 |

一个插件可以有 0..n 个技能、0..n 个连接器、0..1 个命令行工具，至少要有一个组件。只有一个技能且不需要分享时，建议用户直接创建技能，除非用户明确要插件。

### 包结构

```
<plugin-name>/
├── .codebuddy-plugin/plugin.json   必需，插件清单
├── mcp.json                        有连接器时，连接器运行配置
├── skills/<技能名>/SKILL.md         有技能时
├── ai.workbuddy/
│   ├── cli.json                    有命令行工具时
│   ├── token-schema.json           有 token 授权的连接器时
│   └── assets/icon.svg             图标（也可用 icon.png），创建时必须提供
└── README.md                       建议
```

- 只有 `plugin.json` 放在 `.codebuddy-plugin/` 里，其他组件都在插件根目录。
- `plugin.json` 和 `mcp.json` 都必须带 `$schema`，字段严格按标准，多余字段会被忽略或导致连接器被丢弃。
- 平台专有配置只放在 `extensions["ai.workbuddy"]` 和 `ai.workbuddy/` 目录。
- 连接器配置文件是 `mcp.json`（没有前导点）。
- 包内路径必须是相对路径，不得指向插件目录之外。

## 插件目录（固定）

```
$WORKBUDDY_CONFIG_DIR/plugins/marketplaces/workbuddy-plugins-local/<plugin-name>/
```

未设置 `WORKBUDDY_CONFIG_DIR` 时根目录为 `~/.workbuddy`。不要在其他位置创建插件：目录之外的插件不会被注册。用户要求其他路径时，说明原因并继续使用插件目录。下方脚本会自动定位该目录，`--path` 仅用于测试。

## 创建流程

### 第 1 步：弄清需求

只问还不清楚的部分，先问最重要的，每条消息保持简短。用户已经给出的信息（提示词或附件里）直接提取后确认，不要重复提问。

继续之前必须明确：

1. **用途**：插件解决什么问题，给谁用。
2. **使用示例**：用户实际会怎么说、怎么用，两三个即可。
3. **组件**：根据示例推出需要哪些技能、连接器、命令行工具，列出来让用户确认。
4. **每个连接器**：
   - 远程服务（HTTPS 服务地址）还是本地进程（`stdio`：一个可执行文件名如 `npx`，加参数列表）。
   - 是否需要授权，按下表选授权方式。
   - 远程服务用 API Key 时：密钥放在哪个请求头、前面要不要加前缀。以服务方文档为准，常见的有 `Authorization: Bearer <key>` 和 `X-API-Key: <key>`。不确定就问用户，**不要默认套 `Bearer`**。
   - 授权主体 `provider`：同一服务在多个插件里用同一个值，用户只需授权一次。
5. **命令行工具**：安装命令、登录命令、如何检查已登录。
6. **名称与简介**：插件的中文名、英文名和一句话简介（中英文各一份），它们是插件市场和「我的」里展示的内容。用户没给就根据用途拟一组候选，**和上面的组件清单一起让用户确认**，不要直接用目录名充当展示名。
7. **图标**：问用户是否有图标文件（svg 或 png）。有就用用户的；没有就在第 3 步生成一个，并告知用户可以替换。

授权方式 `auth.type`：

| 取值 | 票据保存 | 适用场景 |
|---|---|---|
| 不声明 `auth` | — | 服务无需授权 |
| `token` | 本机加密存储 | 用户手动填写密钥（API Key）。本地进程用 `env` 传入，远程服务放进请求头。**本地创建插件时的首选** |
| `server-side` | 云端 | 云端托管授权（如 OAuth），请求由用户本机直接发出 |

`server-side` 需要先在开放平台为该连接器录入云端授权配置，只在包内声明是连不上的。用户选择它时必须告知这一点。`gateway` 已废弃，不要使用。

### 第 2 步：生成骨架

```bash
python3 scripts/init_plugin.py <plugin-name> \
  [--with-skill <技能名>]... \
  [--with-connector <服务名> [--connector-type remote|local] [--auth token|server-side|none]
                              [--header <请求头>] [--prefix <前缀>]]... \
  [--with-cli]
```

- `--connector-type`、`--auth`、`--header`、`--prefix` 作用于紧邻在前的 `--with-connector`，缺省为 `remote`、`none`。
- `--header` / `--prefix` 只用于“远程 + `--auth token`”，缺省 `Authorization` 和 `"Bearer "`。不要前缀时传 `--prefix ""`，例如 `--header X-API-Key --prefix ""`。
- 插件名和服务名会规范为 kebab-case（`My Plugin` → `my-plugin`）。服务名会出现在工具名前缀中。
- `--connector-type local` 生成 `stdio` 服务。客户端不提供托管运行时，`npx` / `uvx` 依赖用户本机已装的 Node / Python，交付时要告知用户。
- 有 `--with-cli` 时生成 `ai.workbuddy/cli.json`，客户端按固定路径发现它，清单里不声明。
- 生成的文件含 `[TODO: ...]` 占位，第 3 步必须全部替换。
- 插件目录已存在时脚本会停止；修改已有插件见“修改已有插件”。

### 第 3 步：填写内容

替换所有 `[TODO: ...]`。清单字段见 `references/plugin-json-spec.md`，各组件写法见 `references/components.md`。

关键规则：

- `plugin.json` 的 `name` 必须等于插件目录名，创建后不得修改。插件展示名写在 `extensions["ai.workbuddy"].display.displayName`（`{ zh, en }`），不要在顶层加 `displayName`。
- 展示名和简介用第 1 步用户确认的值，写满 `display.displayName` 和 `display.description` 的 `zh` 与 `en`，不要留 `[TODO]`，也不要拿插件目录名当展示名。
- 图标放在 `ai.workbuddy/assets/icon.svg`（或 `icon.png`）：用户给了文件就原样复制；没给就生成一个简洁的 SVG（正方形 `viewBox`，不依赖外部资源和字体，不含脚本，一两种主色，图形体现插件用途），并在第 6 步告知用户。校验时缺图标只是警告，但不要因此跳过。
- `extensions["ai.workbuddy"]` 每一层都不允许写表外字段，字段表见 `references/plugin-json-spec.md`。常见错误：加 `cli`、`examples`、`auth.timing`、`setup` 里写 `runtime`。
- 每个 `mcp.json` 服务都要在 `connectors[]` 里有同名条目，否则不会加载。
- `mcp.json` 的 stdio 服务只写 `type`、`command`、`args`、`env`、`cwd`；远程服务只写 `type`、`url`、`headers`。
- `connectors[].id` 一经确定不要修改，它关联用户的授权。
- 技能的 `description` 写清楚什么时候用，包含典型的用户说法；正文写明依赖哪个连接器，并要求收到“需要授权”时停止重试、告知用户。
- **包内不得出现任何密钥、令牌、证书**，包括 `headers`、`env`、技能正文。token 授权：
  - 本地进程：`mcp.json` 的 `env` 里只写空占位，由用户填写的值覆盖。
  - 远程服务：在 `setup.mcpServers.<服务名>.auth.headers` 里声明“请求头 ← 表单字段 + 前缀”，`mcp.json` 的 `headers` 里不要再写同名头。
- 远程连接器使用 HTTPS。
- 不要编造 npm 包名、服务地址或命令。用户没有提供且无法确认时，向用户询问。
- 删掉不需要的骨架文件，并同步删掉 `plugin.json` 里对应的声明。

### 第 4 步：校验

```bash
python3 scripts/validate_plugin.py <plugin-dir>
```

修复所有 ❌ 错误后重新运行，直到通过。⚠️ 警告不阻塞，但要把与用户相关的告诉用户（例如需要开放平台配置、本地进程会进入更严格的审核）。

### 第 5 步：注册

```bash
python3 scripts/register_plugin.py <plugin-dir>
```

脚本会再校验一次，然后把插件写入或更新到 `workbuddy-plugins-local/.codebuddy-plugin/marketplace.json`。不要手工编辑 `marketplace.json`。

### 第 6 步：告知用户

简要说明：

1. 插件的中英文名称、包含哪些组件、放在哪里；图标是用户提供的还是生成的（生成的说明可以替换）。
2. 已注册到本地 **workbuddy-plugins-local** 市场。
3. 每个连接器的授权方式：首次使用时会提示连接；token 方式需要填写哪些字段；`server-side` 还需要在开放平台配置。
4. 如何迭代：在新消息里要求修改插件。

## 修改已有插件

1. 在插件目录下找到插件，先读 `plugin.json` 和要改的文件。
2. 范围不明确时先和用户确认。
3. 只改用户要求的部分，保持原有风格。新增连接器时同时改 `mcp.json` 和 `connectors[]`。
4. **必须提升 `version`**，否则更新不会生效：修复升修订号，新增组件升次版本号。修改连接器的 `provider` 或授权方式属于破坏性变更，用户需要重新授权，升主版本号并告知用户。
5. 重新执行第 4 步（校验）和第 5 步（注册），小改动也要执行。

不要修改插件 `name`、插件目录名、已有技能目录名和 `connectors[].id`，它们是身份标识。用户要改名时新建一个插件。

## 本地插件暂不支持

- **引用开放平台上架的连接器**：规范中的“引用”方式（`onUnavailable` 等）依赖开放平台，本地插件只用“包含”方式，把连接器写在自己的 `mcp.json`。
- **企业版字段**：`oneid-token`、`enterprise_variant(s)`、`auth_injection_rules` 等不对外开放，不要写入。
- **代理（agents）、钩子（hooks）、命令（commands）**：不属于本规范的组件模型，不要生成。用户需要类似能力时，用技能实现。

## 参考

- `references/plugin-json-spec.md`：`plugin.json`、`connectors[]`、`mcp.json`、`token-schema.json` 字段和完整示例
- `references/components.md`：技能、连接器、命令行工具的写法和安全要求
