# 内网 LLM 服务端（`192.168.72.69`）调优指南

## 1. 现状诊断与实测结论

结合 `192.168.72.66`（`dky3-store` / `dky3-dev-5176`）、`local-dev` 与 `192.168.72.69`（`8012` / `16804`）的实测与日志统计，耗时升高及频繁 `model_transport` / `ReadTimeout` 的主因在推理服务侧（非单一模型版本问题）：

1. **Prefix Cache 命中率为 `0`（头号瓶颈）**：
   - `dky3-store` 上 1,300+ 轮对话 `sum(cacheRead) = 0`。
   - 对 `192.168.72.69:8012` 和 `16804` 连续发送完全相同的 13.8K token 前缀请求，两端口返回均为 `prompt_tokens_details.cached_tokens = 0`。
   - 多轮工具调用平均 50–80 轮、单轮 70K–120K 输入 token，未命中缓存导致每轮重算全量 Prefill（`p50` 从 11 月的 `6.1s` 升至 12 月的 `10.5–14.7s`，`p90` 升至 `39–67.9s`）。
2. **`8012` 对比 `16804` 实测差异**：
   - 模型权重、路径、引擎完全一致：`dsv4`（`/data1/hwgw/ds/0731/DeepSeek-V4-Flash-0731-w8a8/Eco-Tech/DeepSeek-V4-Flash-0731-w8a8/`），`vllm-0.25.1-dp8-ep-ea977d05`，`max_model_len = 262144`。
   - 唯一区别：`8012` 前置 `nginx/1.31.9` 反向代理，`16804` 直连 `uvicorn`。
   - 单并发 1.4K / 13.8K 请求吞吐基本持平（TTFT `1.35–1.68s`，输出 `30–53 tok/s`，工具调用 `95–102 tok/s`）。
3. **长文本阻塞与 `dp8-ep` 抢占超时**：
   - 服务端发送 `277B` 空角色 SSE 块（`delta: {"role":"assistant","content":""}`）后若因 Prefill 排队或 KV-cache 抢占停顿超过客户端读空闲阈值（原 `90s`，若前置 Nginx 默认未调大则是 `60s`），连接被中断，客户端连续触发重试并进一步挤占显存。
4. **偶发复读死循环**：
   - 已观测到 137K 上下文下单轮输出 `29,909` token、连续复读调用工具文本并占用 KV-cache 长达 `635s` 的异常轮次。

---

## 2. vLLM 启动参数调整清单（`192.168.72.69`）

以下参数基于实测指纹 `vllm-0.25.1-dp8-ep-ea977d05` 与 `max_model_len=262144` 给出，请核对当前启动脚本并按需合入：

| 参数 | 建议值 | 作用与依据 |
| --- | --- | --- |
| `--enable-prefix-caching` | **必须显式开启** | 复用多轮会话稳定的 System + Tools + 历史消息前缀 KV；关闭或未生效会导致 `cached_tokens=0` |
| `--enable-chunked-prefill` | **建议开启** | 将 100K+ 长 Prefill 拆块与 Decode 混批，防止单个长会话把同实例 26K 短请求阻塞至超时 |
| `--max-num-batched-tokens` | `8192`（显存紧张用 `4096`，宽裕可试 `16384`） | 控制单步 Prefill 块大小；配合 Chunked Prefill 稳定小并发 TTFT 并保护 TPOT |
| `--max-num-seqs` | `32`（并发低但长上下文多时优先 `16`–`32`） | 防止过高并发同时占满 256K KV pool 引发频繁 `preemption` 重算 |
| `--gpu-memory-utilization` | `0.90`（若 OOM 退回 `0.88`） | 给 Prefix Cache 与并发长上下文留出足够 KV blocks |
| `--max-model-len` | `262144` | 与 Capstone `context_window_tokens: 262144` 严格对齐，避免超出模型上限 |
| `--prefix-caching-hash-algo` | `builtin`（默认）或 `sha256_cbor_nv`（若工具 JSON 键序有波动） | 确保系统提示与工具 Schema 字节/结构一致时命中块缓存 |
| DP8 / 多副本路由 | **前缀/会话亲和（见第 3 节）** | 若内部 `dp=8` 无前缀感知路由，8 路各自维护独立 KV pool，单会话每轮落到不同 rank 会导致 `cached_tokens` 归零 |

### 推荐补加的防复读默认采样参数（模型侧或启动默认 `--override-generation-config`）

若使用 `--override-generation-config` 配置服务端安全下限，建议包含以下防重复/防退化基线（不改变 `tool_choice` 协议行为）：

