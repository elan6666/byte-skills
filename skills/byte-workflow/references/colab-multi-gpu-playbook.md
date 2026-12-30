# Colab 多卡并发与一卡多任务实测操作手册（2026-12-29 20:08 少卡优先高阶卡版）

> 基于 2026-12-29 15:02–15:08 与 16:46–16:54 两轮受控纯合成张量实测（`colab 0.8.1`，余额 `1674.02 CU`，净耗合计 `0.03 CU`，核验 `Active assignments: 0`），并依据 PI 20:08 指示升级为“少卡优先高阶卡”。

## 一、少卡优先高阶卡与多通道并发规则（配 `COLAB_CLI_ASSIGN_RETRIES=0 COLAB_CLI_REQUEST_TIMEOUT=22`）

1. **严格降序高阶卡阶梯（严禁默认从 `T4` 起试）**：鉴于当前账号 GPU 并发上限实测 `K_gpu_max = 1`，每次新租约统一按 **`H100 → A100:hm → A100 → G4 → L4 → T4:hm → T4`** 降序试卡。
2. **`--public-api-fallback` 双通道同档补试**：`colab_pool.py` 的 `acquire` / `acquire-multi` / `dispatch-multi-slot` 默认启用 `--public-api-fallback`；同一档位若 Tunnel API 返回 `TIMEOUT` 或 `503`，立即使用 `--public-api` 补试一次再降档（实测 `--public-api` `3.681s` 可用）。
3. **遇 `HTTP 412` 立即收口**：Tunnel 与 Public-API 共享账号 GPU 并发池，遇 `412` 立即停申并带着已拿到的 `1..K` 张高阶卡开跑，绝不降档死磕。
4. **混搭红利**：**`GPU + High-Mem CPU`（`4.587s OK`）和 `GPU + 标准 CPU`（`3.762s OK`）可同时在线**，GPU 训练期间可并发独立 CPU 运行时做预处理。
5. **传输与控制铁律**：原生 `colab upload` 传 10 MiB 达 **`2.70 MB/s`**（比 SSH 快 **4.8×**）；严禁并发多开 `colab ssh`（3 条掉 2 条），长跑用 `start_new_session=True` 脱离守护 + `status.json` 轮询（离线不中断）。

## 二、一卡多任务实测对比（`Tesla T4`, 6 × 合成 MLP `512→1024→1024→512`, `45 epochs`）

| 模式 | VM 耗时 | 端到端 CLI | 相对串行加速 | 相对冷启加速 | 峰值显存 |
| --- | ---: | ---: | ---: | ---: | ---: |
| **🥇 `W3c` 暖池 + 3 CUDA Streams** | **`3.298s`** | **`5.060s`** | **`10.80×`** | **`24.60×`** | `244.6 MiB` |
| **🥈 `W3b` 暖池 + 2 CUDA Streams（首选）** | **`3.364s`** | `6.438s` | **`10.59×`** | **`19.34×`** | `146.8 MiB` |
| **🥉 `W3a` 暖池单流** | `6.721s` | `8.454s` | **`5.30×`** | `14.73×` | `65.3 MiB` |
| **`W4-3` 脱离多进程 · 3 槽（可离线）** | `21.998s` | `24.708s`（提交 `1.632s`） | `1.62×` | `5.04×` | 3 份 Context |
| **`W4-2` 脱离多进程 · 2 槽（可离线）** | `23.745s` | `28.500s`（提交 `1.662s`） | `1.50×` | `4.37×` | 2 份 Context |
| **`W4-4` 脱离多进程 · 4 槽** | `23.669s` | `28.553s`（提交 `1.811s`） | `1.51×` | `4.36×` | 4 份 Context（T4 上反慢） |
| **`W2` 常规串行多子进程** | `35.631s` | `38.053s` | `1.00×` | `3.27×` | `65.3 MiB` |
| **`W1` `colab run` 逐分片冷启** | `7.747s/片` | `124.5s`（推算6片） | `0.29×` | `1.00×` | 偶发断连，禁用批量 |

- **高阶卡多槽上限（`recommend_slots_for_card`）**：`T4: 2`, `L4: 3`, `G4: 4`, `A100: 4`, `H100: 6`（结合实际 `nvidia-smi` 显存余量）；暖池可按显存余量开 `2–6` 条 `torch.cuda.Stream()`，大幅减少回落服务器 5090 的频次。

## 三、标准路由：**先 Colab 多卡并发 + 一卡多任务（少卡优先高阶卡），再用服务器 RTX 5090（`GPU 0`）**

- 脱敏且显存适配所获卡可支配容量 → 登记 `.byte-os/compute-lease.json` → `colab_pool.py acquire-multi` + `dispatch-multi-slot --mode warm-worker`（默认即 `H100 → A100:hm → A100 → G4 → L4 → T4:hm → T4` 与 `--public-api-fallback`；脚本内并发 `2–6` 条 `torch.cuda.Stream()`，异构进程隔离长跑用脱离守护 + `multi-proc`）→ 原生 `colab upload` 传包 → 单窗 `<= 25 CU`（或任务独立预算上限），结束后 `stop-all` 并实证 `colab usage` `Active assignments: 0`。
- 仅在涉原始 `.h5ad`/封存盲面/密钥、单任务超可用 Colab 显存、或全档位 `503/412/TIMEOUT` 无卡时，回落空闲服务器 RTX 5090（`GPU 0`，`GPU 1` 永留同事）。
