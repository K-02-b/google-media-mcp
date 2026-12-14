# 用 Google Media MCP 制作像素角色

`google-media-mcp pixel` 是离线 CLI。支持 `studio_64`（默认）、`chibi_32`、`cozy_48` 的 `iso8` / `topdown4` 单次两行四列（8 帧）`walk`、`run`、`idle`。角色图由你提供；CLI 不生图、不访问网络、不初始化 MCP 数据目录。Codex 可按你的明确确认将单方向的计划交给现有 `google_image`，本地导入也可完全跳过 MCP。

## 安装

在源码根目录执行 `uv sync --locked --extra pixel`，或在自己的虚拟环境中执行 `python -m pip install 'dist/google_media_mcp-1.5.0-py3-none-any.whl[pixel]'`。`pixel` extra 给 2×4 卡的拆帧和组装提供 NumPy，不是基础 MCP、像素导出或 HD 子命令的必装依赖。Windows 用户可按 [PowerShell 指南](windows.md) 安装依赖和布置姿势卡。

需要始终使用 [nb3-pixel-character-craft 固定版本](https://github.com/cayden970207/nb3-pixel-character-craft/tree/8cacabad295844f3895642c331fbdcb8c5fbe552)。单独下载该版本的 [ZIP](https://github.com/cayden970207/nb3-pixel-character-craft/archive/8cacabad295844f3895642c331fbdcb8c5fbe552.zip) 并解压，或用 Git 独立检出。保留 `LICENSE`、原始工具和姿势卡目录结构，将含 `LICENSE` 的目录放到 `${XDG_DATA_HOME:-$HOME/.local/share}/codex-google-media/nb3-pixel-character-craft`，或每次用 `--upstream /path/to/nb3` 指定。CLI 按内置 SHA-256 核对该体型的全部单次姿势卡、许可证和实际运行的上游脚本；不要求 `.git`，不下载、不修改上游。请勿把上游目录放进要公开提交的项目。

安装可选 Codex Skill（源码或本项目 ZIP 根目录执行）：

```bash
pixel_skill_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$pixel_skill_dir"
cp -Rn skills/google-pixel-character "$pixel_skill_dir/"
```

重开 Codex 会话。需要生图时另按 [README](../README.md) 安装和注册现有 MCP。只处理原图时不需要登录 agy 或安装 Skill。`heroic_128` 的 `h0/h1`、NPC 动作、自定义卡、Starter 换装和上游 Viewer 不在适配范围内，参见上游独立文档。

## 先做一个方向

在 Codex 中优先用 MCP：`google_pixel` 支持 `plan/import/extract/assemble/export`，`google_pixel_hd` 支持 `plan/import/render/assemble`。两者共用 `project`、`perspective`、`archetype`（默认 `studio_64`）、`cycle`（默认 `walk`）和可选 `upstream`。`project` 是绝对项目路径，或 `GMM_DATA_DIR/pixel-projects` 下的单独项目名。参数组合由 schema 按 action 限定，所有角色工具都离线。

例如 `google_pixel(action="plan", project="hero", perspective="iso8", direction="SE", ref1="hero.png")`。仅在用户确认后把返回对象原样传给 `google_image`（包括 `plan_id`），查询任务成功后用 `google_pixel(action="import", project="hero", perspective="iso8", direction="SE", task_id="…")`。HD 做法相同，但 `plan`、`import` 和 `render` 需要 `frame`，`render` 和 `assemble` 需要 `size`。`export` 使用 `size` 或整数 `scale`，可选单个方向和帧；CLI 支持重复指定多个。验收时看 `technicalPass` 和视觉质量，MCP 不会因为 QC 不通过而丢弃预览报告。

每个项目方向（HD 为方向和帧）绑定一份计划，固定提示、引用顺序、角色和姿势卡散列；如需更换，用独立项目。导入核对本机任务、绑定的槽位、预处理前后参考图记录和最终文件 SHA-256。CLI 的 `--task-id` 和 `--result` 同样要求真实本机记录，并与 MCP 使用同一 `GMM_DATA_DIR`；历史任务或外部原图走显式 `--raw`，标为未绑定。计划自带幂等身份，失败先检查原任务和产物，不要自动重发。以下为相同流程的 CLI 示例。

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

## 像素模式：批量导出透明单帧

已有 `pixel assemble` 图集即可离线导出，无需上游依赖目录或模型。默认导出所有方向和帧，也可重复使用 `--direction` 或 `--frame` 选子集（帧号 1–8）。

```bash
"$pixel_cli" pixel export "${pixel_args[@]}" --size 512
"$pixel_cli" pixel export "${pixel_args[@]}" --size 1024
"$pixel_cli" pixel export "${pixel_args[@]}" --scale 4 --direction SE --frame 1
```

结果如 `exports/512px/S/01.png`，附带 `manifest.json`，包括源图集及其 SHA-256、原 QC、缩放锚点和 FPS。`--scale` 为正整数且限制边长 4096；指定精确尺寸时，cozy_48 到 512/1024 即使不是整数倍仍使用最近邻，像素块宽度可能不等。不会补充细节或把预览变成合格源图。原 QC 失败时照常保存预览，退出 3。不会覆盖已有导出目录。

## HD 模式：逐帧生成并离线整理

HD 同样支持三体型、两视角和 `walk`/`run`/`idle`。先定稿一张清晰、细节足够的高清角色图，所有帧复用同一张图，避免画风、比例或服饰漂移。先做一张试片，确认角色、动作和实际分辨率；不要默认跑整套。已有合适的 1:1 原图则直接导入，CLI 不会扣生图额度。

```bash
"$pixel_cli" pixel hd-plan "${pixel_args[@]}" --direction SE --frame 1 --ref1 /绝对路径/hero-hd.png
# 用户批准后，才把输出 JSON 传给现有 google_image，完成后保存 google_media_task JSON。
"$pixel_cli" pixel hd-import "${pixel_args[@]}" --direction SE --frame 1 --result /绝对路径/task.json
"$pixel_cli" pixel hd-render "${pixel_args[@]}" --direction SE --frame 1 --size 512
"$pixel_cli" pixel hd-render "${pixel_args[@]}" --direction SE --frame 1 --size 1024
```

`hd-plan` 从固定版本已校验的姿势卡裁出指定帧（上排 1–4、下排 5–8），不拉伸，原样居中铺在品红色方形底上。输出 JSON 请求 `1:1`，参考按 `[定稿角色图, 单帧姿势图]` 传入，不发送尺寸或指定生成模型。`--ref1` 和 `hd-import --raw` 可用本机绝对路径或单独文件名；单独文件名按 MCP 规则先查默认输入，再查默认输出。若 Codex shell 和 MCP 的 `GMM_DATA_DIR`、`GMM_INPUT_DIR` 或 `GMM_OUTPUT_DIR` 设置不同，用 `google_media_status` 查询 MCP 目录后传绝对路径，或先让两侧设置一致。`--result` 接收完整成功任务 JSON 或内部 `result`，检查双参考验证、比例和实际尺寸；未提供时可用 `--raw`，或让 `hd-import` 读取计划中的 `hd/incoming/SE_01.png`，此时参考验证记为未知。

原始字节保存到 `hd/raw/SE_01/original`。渲染默认将纯品红背景变透明，并只在贴近键色的 4 像素轮廓带内抑制溢色：靠近轮廓的两像素修正最强，向内递减；红蓝必须同时明显高于绿，不改变前景内部或已有透明 PNG 的颜色、遮罩。随后等比缩放且不放大前景，保持边距，并将前景下边界与固定脚底锚点对齐。单帧结果如 `hd/frames/512/SE_01/frame.png`，同目录 `qc.json` 记录原尺寸、边界、实际缩放及质检。可用 `--background 00ff00` 换背景键色或 `--background none` 保留已有透明度；`--tolerance 0..64` 调整去色范围。轮廓本身是品红或背景不均时，建议分别在浅、深底上目检。

例如 768×768 原图可无放大输出 512，但导出的 1024 即使只是透明留边也不算原生 1024。QC 分别报告 `nativeCanvasResolutionMet`、`sourceForegroundSize`、`foregroundResolutionMet` 和 `foregroundScale`。前景至少需达到可用角色高度的一半，且宽度不小于目标边长的 10%；1024 画布内仅 67×110 的角色不通过。`--allow-upscale` 仅供预览。CLI 技术 QC 不通过时保留诊断文件并退出 3。满足尺寸检查也不代表角色有足够细节，仍需目检。原图、渲染和图集不覆盖；旧渲染的 QC 不会自动更新，可用保留的原图在新项目离线重查。

只要单帧不需要跑整套。全套按已批准的范围串行调用：`iso8` 5 个源方向 × 8 帧，最多 40 次；`topdown4` 3 个源方向 × 8 帧，最多 24 次（均不含新角色图）。逐张等原任务完成，先导入再做下一帧，绝不自动重发。所有源方向的 8 帧已针对同一尺寸渲染后运行：

```bash
"$pixel_cli" pixel hd-assemble "${pixel_args[@]}" --size 1024
```

组装沿用像素模式行序，自动逐帧镜像，不反转时间顺序。图集和带单帧矩形坐标、FPS、锚点及来源 QC 的 `manifest.json` 位于 `hd/atlases/1024/`。`iso8` 的 1024 图集为 8192×8192，RGBA 画布本身约 256 MiB，另需编码缓冲和单帧内存；内存或引擎纹理尺寸受限时，选 512 或直接使用单帧。HD QC 不判断姿势是否正确，也不替代动画目检。

## 许可证与验证

本项目是 AGPL-3.0-only；上游独立依赖按[上游许可证](https://github.com/cayden970207/nb3-pixel-character-craft/blob/8cacabad295844f3895642c331fbdcb8c5fbe552/LICENSE) 分别许可：`tools/` 为 MIT，`mannequins/` 姿势卡为 CC0-1.0。上游文件、生成图和 `starters/` 都不随本项目源码、wheel 或 ZIP 再分发；`starters/` 未在该固定版本许可证的资产清单中明确授权再分发。

GitHub Actions 固定上游版本，用 CC0 卡作为可重复的离线输入跑 `studio_64` 两种视角的完整导入、拆帧、逐帧镜像和 QC。这不是生图质量测试。实测见下文，仓库不含原图或角色资产。

### 真实生图记录

用原已部署的 Google Media MCP v1.1.0 经 agy（`useG1Credits=false`）和定制提示完成 9 次真实生图：一张 1024×1024 原创角色参考图、五张 `studio_64` 姿势图、三张 `chibi_32` 姿势图。两组使用同一张角色参考图，未走 fal 或绑定付费。八张姿势原图均为 **1152×864**，MCP 均报告 `reference_count=2`、`references_verified=true` 和 `aspect_ratio_matched=true`；实际生成模型未披露（`model_version=undisclosed`）。随后从公开提交 [`832074b`](https://github.com/K-02-b/google-media-mcp/commit/832074bebfd8af5513e11f165b37932774320479) 安装 v1.2.0 `[pixel]` 回放真实任务 JSON；另行核对 `plan` 的参数和引用顺序，未重复生图。

**`chibi_32 topdown4 walk`：整体技术质检通过。** 对 104×78 网格而言，实测为 **11.08×**。三张原图分别经 `import --result`、`extract` 和 `assemble`，由 `S/E/N` 加逐帧镜像的 `W` 组成 256×128 RGBA 图集，共 32 帧（每帧 32×32）。`technicalPass=true`、`qc.pass=true`，退出码 0；空帧、触边和浮脚均为 0。最大上下起伏 2 px、头部中心偏移 1 px，头部像素变化 35.66%，仍有头部像素抖动提示，需要目检。

**`studio_64 iso8 walk`：已产出预览，整体技术质检不通过。** `S/SE/E/NE/N` 五张图对 180×135 网格而言为 **6.4×**，默认 `import` 拒绝并退出 2。对 `import` 和 `extract` 显式使用 `--allow-low-scale` 后，组装得到 512×512 透明 PNG（含三个镜像方向，共 64 帧），与直接运行固定版上游拆帧、组装的结果逐像素一致，均未稳定化或手工修图。上游组装报告 `qc.pass=true`，空帧、裁切均为 0，`floatingFootRows=[]`；最大上下起伏 3 px、颈部剪切 2 px、头部中心抖动 2 px、头部像素变化 33.81%。因未达 10×，v1.2.0 总体报告为 `technicalPass=false`，组装退出码 3。

### HD 两帧试片

用已有 v1.2.0 MCP 的 `google_image` 和 agy 订阅路径（`useG1Credits=false`），以相同的裁切规则制作 `studio_64 iso8 walk` 的东南向第 1、5 帧姿势图（804×804、816×816）。首次请求返回 503，确认没有产物后手动重试。两张成图原始尺寸均为 **1024×1024**，双参考顺序均已验证，`aspect_ratio_matched=true`。第 1 帧参考原像素角色图；第 5 帧复用高清第 1 帧作为角色参考。两张图内角色可见区域分别约高 920、877 px，发型和服装配色接近，姿势有变化。这只验证两帧生成，不代表完整动画通过，也不保证后续输出尺寸。

从公开提交 [`105d75b`](https://github.com/K-02-b/google-media-mcp/commit/105d75b30a410dbd9c32108ec205e099e533fa18) 安装回放时，`hd-plan` 的两张姿势图和实测输入逐像素一致，两张原图的导入、渲染均通过；输出角色高 433 px（512 帧，锚点 `(256,464)`）和 867 px（1024 帧，锚点 `(512,928)`）。重复规划已有原图和缺帧组装均被拒绝。首版去洋红在深底上仍有细边，因此改进了轮廓去色。已有渲染不会随版本升级覆盖；复测可把同一原图（或原 MCP JSON）导入新项目再渲染，两种尺寸都不需要重新生图。

另做了两项离线验证：从旧 64 px 图集导出两种尺寸共 128 张 PNG，逐像素符合最近邻并保留源 `technicalPass=false`；用 40 张不同的合成方向帧组装 4096×4096 和 8192×8192 图集，两张图的全部 64 格都逐像素验证了帧序与镜像。合成帧是放大的旧动作单元，只验证组装，不作为原生高清或真实动画的证据。