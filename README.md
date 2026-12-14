# Google Media MCP

[AGPL-3.0-only](LICENSE) · [工具用法](docs/usage.md) · [像素角色集成](docs/pixel-character.md) · [Codex 配置](examples/codex.toml)

通过本机 stdio MCP 在 Codex 中使用 agy 生图和 Gemini 3.8 Flash TTS。图片与语音可并行，提交即返回任务 ID，查询结果可获得文件绝对路径。

**运行环境**　Linux、Python 3.11+。后台队列使用 POSIX 文件锁和进程组。实测环境为 Ubuntu 24.04、Python 3.12。Windows 建议使用 WSL2，并在同一 Linux 环境中运行 Codex、MCP 和 agy。该工程由用户侧独立封装。

## 快速开始

在解压后的工程根目录执行。先安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，首次安装依赖需要访问 Python 包索引。

```bash
uv sync --locked --no-dev --python 3.12
.venv/bin/google-media-mcp --version
.venv/bin/google-media-mcp doctor
```

也可用 ZIP 中的 wheel 安装。两种安装方法任选一种。使用 wheel 时，pip 将按依赖版本范围解析，使用 uv 时按锁文件安装。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install dist/google_media_mcp-1.4.0-py3-none-any.whl
.venv/bin/google-media-mcp doctor
```

`doctor` 只检查本地路径、可执行文件和密钥文件配置，不发送请求，也不会显示密钥。运行 `.venv/bin/google-media-mcp` 后程序会等待 MCP 客户端从标准输入发送 JSON-RPC，这是正常现象。

### 1. 选择要启用的功能

**生图**　安装 [Antigravity CLI](https://antigravity.google/docs/install)，用运行 Codex 的同一系统用户登录。本机适配依据为 agy 1.5.30。只使用语音时可跳过。

```bash
agy login
agy login --status
agy usage --json
```

**语音**　在 [Google AI Studio](https://aistudio.google.com/api-keys) 为独立项目生成 API Key。希望只用免费档时，请确认该项目未关联结算账户。Google AI Pro 订阅与开发者 API 独立计费。工具无法验证项目的结算状态。

```bash
.venv/bin/google-media-mcp set-key google
```

**可选的付费切换**　仅在接受 fal.ai 扣费时运行下一条命令。使用 [fal.ai API 权限的密钥](https://fal.ai/dashboard/keys)，无需 Admin 权限。输入时终端不回显。要限制在已充值金额内，请在 fal.ai 后台确认自动充值已关闭。

```bash
.venv/bin/google-media-mcp set-key fal
```

密钥保存在当前用户的 `~/.config/codex-google-media/` 中，分别为 `free-tts.key` 和 `fal-tts.key`（0600）。**仅保存密钥不会启用付费切换。** 用户授权后，单次传 `allow_paid_fallback: true`；已授权自动回退的本机可给 MCP 加 `GMM_ALLOW_PAID_FALLBACK=true`。单次传 `false` 始终禁用 fal 回退，即使本机默认启用。Google 计费档位仍需自行核实。

### 2. 在 Codex 注册

首次安装可以从工程根目录运行以下命令，保留安装目录，重新打开 Codex 会话即可使用。

```bash
codex mcp add google_media -- "$PWD/.venv/bin/google-media-mcp"
codex mcp get google_media
```

如已有同名服务，先备份现有配置，按 [examples/codex.toml](examples/codex.toml) 修改原有段落。也可以使用 `google_media_test` 作为注册名做独立验证。避免两个不同版本同时处理同一批请求。

**需要代理时**，在注册命令中加入 `--env`。以下端口仅为示例。本包默认直连，换机时可按需设置。

```bash
codex mcp add google_media --env GMM_PROXY=http://127.0.0.1:7890 -- "$PWD/.venv/bin/google-media-mcp"
```

### 3. 安装 Codex Skills

在源码或解压包根目录运行以下命令，将两个基础 Skill 安装到当前用户。若存在同名目录，请先确认是否需要更新。Skill 依赖上一步注册的 MCP。

```bash
skill_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skill_dir"
cp -Rn skills/google-image skills/google-tts "$skill_dir/"
```

重开 Codex 会话后可直接输入以下指令。

```text
$google-image 参考 花.jpg 和 /home/me/海.png，生成 16:9 海报，保存为 封面.png
$google-tts 用 Charon 读“今天的海面很平静”，保存到 /home/me/旁白.wav
```

可选的第三个 Skill `$google-pixel-character` 可单独安装，不依赖其他两个 Skill。它用现有 `google_image` 做有序双图参考，离线导入、拆帧、逐格镜像和质检，不新增 MCP 工具。先看[安装、试片和断点恢复](docs/pixel-character.md)。

如果使用相同的 agy 订阅路径，建议先试 `chibi_32`：实测返回 1152×864 时，它达到 11.08×，通过了 10× 的拆帧门槛；同样的尺寸用于默认 `studio_64` 只有 6.4×，只能预览。实际尺寸由生成器决定，不保证 1152×864 或 2K；先做一张试片，以实际文件为准。

需要 512×512 或 1024×1024 的透明单帧时，可用 `pixel export` 从已有像素图集批量最近邻放大（不会增加细节）；需要重画细节时，用 [HD 逐帧模式](docs/pixel-character.md#hd-模式逐帧生成并离线整理)，先确认试片和生图次数，同一张原图可以导出两个尺寸。

单独文件名从默认输入目录读取，找不到时查默认输出目录。输出只写文件名时保存到默认输出目录。也可以直接给含文件名的绝对路径或 `~/` 路径。输出不会覆盖已有文件。用 `doctor` 或 `google_media_status` 可查两个目录。

### 4. 在 Codex 使用

先发送“用 google_tts_voices 列出音色”，可在离线状态确认连接。生成任务可以这样提出要求。

- “用 google_image 生成一张 16:9 的纸雕鲸鱼插画，完成后告诉我文件路径。”
- “将我提供的两张参考图按顺序交给 generate_image，合成一张横版海报，检查参考图是否已传入。”
- “用 google_tts 把‘欢迎收听’读成普通话，音色默认，语速舒缓，并告诉我实际用了哪个渠道。”
- “用 google_media_tasks 列出刚才的任务，取消仍在排队的那个。”

## 工具与计费

| 工具 | 用途 |
| --- | --- |
| `google_image` | 生成或编辑一张图片，按顺序传入最多 3 张参考图 |
| `generate_image` | 使用 agy 的 `Prompt`、`ImageName`、`AspectRatio`、`ImagePaths` 四个字段 |
| `google_tts` | Gemini 3.8 Flash TTS，默认 Charon，可选 30 种音色，输出 WAV |
| `google_tts_charon` | 兼容原入口，沿用相同语音逻辑 |
| `google_tts_voices` | 离线列出音色及风格 |
| `google_media_task` | 按 ID 查询任务或短时等待 |
| `google_media_tasks` | 列出最近任务及文件路径 |
| `google_media_cancel` | 取消本机排队或执行中的任务 |
| `google_media_status` | 查询 agy 剩余比例及语音配置，不查询 API 余额 |

**图片**　使用 agy 登录态。检查五小时和每周共享额度，无法确认额度时停止。每次调用携带 `useG1Credits=false`，检测到 agy 自选计费提供方时停止。图片实际模型由 Google 选择，无法保证为 Nano Banana 3。CLI 的工具定义、产物目录和日志格式可能随版本变化。

**语音**　每条任务先请求 Google。仅当已授权 fal 回退、已配置密钥且 Google 返回明确的结构化限额 429 时，才向 fal.ai 提交一次相同正文、音色和风格。其他错误不触发回退。网络中断后请先核对账单，避免重复提交。返回的 `estimated_usd` 按每千字符 0.045 美元估算，实际金额以 [fal.ai 账单和现价](https://fal.ai/models/google/gemini-3.8-flash-tts) 为准。

只发送允许交由相应供应商处理的内容。参考图、朗读文本和风格会离开本机，免费项目数据可能用于改进 Google 产品。使用可信的本机 MCP 客户端，妥善管理 agy 权限和本地文件。取消已提交的任务无法撤销已有用量或扣费。

## 配置和排查

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `GMM_AGY_PATH` | PATH 中的 agy，或 `~/.local/bin/agy` | 指定 agy 绝对路径 |
| `GMM_AGY_MODEL` | `gemini-4-hydrogen-low` | agy 对话调度模型，按 `agy models` 选择 |
| `GMM_PROXY` | 空 | 设置 Google、fal.ai 和 agy 使用的 HTTP 代理 |
| `GMM_ALLOW_PAID_FALLBACK` | `false` | 仅设为 `true` 才默认允许 fal 回退，显式 `false` 优先 |
| `GMM_CONFIG_DIR` | `~/.config/codex-google-media` | 密钥目录 |
| `GMM_DATA_DIR` | `~/.local/share/google-media-mcp` | `jobs/` 存状态，`output/` 存文件 |
| `GMM_INPUT_DIR` | `GMM_DATA_DIR/input` | 默认参考图目录 |
| `GMM_OUTPUT_DIR` | `GMM_DATA_DIR/output` | 默认图片和音频输出目录 |

可用 `doctor` 排查配置路径和文件权限。`google_media_status` 会联网查询订阅。出现 `interrupted` 时，先检查已有产物并核对消费。历史状态和输出由用户保管，暂不自动清理。按任务清理前，确认关联任务均已结束。agy 还会维护自己的会话和产物。

详细参数、调用示例、开发测试与重新打包见 [docs/usage.md](docs/usage.md)。

## 许可证

本工程按 [GNU Affero General Public License v3.0 only](LICENSE) 发布，SPDX 标识为 `AGPL-3.0-only`。外部服务和依赖适用各自的使用条款和许可证。