---
name: google-image
description: 使用 Google Media MCP 的 agy / Nano Banana 生图、改图或合成多张本地参考图，并按文件名或绝对路径保存。适用于用户选择 Google 生图或明确调用此技能。
---

# Google 生图

调用已安装的 `google_media` MCP 的 `google_image`。把描述传给 `prompt`，把用户指定的参考图按原顺序放进 `reference_images`，最多三张。只发送用户授权的图片。保留用户指定的 `aspect_ratio`。实际模型版本由 agy 选择。

- 单独文件名原样传入，先从默认输入目录查找，再查默认输出目录。完整路径须包含文件名，支持 `~/`。不要将单独文件名改写成当前项目路径。用户明确指向项目内文件时再解析为本机绝对路径。
- 指定输出用 `output_path`，例如 `封面.png` 或 `/home/me/作品/封面.webp`，支持 PNG、JPG、JPEG、WebP。省略则自动命名。`image_name` 是 agy 内部短名，与最终文件名分开。目标已存在时不要擅自删除或覆盖。
- `generate_image` 是旧客户端可调用但不公开列出的别名，新任务统一使用 `google_image`。不要附加 `size`、`model` 或其他未知参数。需要跨会话找回时使用非敏感 `idempotency_key`，也可在 `google_media_tasks` 查询；角色计划有 `plan_id`，整份参数原样提交，不加幂等键。
- 以返回的 `task_id` 调用 `google_media_task`，可设 `wait_seconds` 为 15–30。运行中继续查同一 ID。成功后给出 `result.path`。如果 `references_verified` 或 `aspect_ratio_matched` 为假，说明情况，避免重复扣额。

例如“参考 花.jpg 和 /home/me/海.png，做一张横版海报，存为 成品.png”对应 `reference_images=["花.jpg","/home/me/海.png"]`、`aspect_ratio="16:9"`、`output_path="成品.png"`。