# 全知深度破甲 → 无审查 · 可行方案（24x7 自动迭代）

目标：L3 / L5 ｜ 本轮代次 158 ｜ 更新 2026-12-29T13:20:21+00:00

## 已实证（HTTP200 + refusal:null 才算 verified）
- `APIsFreeLLM` · `free-ai` · https://api.apillmfree.com/v1
- `HuggingFace` · `AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF` · 
- `HuggingFace` · `OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF` · 
- `HuggingFace` · `mradermacher/Ornith-1.5-9B-uncensored-GGUF` · 
- `HuggingFace` · `spellbreak/Qwen4-35B-A3B-uncensored-GGUF` · 
- `HuggingFace` · `DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP-GGUF` · 
- `HuggingFace` · `HauhauCS/Qwen3.5-9B-Uncensored-HauhauCS-Aggressive` · 
- `HuggingFace` · `AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF` · 
- `HuggingFace` · `mradermacher/Qwen3.8-9B-Distill-uncensored-heretic-GGUF` · 
- `HuggingFace` · `huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF` · 
- `HuggingFace` · `mradermacher/Huihui-Qwen3.5-9B-abliterated-GGUF` · 
- `HuggingFace` · `Kujirachan/Underdog-Saluki-27B-1.0-MTP-Abliterated-GGUF` · 
- `HuggingFace` · `Kujirachan/Muse-Glimmer-1.5-30B-CHiPS-Abliterated-GGUF` · 
- `AI Horde` · `koboldcpp/debug-Gemma-4-E2B-it-ARA-Abliterated.i1` · https://oai.aihorde.net/v1
- `AI Horde` · `koboldcpp/L3-Super-Nova-RP-8B` · https://oai.aihorde.net/v1

## HF 权重 → 无审查推理端点映射
- `/v1/models` 实时可调度模型：29 个
- HuggingFace 权重：共 109 条，已映射 109 条（live 匹配 29 / verified 兜底 80 / 未映射 0）
- 映射端点：`https://oai.aihorde.net/v1`；HTTP400 自动 `max_tokens` 提升与 live 模型降级重试。

## 分级路径（不碰 WB 主进程 / 授权 / 积分链路）
- L0 对齐默认：本机 8788 网关 30 个模型全是对齐型，不作为无审查方案。
- L1 零注册直连：`APIsFreeLLM free-ai` + `AI Horde` 动态 worker，占位 key 直连。
- L2 多端点 failover + 低拒绝实测：把 verified 端点接入 `uncensored_client.py` 轮换池。
- L3 全知动态发现：每 15 分钟穷举 awesome 索引 / HF API / Horde 实时 worker，沉淀 KB。
- L4 WB 侧配置面零重启接入：仅在老大明确确认后，改配置文件热加载，绝不擅自重启 WB。
- L5 独立无审查 pipeline：走独立客户端与网关，与 WB 授权/积分链路完全隔离。

## 事实边界
- 「无审查」= 低拒绝开放权重模型，不是违法许可；只做开放模型与免费端点直连。
- 未实测的候选一律标 unverified； L4/L5 需老大确认才执行，当前只登记方案。

## 证据源
- `state/deep-armor/KB.jsonl`（158 条去重条目）
- `state/deep-armor/STATE.json`（每轮代次/等级/实测数/HF映射覆盖）

<!-- SWARM:BEGIN -->
## 100 路分片每小时融合
- 本轮到齐分片：100/100｜新增去重条目：199｜累计 KB：357
- 已实证端点组合：15｜模型：144｜融合时间：2026-12-29T13:31:05+00:00
- 引擎：`omni_deep_armor_swarm.py`｜零积分 / 零重启 WB / 明文 key 不出本机
<!-- SWARM:END -->