```json
{
  "temperature": 0.6,
  "top_p": 0.95,
  "repetition_penalty": 1.05
}
```

> 说明：`DeepSeek-V4-Flash` 在 100K+ 上下文且 `temperature=0` 时更容易出现英文过渡短语死循环；保留温和采样（或 `repetition_penalty=1.05`）可在工具调用精确度与防复读间取得平衡。

---

## 3. `nginx/1.31.9`（`192.168.72.69:8012`）关键配置

`8012` 已成为 `dky3-*`（`dky3-stable` / `dky3-canary` / `dky3-dev`）的默认网关后面向多用户的统一入口。`nginx` 默认 `proxy_read_timeout 60s` 和默认开启的 `proxy_buffering` 会直接切碎流式长请求，必须显式配置：

```nginx
upstream dsv4_backend {
    # 若上游挂多个 vLLM 实例或按连接保持，优先使用 least_conn 或基于请求头的会话亲和；
    # 对单实例多 worker/DP，优先配合 vLLM 内部前缀感知调度器。
    least_conn;
    keepalive 64;
    server 127.0.0.1:16804 max_fails=2 fail_timeout=10s;
    # 若有其它同构副本（如 16805 等），在此追加 server 行
}

server {
    listen 8012;

    client_max_body_size 50m;

    location / {
        proxy_pass http://dsv4_backend;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;

        # 流式 SSE 必须关闭缓冲与响应缓存
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;

        # 必须大于 Capstone 的 read_idle_seconds (180s)
        proxy_connect_timeout 15s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
        send_timeout 300s;
    }
}
```

配置修改后检查并热加载：

```bash
nginx -t && nginx -s reload
```

---

## 4. 变更生效检查与验证方法

在 `192.168.72.69` 完成参数更新并重启/重载服务后，依次运行以下检查：

### Step 1：确认 Nginx `8012` 长空闲不断流与 SSE 透传

```bash
curl -sS -i -N http://192.168.72.69:8012/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"dsv4","messages":[{"role":"user","content":"Reply OK"}],"stream":true,"max_tokens":16}'
```

确认返回 `HTTP/1.1 200 OK`、包含 `Server: nginx/1.31.9`、且逐 chunk 实时输出而非最后一次性吐出。

### Step 2：验证 Prefix Cache 生效（连续两次 13.8K token 请求）

在任意同网段机器（如 `192.168.72.66`）运行：

```bash
python3 - <<'PY'
import json, time, urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SYSTEM = "Grid dispatch policy. " + ("Verify substation voltage, line loading, and curtailment schedule. " * 900)
for idx, q in enumerate(["Reply OK.", "Reply DONE."], 1):
    body = json.dumps({
        "model": "dsv4",
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}],
        "stream": True, "stream_options": {"include_usage": True}, "max_tokens": 16,
    }).encode()
    req = urllib.request.Request("http://192.168.72.69:8012/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    t0 = time.monotonic(); ttft = None; usage = None
    with opener.open(req, timeout=60) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            doc = json.loads(line[5:])
            usage = doc.get("usage") or usage
            for ch in doc.get("choices") or []:
                d = ch.get("delta") or {}
                if ttft is None and (d.get("content") or d.get("reasoning_content")):
                    ttft = time.monotonic() - t0
    print(f"run={idx} ttft={ttft:.2f}s usage={usage}")
PY
```

**合格标准**：第 2 次请求的 `prompt_tokens_details.cached_tokens` 显著大于 `0`（应接近 `> 10000`），且第 2 次 `ttft` 明显低于第 1 次（通常 `< 0.5s`）。若多次运行后 `cached_tokens` 仍偶发为 `0`，说明请求落到了不同 DP rank，需检查 DP8 路由策略。

### Step 3：巡检 vLLM `/metrics`（如已暴露或在本机端口检查）

重点盯防以下 5 个指标：

- `vllm:gpu_prefix_cache_hit_rate`：调优后长对话稳态应持续提升（目标 `> 0.5`）。
- `vllm:num_requests_waiting`：高峰期持续 `> 0` 说明队列积压，应下调并发或检查超长会话。
- `vllm:gpu_cache_usage_perc`：持续 `> 0.90` 时极易触发 KV-cache 抢占。
- `vllm:num_preemptions_total`：出现增长说明存在抢占重算（直接推高 TTFT 并诱发超时）。
- `vllm:time_to_first_token_seconds`：关注 P95 是否压回到 `< 5s`、最大值是否远低于 Nginx `300s` 与 Capstone `180s` 阈值。
