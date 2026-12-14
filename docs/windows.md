# 原生 Windows 安装

需要 Python 3.11+；推荐 3.12。使用 Windows PowerShell 5.1 或 PowerShell 7，无需 WSL、Git Bash 或管理员权限。先解压 v1.5.0 的 ZIP，进入含 `scripts` 和 `dist` 的目录。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-windows.ps1 -WithPixel
```

省略 `-WithPixel` 可只安装基础 MCP。默认将 wheel 安装到 `%LOCALAPPDATA%\google-media-mcp\venv-1.5.0` 并运行离线 `doctor`。已存在的虚拟环境不会覆盖；用 `-InstallDir 'C:\工具 目录\gmm-venv'` 另选位置。首次安装需要访问 Python 包索引。

### Codex 和供应商

需要生图时，按 [Antigravity 官方说明](https://antigravity.google/docs/install) 安装 Windows CLI（[官方 PowerShell 安装脚本](https://antigravity.google/cli/install.ps1)）。MCP 先从 `PATH` 查找 `agy.exe`，再检查 `%LOCALAPPDATA%\agy\bin\agy.exe`；其他位置可用 `-AgyPath 'C:\工具\agy.exe'` 或 `GMM_AGY_PATH` 指定。先使用与 Codex 相同的 Windows 用户登录 agy。只用语音或离线角色功能可不装 agy。

首次安装时可加 `-InstallSkills -RegisterCodex`。前者只复制缺失 Skill，后者在发现同名 MCP 注册时拒绝覆盖；可用 `-McpName google_media_test` 安装并行测试项。先启动新会话，用 `google_tts_voices` 离线验证。也可手动注册：

```powershell
$GmmExe = Join-Path $env:LOCALAPPDATA 'google-media-mcp\venv-1.5.0\Scripts\google-media-mcp.exe'
codex mcp list
# 确认未注册同名项后执行：
codex mcp add google_media --env GMM_ALLOW_PAID_FALLBACK=false -- $GmmExe
& $GmmExe doctor
```

任务及默认输入、输出位于 `%LOCALAPPDATA%\google-media-mcp`，密钥默认位于 `%APPDATA%\codex-google-media`。自定义路径要同时传给在命令行运行的 CLI 和 Codex 的 MCP 配置。Windows 支持带中文和空格的文件名及绝对路径，例如 `C:\作品 目录\旁白.wav`；JSON 中反斜杠需写为 `\\`，也可用 `C:/作品 目录/旁白.wav`。避免设备名、盘符相对地址和仅有反斜杠的根相对地址。

如果启动 MCP 的客户端明确在断开时终止整棵 Windows 进程树，活动任务也会被中止；重连后从本地状态检查任务和产物，不要直接重发。普通的仅关闭 stdio 连接不会取消任务。

用 `& $GmmExe set-key google` 交互设置 Google 密钥；Windows 依赖用户目录 ACL，不检查 POSIX 模式位。不要把密钥放进共享目录。付费 fal 回退新安装默认关闭，Google 计费档位仍需自行核实。

### 可选：安装固定版像素姿势卡

在 PowerShell 中运行下面的命令；只下载和解压，目标已存在则停止。应用在使用姿势卡或运行上游工具前检查对应散列。也可解压到别处并显式传 `--upstream`。

```powershell
$GmmRevision = '8cacabad295844f3895642c331fbdcb8c5fbe552'
$GmmUpstream = Join-Path $env:LOCALAPPDATA 'codex-google-media\nb3-pixel-character-craft'
if (Test-Path -LiteralPath $GmmUpstream) { throw "已存在：$GmmUpstream" }
$GmmTemp = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))
$GmmArchive = Join-Path $GmmTemp.FullName 'nb3.zip'
Invoke-WebRequest -UseBasicParsing "https://github.com/cayden970207/nb3-pixel-character-craft/archive/$GmmRevision.zip" -OutFile $GmmArchive
Expand-Archive -LiteralPath $GmmArchive -DestinationPath $GmmTemp.FullName
New-Item -ItemType Directory -Path (Split-Path -Parent $GmmUpstream) -Force | Out-Null
Move-Item -LiteralPath (Join-Path $GmmTemp.FullName "nb3-pixel-character-craft-$GmmRevision") -Destination $GmmUpstream
```

如果两端都设置了 `XDG_DATA_HOME`，上游默认路径改用该目录下的 `codex-google-media\nb3-pixel-character-craft`。不要把用户素材或上游资产提交进本仓库。使用方法见[角色工作流](pixel-character.md)。