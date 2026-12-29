# Colab 多卡并发与一卡多任务实测操作手册

> 本手册基于 2026-12-29 15:02–15:08 对本机账号（`colab 0.8.1`，余额 `1674.05 CU`）的受控实测结论沉淀，严禁拍脑袋假设并发数或传输通道。

## 一、为什么之前 Colab 老用不通？（4 个实锤根因）

1. **盲目重试拖死探活**：`colab_cli` 默认 `COLAB_CLI_ASSIGN_RETRIES=3` + `COLAB_CLI_RETRY_BACKOFF=10`（10s/20s/40s 退避，单档 503 要拖 >120s），旧版 `45s` 硬杀直接卡死；**加上 `COLAB_CLI_ASSIGN_RETRIES=0 COLAB_CLI_REQUEST_TIMEOUT=22` 后，跳过无货的 A100/G4/L4，4.02 秒即拿到可用 `T4`（`1.32 CU/hr`，15.36 GiB VRAM）**。
2. **硬凑 5 卡必撞 `412`**：实测即使用独立 `--config` + 错峰 3 秒，拿到第 1 张 T4 后，再申请同档 `T4` 或跨档 `L4`/`G4`/`A100` 均在 `1.5s` 内秒返 **HTTP `412 Precondition Failed`**（当前账号有效后端并发天花板实测 `K_max = 1`）。过去因凑不满 5 卡而直接放弃是误判。
3. **传文件/控制通道踩坑**：
   - 并发开 3 条 `colab ssh -i ~/.ssh/elanquant_yilangliu_ed25519` 时有 **2 条立刻 `rc=255` 掉线**，且 SSH 管道传 10 MiB 仅 **`0.56 MB/s`**；
   - 原生 `colab upload` 传同一 10 MiB 文件实测 **`2.70 MB/s`**（快 **4.8×**，SHA-256 一致）。
   - 因此：**传文件必须用 `colab upload` / `upload-chunked`**；执行控制必须用 **单入口脱离守护 + VM 内进程池（`launch-detached` / `dispatch-multi-slot`）**；`colab ssh` 仅限单条轻量状态排查，绝不并发多开。
4. **`run-queue --execute` 曾是空壳**：未真正执行远程分片；已升级为真正可执行的 `dispatch-multi-slot` 调度器。

---

## 二、实测对比数据（Tesla T4 15.36 GiB, 4 份合成 PyTorch CUDA 任务, 1096 MiB/任务）

| 使用方式 | VM 内部耗时 | CLI 端到端耗时 | 相对串行加速 | 峰值显存与结论 |
| --- | --- | --- | --- | --- |
| **C1 串行单进程 (`1 slot × 4`)** | `31.00s` | `35.07s` | `1.00×` | 第 1 折冷启动 9.0s，后 3 折各 ~3.4s |
| **C2a 多进程 2 槽 (`2 slots × 4`)** | `20.99s` | `25.11s` | **`1.48×`** | 适合不同脚本/超参隔离并发，避免 4 槽拥塞 |
| **C2b 多进程 4 槽 (`4 slots × 4`)** | `22.31s` | `26.48s` | `1.39×`（反慢） | T4 算力核与 CUDA Context 创建争抢，反不如 2 槽快 |
| **C3 单进程常驻暖池 (`warm-worker × 4`)** | **`11.55s`** | **`16.12s`** | **`2.68×` 🏆** | 只创建 1 份 CUDA Context（1096 MiB），省去重复 `import torch` |

*(注：本轮全套多卡探测 + 通道压测 + 4 组一卡多任务实测净耗 `< 0.01 CU`，停卡后核验 `Active assignments: 0`)*

---

## 三、全会话唯一标准流程：**先 Colab 多卡一卡多任务，再用服务器 RTX 5090**

### 1. 先查条件决定路由（不浪费时间与算力）
满足以下**全部条件** → **先上 Colab**：
- 数据/代码已脱敏：不含原始 `.h5ad`、封存盲面（`heldout` / `blind_panel`）或密钥；
- 单任务显存预估 ≤ 可用 Colab 卡可支配容量（当前 T4 为 `15.36 GiB` 留 `2.5 GiB` 余量即 `<= 12.8 GiB`；若账号瞬时分配到 L4 24GB / A100 40–80GB 则按实际显存）。

触发任一条件 → **直落服务器 RTX 5090（GPU 0）**（`GPU 1` 永留同事，严禁占用）：
1. 涉及原始 `.h5ad`、封存测试集、或敏感权重/密钥；
2. 单任务显存超出 Colab 卡（例如 `scGPT bs=64/seq=1536` 在 T4 `14.56 GiB` 下已实测 OOM，而服务器 RTX 5090 有 `32 GB` 可跑）；
3. `acquire-multi` 对全部档位探活均返回 `503`/`412` 无法拿到新卡（或当前已有任务占满账号配额）。

### 2. 标准命令模板（由 `colab_pool.py` 确定性执行）

```bash
PY="$HOME/.agents/skills/byte-workflow/scripts/colab_pool.py"

# 1) 快速自适应抢卡（自动禁用慢重试；遇到 412 立即带当前拿到的 1..K 张卡开跑，不死磕 5 张）
python3 -B "$PY" acquire-multi --max-cards 5 --prefix opc_w

# 2) Dry-run 校验脱敏载荷、显存槽位推荐与 CU 安全墙钟上限（--mode warm-worker 首选 / multi-proc 次选）
python3 -B "$PY" dispatch-multi-slot \
  --project . \
  --shards "fold0,fold1,fold2,fold3" \
  --cmd "python3 run_batch.py --shards {shards_csv}" \
  --mode warm-worker \
  --upload sanitized_bundle.tar.gz \
  --est-vram-mb 2000

# 3) 已登记 .byte-os/compute-lease.json 活跃租约后，加 --execute 实跑并自动分卡停机归零
python3 -B "$PY" dispatch-multi-slot \
  --project . \
  --shards "fold0,fold1,fold2,fold3" \
  --cmd "python3 run_batch.py --shards {shards_csv}" \
  --mode warm-worker \
  --upload sanitized_bundle.tar.gz \
  --est-vram-mb 2000 \
  --execute

# 4) 结束核账（强制 Active assignments: 0）
python3 -B "$PY" stop-all && colab usage
```

### 3. 一卡多任务选型铁律
- **同模型多折/多种子/多配置** → 一律用 **`--mode warm-worker`**（单进程常驻复用 CUDA Context 与数据加载，`2.68×` 加速、显存最省）。
- **不同模型/异构命令行必须隔离进程** → 用 **`--mode multi-proc`**，自动启用 `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` 与显存上限门控；**T4 上限锁定 2 槽**，绝不盲目开 4 进程并发。
