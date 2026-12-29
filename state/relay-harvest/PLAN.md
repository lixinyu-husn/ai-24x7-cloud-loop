# 全知中转站批量寻找与免费模型/密钥获取 · 可行方案

更新 2026-12-29T02:51:59+00:00 ｜ 目录 375 站 ｜ 队列 375 站 ｜ 零 key 可见模型站点 3 个

## 一切办法（按阻力递增）
1. 零注册端点直连：`APIsFreeLLM free-ai`、`AI Horde` 动态 worker；`GET /v1/models` 实证后入池。
2. 机器可读多源穷举：awesome-freellm status.json / xingbox 导航 JS / freellm.net / GitHub topic / 本地历史目录。
3. 批量注册接口探测：`/api/auth/register`、`/api/user/register`、`/v1/auth/register`、`/api/register`；
   注册即嗅探 api_key（welfare_register）→ 补抓（grab_key_v3）→ `/v1/models` 验活 → 入池。
4. 失败冷却 + 僵尸 key 淘汰 + 429 自动故障转移（wool_harvester --purge）。
5. 本机密钥池 `key_pool.json` 供调度器与 SA 消费，明文绝不写云端仓库。

## 队列前 12 站（score 0=零key直连, 1=有公开注册接口, 2=需人工/邀请）
- [0] api.airforce · no_key_models · local:relay_catalog.json
- [0] api.hakimi.de5.net · no_key_models · local:relay_catalog.json
- [0] api.kilo.ai · no_key_models · local:relay_catalog.json
- [2] 11book.ai · needs_manual_or_invite · local:relay_catalog.json
- [2] 183.214.55.9 · needs_manual_or_invite · local:relay_catalog.json
- [2] 27api.com · needs_manual_or_invite · local:relay_catalog.json
- [2] 4router.net · needs_manual_or_invite · local:relay_catalog.json
- [2] 52ccl.net · needs_manual_or_invite · local:relay_catalog.json
- [2] 8stoken.com · needs_manual_or_invite · local:relay_catalog.json
- [2] agentdeals.dev · needs_manual_or_invite · github-topic
- [2] agentrouter.org · needs_manual_or_invite · local:relay_catalog.json
- [2] ai-gateway.kilo.ai · needs_manual_or_invite · local:relay_catalog.json

## 证据源
- `state/relay-harvest/CATALOG.jsonl`
- `state/relay-harvest/QUEUE.json`
