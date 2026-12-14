---
name: google-tts
description: 使用 Google Media MCP 的 Gemini 语音合成朗读文本、制作 Charon 或其他预置音色的旁白，按本机文件名或完整路径保存 WAV。适用于用户选择 Google TTS 或明确调用此技能。
---

# Google 语音

调用 `google_media` MCP 的 `google_tts`。将用户指定的朗读正文原样放入 `text`，语速、语言和情绪放到 `style`。未选音色时使用 Charon。可用 `google_tts_voices` 离线查音色。正文最多 4000 字符，风格最多 300 字符。

- `output_path` 支持单独文件名 `旁白.wav`、完整路径 `/home/me/作品/旁白.wav` 或 `~/作品/旁白.wav`。文件名原样传入，默认保存到服务输出目录，省略自动命名。目标已存在时不要擅自覆盖。
- 每次先用 Google，其计费档位未知。用户只允许免费或明确禁止付费时必须传 `allow_paid_fallback: false`；不能确认 Google 项目免费时先说明，不承诺无费用。用户已授权 fal 自动回退时可传 `true`，或遵循已获授权的本机 `GMM_ALLOW_PAID_FALLBACK=true` 默认；仅明确 Google 限额 429 且 fal 已配置时才发送正文、音色和风格并可能计费。没有授权不要启用；显式 `false` 总是优先。
- 只提交一次。用 `google_media_task` 查询同一个 `task_id`，可设 `wait_seconds` 为 15–30。报告 `result.path`、音色和渠道。若返回 `estimated_usd`，注明是预估费用。不要因超时或排队重复提交。