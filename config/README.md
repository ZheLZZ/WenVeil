# 本地模型配置

开发环境点击网页中的“保存模型配置”后，会在本目录生成
`model_config.local.json`。该文件已通过项目根目录的 `.gitignore` 排除，
不会被提交到 GitHub。

默认不会保存 API Key。只有用户主动勾选“同时保存 API Key”后，密钥才会
以明文写入本机配置文件。打包版默认将配置保存到
`%LOCALAPPDATA%\WenVeil\model_config.local.json`，因此重新构建或替换程序目录
不会丢失配置。
