iMorph Forever 1.5.340 China 简体中文补丁工具
目标版本：WoW Forever 1.60.1.71309 / iMorph 1.5.340 China

使用步骤
1. 将 iMorph-China-zh-CN-Patcher.exe 和原始 iMorph-1.5.340(menu)[China 1.60.1.71309].zip 放在同一个文件夹。
2. 双击运行补丁工具。若未自动找到原始 ZIP，会弹出文件选择窗口。
3. 工具会从本机 Windows 字体目录选择支持简体中文的 TrueType 字体（优先 Microsoft YaHei）。
4. 生成带 -zh-CN-patched 后缀的新 ZIP。
5. 先备份游戏目录中的原始 iMorph.dll，再将补丁 ZIP 内文件覆盖到原 iMorph 安装目录。

字体和隐私
- EXE 不包含字体文件。
- 字体从运行工具的 Windows 电脑本机读取，只把所需字形子集嵌入输出 DLL。
- 工具不会上传源字体、游戏文件或生成的 DLL。

重要说明
- 本工具只针对 iMorph 1.5.340 China / WoW Forever 1.60.1.71309。
- 工具会严格校验 DLL 大小、China 版字体指令、字体压缩数据、Base85 数据、UI 字符串引用和新增 PE 节。
- 不要将本工具用于 1.5.353 或其他 iMorph DLL。
- 当前已完成静态构建和回读验证；尚未在 WoW 游戏内完成运行时验证。
- 如果游戏更新、DLL 校验失败、菜单异常或客户端崩溃，请恢复备份的原始 DLL。
