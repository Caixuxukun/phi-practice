# Phigros Practice · iOS 4.0.5

> **云存档安全性未实测。** 成绩隔离已做本地自动化测试，尚未在真机完成手动同步、静默同步和回读的端到端验证。使用前建议备份现有存档。

选曲页 Mirror 右侧的 Practice 可开启分段练习，支持选择起止点、循环和变速。自定义谱面支持在应用 Documents 下按文件夹导入。插件将自定义谱面和原本未解锁谱面的成绩保存在容器的 `Library/PhiPractice/Records` 中。旧版写入的记录会保留。

## 本版更新（v4.0.5-private-records.3）

- 修复 Con::neC 开头双 Hold 命中后白屏的问题。带颜色事件的判定线会保留谱面指定的颜色。已做离屏测试，双接效果尚未在真机验证。
- 改进噪域渲染和 arc2phi 着色器兼容性。请使用本版配套的打包脚本和版本清单重新打包。
- 练习面板增加 `Export touches` 开关。开启后，触摸和对应的音符判定会写入 `Documents/Practice-Touches-*.jsonl`，Miss 会单独记录为空触摸。

## 本地打包

下载 Release 附件并解压，或克隆本仓库。在项目根目录使用 Python 3.11 或更高版本运行以下命令。准备自己的 Phigros iOS 4.0.5 明文 IPA，并将示例输入路径换成实际路径。

```sh
python -m pip install -r requirements.txt
python scripts/patch_ipa.py --ipa "Phigros-4.0.5.ipa" --out "Phigros-Practice.ipa"
```

工具会核对 UnityFramework 的 SHA-256，从输入包生成 Metal 模板，写入 tweak 并开启文件共享。请选择新的输出文件名。安装前请用自己的签名工具重签整个输出 IPA。本版 dylib 依赖打包脚本写入的调用点，单独导入 dylib 无法启用完整功能。

第三方组件的许可与声明见 `licenses/` 及 `tools/`。本项目为非官方玩家工具。
