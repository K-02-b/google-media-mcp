# 用 Google Media MCP 制作像素角色

`google-media-mcp pixel` 是离线 CLI。支持 `studio_64`（默认）、`chibi_32`、`cozy_48` 的 `iso8` / `topdown4` 单次两行四列（8 帧）`walk`、`run`、`idle`。角色图由你提供；CLI 不生图、不访问网络、不初始化 MCP 数据目录。Codex 可按你的明确确认将单方向的计划交给现有 `google_image`，本地导入也可完全跳过 MCP。

## 安装

在源码根目录执行 `uv sync --locked --extra pixel`，或在自己的虚拟环境中执行 `python -m pip install 'dist/google_media_mcp-1.2.0-py3-none-any.whl[pixel]'`。`pixel` extra 给离线拆帧和组装提供 NumPy，不是基础 MCP 的必装依赖。

需要始终使用 [nb3-pixel-character-craft 固定版本](https://github.com/cayden970207/nb3-pixel-character-craft/tree/8cacabad295844f3895642c331fbdcb8c5fbe552)。单独下载该版本的 [ZIP](https://github.com/cayden970207/nb3-pixel-character-craft/archive/8cacabad295844f3895642c331fbdcb8c5fbe552.zip) 并解压，或用 Git 独立检出。保留 `LICENSE`、原始工具和姿势卡目录结构，将含 `LICENSE` 的目录放到 `${XDG_DATA_HOME:-$HOME/.local/share}/codex-google-media/nb3-pixel-character-craft`，或每次用 `--upstream /path/to/nb3` 指定。CLI 按内置 SHA-256 核对该体型的全部单次姿势卡、许可证和实际运行的上游脚本；不要求 `.git`，不下载、不修改上游。请勿把上游目录放进要公开提交的项目。

安装可选 Codex Skill（源码或本项目 ZIP 根目录执行）：

```bash
pixel_skill_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$pixel_skill_dir"
cp -Rn skills/google-pixel-character "$pixel_skill_dir/"
```

重开 Codex 会话。需要生图时另按 [README](../README.md) 安装和注册现有 MCP。只处理原图时不需要登录 agy 或安装 Skill。`heroic_128` 的 `h0/h1`、NPC 动作、自定义卡、Starter 换装和上游 Viewer 不在适配范围内，参见上游独立文档。

## 先做一个方向

下面假定 CLI 已装在当前项目的 `.venv`。角色图请使用你有权使用的、已目检确认的静态 PNG/JPEG/WebP；可另从上游了解 Starter 流程。选择 `iso8` 先试 `SE`，`topdown4` 先试 `S`。

```bash
pixel_cli="$PWD/.venv/bin/google-media-mcp"
pixel_args=(--project "$PWD/pixel_chars/hero" --archetype studio_64 --perspective iso8 --cycle walk)
"$pixel_cli" pixel plan "${pixel_args[@]}" --direction SE --ref1 /绝对路径/hero.png
```

`plan` 输出可直接作为 `google_image` 的 JSON 参数，不会提交任务。只有确认角色、试片方向和额度后才调用一次 `google_image`；保持 `reference_images` 的顺序（角色在前、姿势卡在后），宽高比为 `4:3`。生成任务返回 `task_id` 后只轮询 `google_media_task`，不要重复提交。`output_path` 已按方向区分；也可手工选择另一个不覆盖文件的路径。MCP 仍支持文件名（默认输入/输出目录）和本机绝对路径；本 CLI 的计划使用绝对路径，Codex、参考图和 MCP 必须在同一主机可见。

把成功的 `google_media_task` JSON（完整 `status: succeeded` 对象或内部 `result`）保存到本地。`--result` 从其中的绝对 `path` 读取原图，无需位于项目目录。它检查双参考验证标志、参考数量、4:3 标志及真实解码尺寸；若未验证，不会自动重试。已有原图可改用 `--raw /path/to/raw.jpg`，或将原图保留在 `plan` 报告的 `output_path` 然后不带两者运行 `import`；手工导入时参考验证状态是未知，不会伪称已验证。

```bash
"$pixel_cli" pixel import "${pixel_args[@]}" --direction SE --result /绝对路径/task-result.json
"$pixel_cli" pixel extract "${pixel_args[@]}" --direction SE
```

CLI 保留原图字节和导入记录，按 `<project>/<体型>/<视角>/<动作>/` 分离结果。`import` 可重复执行相同原图，不覆盖不同原图；换试验请使用新项目。中断后从已存在的原图重新 `extract` 或 `assemble`，不重新生成。派生文件可安全重建；修复或中途替换原图时不要手工改写原始记录。

## 尺寸与质检

`4:3` 只是请求，实际输出允许小于 3% 的比例误差；横、纵倍率分别以解码尺寸除以虚拟网格。上游建议高分辨率（例如 2K），但当前 MCP 不暴露强制 2K 或指定实际生成器型号的参数；`model_version` 可能是 `undisclosed`。

| 体型 | 虚拟网格 | 10× 最小尺寸 | 帧大小 / 脚底锚点 |
| --- | --- | --- | --- |
| `studio_64` | 180×135 | 1800×1350 | 64×64 / (32,58) |
| `chibi_32` | 104×78 | 1040×780 | 32×32 / (16,27) |
| `cozy_48` | 140×105 | 1400×1050 | 48×48 / (24,40) |

默认拒绝低于 10× 的原图；想看试验效果可给 `import` 和 `extract` 都加 `--allow-low-scale`，不会放宽 4:3 检查，也不要先放大图片冒充高分辨率。提取或组装输出 `technicalPass: false` 时保留派生图片与报告并退出 3；输入错误退出 2。报告检查空帧、采样网格漂移、裁切、浮脚和躯干偏移等。技术通过不代表人物、朝向、像素风格或动作正确：目检 8 帧和循环、回看 `N`/`NE` 是否没有脸、并与用户确认。镜像会颠倒左右不对称的配件。默认不锁头或做对称上下位移。

确认试片后，按方向重复 `plan → google_image → import → extract`。`iso8` 源方向是 `S/SE/E/NE/N`（镜像 `NW/W/SW`），`topdown4` 是 `S/E/N`（镜像 `W`）。全方向完成后运行：

```bash
"$pixel_cli" pixel assemble "${pixel_args[@]}"
```

结果为 `out/walk.png` 和 `out/walk.meta.json`；每行 8 格、逐帧水平镜像而不颠倒播放序列。建议 walk 9 FPS、run 12 FPS、idle 6 FPS，使用最近邻采样。行序和锚点在元数据中，见[上游引擎导入指南](https://github.com/cayden970207/nb3-pixel-character-craft/blob/8cacabad295844f3895642c331fbdcb8c5fbe552/references/engine-import-guide.md)。

## 许可证与验证

本项目是 AGPL-3.0-only；上游独立依赖按[上游许可证](https://github.com/cayden970207/nb3-pixel-character-craft/blob/8cacabad295844f3895642c331fbdcb8c5fbe552/LICENSE) 分别许可：`tools/` 为 MIT，`mannequins/` 姿势卡为 CC0-1.0。上游文件、生成图和 `starters/` 都不随本项目源码、wheel 或 ZIP 再分发；`starters/` 未在该固定版本许可证的资产清单中明确授权再分发。

GitHub Actions 固定上游版本，用 CC0 卡作为可重复的离线输入跑 `studio_64` 两种视角的完整导入、拆帧、逐帧镜像和 QC。这不是生图质量测试。实测见下文，仓库不含原图或角色资产。

### 真实生图记录

用原已部署的 Google Media MCP v1.1.0 经 agy（`useG1Credits=false`）和定制提示完成 9 次真实生图：一张 1024×1024 原创角色参考图、五张 `studio_64` 姿势图、三张 `chibi_32` 姿势图。两组使用同一张角色参考图，未走 fal 或绑定付费。八张姿势原图均为 **1152×864**，MCP 均报告 `reference_count=2`、`references_verified=true` 和 `aspect_ratio_matched=true`；实际生成模型未披露（`model_version=undisclosed`）。随后从公开提交 [`832074b`](https://github.com/K-02-b/google-media-mcp/commit/832074bebfd8af5513e11f165b37932774320479) 安装 v1.2.0 `[pixel]` 回放真实任务 JSON；另行核对 `plan` 的参数和引用顺序，未重复生图。

**`chibi_32 topdown4 walk`：整体技术质检通过。** 对 104×78 网格而言，实测为 **11.08×**。三张原图分别经 `import --result`、`extract` 和 `assemble`，由 `S/E/N` 加逐帧镜像的 `W` 组成 256×128 RGBA 图集，共 32 帧（每帧 32×32）。`technicalPass=true`、`qc.pass=true`，退出码 0；空帧、触边和浮脚均为 0。最大上下起伏 2 px、头部中心偏移 1 px，头部像素变化 35.66%，仍有头部像素抖动提示，需要目检。

**`studio_64 iso8 walk`：已产出预览，整体技术质检不通过。** `S/SE/E/NE/N` 五张图对 180×135 网格而言为 **6.4×**，默认 `import` 拒绝并退出 2。对 `import` 和 `extract` 显式使用 `--allow-low-scale` 后，组装得到 512×512 透明 PNG（含三个镜像方向，共 64 帧），与直接运行固定版上游拆帧、组装的结果逐像素一致，均未稳定化或手工修图。上游组装报告 `qc.pass=true`，空帧、裁切均为 0，`floatingFootRows=[]`；最大上下起伏 3 px、颈部剪切 2 px、头部中心抖动 2 px、头部像素变化 33.81%。因未达 10×，v1.2.0 总体报告为 `technicalPass=false`，组装退出码 3。