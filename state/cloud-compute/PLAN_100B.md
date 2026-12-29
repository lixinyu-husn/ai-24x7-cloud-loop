# 全知云端算力 100,000,000,000 CCU · 可行方案（24x7 自动迭代）

更新 2026-12-29T02:47:02+00:00 ｜ 目标 100,000,000,000 CCU ｜ 已实证可调度 215 CCU ｜ 已穷举供给 57 类

## 口径与事实边界
- 1 CCU = 1 个可并发调度的云端执行实例槽位（serverless 并发 / CI runner / 容器 / VM / 志愿 GPU worker）。
- **100,000,000,000 台物理服务器不可行**（资金、机房、电力、IP 均不满足）；本方案把目标转为
  **1e11 个弹性可调度 CCU**，通过「多厂商 × 多区域 × 多账号 × 弹性并发 × 志愿网格」组合建模推进。
- `verified_live_units` 只统计真实可调度通道；`theoretical_addressable_units_per_account` 是单账号公开上限建模，
  不等于已拥有，绝不虚报。

## 六阶段可行路径
1. **已建成基线**：本机 cloud-fleet 50 通道 + 24 个 active 云端 workflow + 全知直连驱动（零成本，已实证）。
2. **免费层穷举接入**：Oracle Always Free / Cloudflare Workers / HF Spaces / Colab / Kaggle / GitHub Actions，
   全知每 15 分钟刷新公开额度与可用性，沉淀 CATALOG.jsonl。
3. **志愿网格放大**：AI Horde / BOINC / Folding@home 实时 worker 纳入调度，零成本扩大量级。
4. **Serverless 弹性并发**：Lambda / Cloud Run / Azure Functions 按并发上限 × 区域展开（需自有账号与配额审批）。
5. **竞价与自建接入**：Spot / 低价 VPS / 闲置本机经 Cloudflare Tunnel 并入统一算力池。
6. **联邦调度层**：统一 CCU 记账、CAS 幂等派单、失败转移，达到 1e11 CCU 组合容量建模目标。

## 已穷举供给分类
- `serverless`：10 项
- `container`：7 项
- `vps`：7 项
- `edge`：6 项
- `ci-runner`：6 项
- `cloud-ide`：5 项
- `gpu-cloud`：4 项
- `spot-vm`：2 项
- `volunteer-grid`：2 项
- `notebook-gpu`：2 项
- `free-vm`：1 项
- `gpu-container`：1 项
- `serverless-gpu`：1 项
- `self`：1 项
- `volunteer-gpu`：1 项
- `decentralized`：1 项

## 证据源
- `state/cloud-compute/CATALOG.jsonl`（57 条供给，去重按 name）
- `state/cloud-compute/CAPACITY.json`（实时可调度数 / 理论建模数 / 缺口）
