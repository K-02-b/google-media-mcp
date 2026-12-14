# 接口与维护指南

## 生图参数

`generate_image` 和 `google_image` 使用同一个后台队列。选一个调用即可。以下为 MCP `tools/call` 的 `params` 示例，请把参考图片路径替换为实际绝对路径。

```json
{
  "name": "generate_image",
  "arguments": {
    "Prompt": "保留第一张的蓝色杯子和雏菊，在杯子前放置第二张的折纸鲸鱼。",
    "ImageName": "whale_daisy",
    "AspectRatio": "16:9",
    "ImagePaths": ["daisy.jpg", "/absolute/path/whale.png"],
    "OutputPath": "海报.png"
  }
}
```

| `generate_image` | `google_image` | 约束 |
| --- | --- | --- |
| `Prompt` | `prompt` | 必填，1–6000 个字符 |
| `ImageName` | `image_name` | 前者必填，后者可省略。1–3 个小写英文或数字组成的词，用下划线连接，最长 90 个字符 |
| `AspectRatio` | `aspect_ratio` | 默认 1:1，可用 2:3、3:2、3:4、4:3、9:16、16:9 |
| `ImagePaths` | `reference_images` | 可省略。0–3 张静态 PNG、JPEG 或 WebP，单张最多 20 MiB、2500 万像素 |
| `OutputPath` | `output_path` | 最终文件名或完整路径，按扩展名输出 PNG、JPEG 或 WebP |

工作进程将图片转为临时 PNG，校正方向并移除原图元数据。任务完成前请保留源文件。`references_verified` 表示在 agy 的调用记录里找到了按顺序传入的全部路径，视觉效果请查看产物。`aspect_ratio_matched` 允许小于 3% 的相对误差。省略输出路径时自动生成唯一文件名。转 JPEG 时透明部分使用白底。

单独文件名先在 `GMM_INPUT_DIR` 中查找，再查 `GMM_OUTPUT_DIR`。输出文件名写入 `GMM_OUTPUT_DIR`。自定义路径可用 `/home/me/海报.png` 或 `~/作品/海报.png`，不接受 `作品/海报.png` 这种带目录的相对路径。目录不存在会创建，文件已存在会停止。路径属于 MCP 所在机器，用户需要有相应读写权限。

## 语音参数

```json
{
  "name": "google_tts",
  "arguments": {"text": "今天的海面很平静。", "voice": "Charon", "style": "普通话，语气自然，略慢", "output_path": "~/作品/旁白.wav"}
}
```

`text` 必填，最多 4000 字符。`style` 可省略，最多 300 字符。省略 `voice`、设为 `null`、空字符串、`default` 或“默认”都选择 Charon，英文名称不区分大小写。用 `google_tts_voices` 查看完整列表。`google_tts_charon` 接受相同参数。未知音色会在发送前被拒绝。

成功后，`result` 包含 `path`、`seconds`、`model`、`provider` 和 `voice`。通过 fal.ai 生成时还会有 `google_limit`、`characters`、`estimated_usd`。程序仅接受 HTTPS 的 `fal.media` 或其子域音频链接，不跟随重定向，下载文件不携带 API 凭据。

## 任务生命周期

提交返回 `task_id`。用 `google_media_task` 轮询同一 ID，`wait_seconds` 为 0–30 秒，等待超时不影响正在进行的任务。任务跨客户端会话保留，在同一用户和数据目录下可找回。无需重新生成。

```json
{"name":"google_media_task","arguments":{"task_id":"<提交返回的任务 ID>","wait_seconds":10}}
```

| 状态 | 处理方式 |
| --- | --- |
| `queued`、`running` | 排队或执行中，继续查询已有 ID |
| `succeeded` | 读取 `result.path`，这是运行 MCP 的机器上的路径 |
| `failed` | 检查 `error`。如果服务可能已扣款，先核对账单 |
| `cancelling`、`cancelled` | 等待停止或已经停止 |
| `interrupted` | 后台心跳超过 20 秒未更新，检查进程和产物 |

`google_media_tasks(limit=10)` 按最近更新时间列出 1–50 个任务。`google_media_cancel(task_id)` 可在排队时撤销，或终止本机正在执行的进程组。`google_media_status()` 返回 agy 每周和五小时可用比例，1 表示 100%。

## 维护

`cli.py` 提供入口、自检和密钥配置，`config.py` 负责路径和输出。`server.py` 注册 9 个工具，`jobs.py` 管理独立监督进程和状态文件，`worker.py` 每次执行一个任务。`images.py` 调用 agy，`speech.py` 实现 Google 与 fal.ai 路由。服务器仅以 stdio 通信，不监听网络端口。

图片和语音使用不同文件锁，各类同时只执行一个任务，不承诺严格的先入先出顺序。任务依靠本机进程执行，重启机器后不会自动补发。每个任务默认创建一个监督进程，避免一次无上限地提交大量任务。运行超时分别为图片 365 秒和语音 310 秒，排队时间另算。

在工程根目录运行下列命令。测试模拟外部请求，无需登录、密钥或付费额度。

```bash
uv sync --locked --python 3.12
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest
uv build --wheel
python3 scripts/release.py
```

发布脚本将工程文件、已构建的 wheel 和 SHA-256 清单写入 `dist/` 下的 ZIP。请在修改代码后重新构建 wheel。解压后运行 `sha256sum -c SHA256SUMS` 可核对文件完整性。

供应商参考文档：[Google Interactions API 错误码](https://aistudio.google.com/docs/api-errors)、[Gemini TTS](https://ai.google.dev/gemini-api/docs/speech-generation)、[agy 订阅](https://antigravity.google/docs/plans)、[fal.ai 语音接口](https://fal.ai/models/google/gemini-3.8-flash-tts/api)。