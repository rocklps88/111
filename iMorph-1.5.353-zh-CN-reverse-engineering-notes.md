# iMorph Forever 1.5.353 简体中文化逆向记录

目标文件：用户提供的官方包 `iMorph-1.5.353(menu)[1.60.1.71309].zip`

## 已完成的二进制检查

- 已从 ZIP 解压并静态解析目标 `iMorph.dll`（864,472 bytes，PE32+ / x64）。
- 已确认 DLL 编译进 Dear ImGui 的 DirectX 12 / Win32 后端：可见字符串包括 `imgui_impl_dx12`、`imgui_impl_win32`。
- DLL 含 DXGI / D3D12 初始化路径标记：`D3D12CreateDevice`、`CreateCommandQueue`、`CreateCommandAllocator`、`CreateCommandList`、`CreateSwapChain`、`Present`。
- DLL 的 USER32 导入包括 `CreateWindowExA`、`SetWindowLongPtrA`、`CallWindowProcA`、`GetWindowTextW` 等；D3D12/DXGI 组件有动态加载标记。
- ImGui 字体名称线索只有 `ProggyClean.ttf, %dpx`。目标 DLL 的资源区未找到独立 CJK 字体资源，也未见独立中文语言文件。
- DLL 资源区的 LUA/101 和 LUA/102 分别与包内 `iMorphNet.lua`、`iMorphNet.toc` 完全一致。它们不是原生菜单文本的来源。
- DLL 导出表只包含一个导出：`unload`。没有发现 CodeView/PDB 路径记录（Debug Directory 是非 CodeView 类型条目），因此不能直接用配套 PDB 还原源码。
- 目标 DLL 的 UI 文案主要作为可读字符串存在于二进制中。已提取 129 条菜单/控件词条，见同仓库文件 `iMorph-1.5.353-ui-strings-zh-CN.json`。

## 重要结论

1. 目标版本原生菜单确实是 ImGui 绘制，不是依赖 iMorphNet Lua AddOn 的普通游戏内 Frame。
2. 单纯将英文字符串覆盖成 UTF-8 中文并不足够：内置 ProggyClean 默认字体不具备完整中文字符集，菜单还需要加载含中文 glyph 的字体。
3. ImGui 本身没有可由 `imgui.ini` 自动启用的通用翻译文件机制；`imgui.ini` 主要用于窗口/布局持久化，不能当作语言包。
4. 真正可用的补丁至少要解决两个问题：
   - 将目标 UI 控件传入 ImGui 的英文 label 安全重定向到 UTF-8 中文字符串，同时保留 `##` 隐藏 ID、`%d/%s` 格式占位符和控件语义；
   - 在 ImGui 首次构建/使用字体 atlas 之前，加入一个支持简体中文的字体及对应 glyph ranges。
5. 目前没有证据表明官方版本支持外置语言包、字体路径配置或通过修改 iMorphNet.lua 汉化原生菜单。

## 已尝试的源码定位

- GitHub 公共代码搜索没有找到与 Forever 1.5.353 这些独特菜单文案相匹配的公开源码。
- 找到的公开 iMorph-TBC 项目也采用 ImGui，但不是目标版本，不能把其源码直接用于 Forever 1.5.353。

## 下一阶段技术路线

1. 针对目标 DLL 的 `.rdata` 中 129 条 UI 字符串，定位所有代码交叉引用（xrefs）及传入 ImGui 的调用点。
2. 识别该 DLL 所使用的 ImGui 版本/关键结构布局，并定位 ImGui 字体 atlas 初始化位置。
3. 比较两种补丁方案：
   - 首选：独立加载的运行时补丁模块，在原 DLL 加载后修改目标 UI label 指针并在首帧前注入中文字体；
   - 备选：生成一个保留原始 DLL 备份、对副本做受控修改的版本专用补丁器。
4. 在确认 xrefs 和字体初始化点之前，不应生成或发布声称“可直接使用”的 DLL/补丁，以免导致游戏崩溃或界面不可用。

## 当前交付物状态

- `iMorph-1.5.353-ui-strings-zh-CN.json`：已提交，129 条提取词条及简体中文译文。仅是翻译素材，不是安装包。
- 旧文件 `iMorph-zh-CN-translation-draft.json`：较早的初步翻译草稿；新文件更准确。
- 尚未生成可安装补丁。原因是菜单 label 的机器码交叉引用和 ImGui 字体 atlas 初始化点尚未确认。


## 2026-12-06 progress: patch builder and automated verification

A Windows x64 patch-builder is now available at `tools/imorph_zhcn_patcher.py`; the self-contained Windows EXE package is built by GitHub Actions.

### Additional exact-build findings

- The native font initializer's Base85 pointer instruction is at file offset `0x4C204` (`LEA R11, [RIP+disp32]`). The original target points to byte `0xA6842`, i.e. two bytes into the embedded Base85 string at `0xA6840`. The native decoder's five-character groups are centered on this pointer.
- The glyph-range pointer instruction is at file offset `0x4C1C8` (`LEA R14, [RIP+disp32])); the original target is file offset `0xA9778`.
- The compressed font byte length is hard-coded at two verified call-site immediates, file offsets `0x4C1D8` and `0x4C2D6`. The patcher updates both to match the new STB-compressed font data.
- The patcher appends a read-only `.l10n` PE section containing the locally subsetted TrueType font, ImGui Base85 data, UTF-16 glyph-range pairs, and translated UTF-8 strings.
- String redirection is intentionally limited to candidate xrefs that pass instruction-byte, original-target-RVA, target-file-offset, and original-ASCII-string validation. Only `LEA` references are rewritten; `MOV` references are left untouched because they can be used for identifier comparisons or internal data reads.
- A further denylist preserves 20 possible internal identifiers/model-property names in English, including `modelId`, `spellVisualKitId`, `yaw`/`pitch`/`roll`, equipment token names, and spell-data field names. This avoids renaming keys that may be used by existing presets or internal lookups.
- The latest static build independently reads back each patched `LEA` reference and checks that it resolves to the intended new RVA and exact UTF-8 string bytes, including the trailing NUL.

### Automated build results

- Linux integration test completed successfully against the exact original ZIP: generated a patched ZIP and report, then removed the test output from the CI runner.
- Test report: 106 translated strings, 139 rewritten LEA references, 20 possible internal identifiers preserved in English, 413 glyphs in the font subset, and 144,336 bytes of STB-compressed font data.
- Windows x64 one-file EXE build and ZIP packaging completed successfully. The EXE package includes the translation dictionary and xref map; no font file is bundled.
- No live WoW client launch or in-game menu rendering test has been performed. The resulting patch must be backed up and tested by the user in the target client. If the menu fails to render or the DLL does not load, restore the original DLL.

Current downloadable Windows tool package is generated in the conversation attachment; the GitHub Actions artifact expires after 30 days.