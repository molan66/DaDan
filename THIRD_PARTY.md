# 第三方许可与发行状态

本次交付供项目所有者在现有电脑上进行验收。**公开发行审核尚未完成，当前不应将本交付包当作已获公开分发许可的发行版。** 本机验收说明描述当前交付范围与证据状态，不增加对 AGPL、LGPL 等许可证已经授予的权利的限制。向其他主体交付副本也可能构成许可证所称的 convey；“免费”“小范围”或“非公开”不会自动免除交付义务。

应用源码整体采用 **GNU AGPL version 3**，全文见 [LICENSE](LICENSE)。依赖库、文档、游戏素材和商标各自保留其许可，不因随应用打包而改为 AGPL。声明与来源见 [NOTICE.md](NOTICE.md)。

## 已收集的具体证据

- [licenses/INDEX.md](licenses/INDEX.md)：逐 distribution 的名称、版本、metadata 许可表达式、已复制许可文件数及全文入口。
- [licenses/SOURCES.json](licenses/SOURCES.json)：每个许可文件的原始 distribution RECORD 路径、来源类型、大小和 SHA256；上游补充材料的原始 URL、最终 URL、下载结果与 SHA256；Python 运行时版本；包内原生二进制文件名与大小快照。
- [licenses/packages/](licenses/packages/)：从当前虚拟环境全部 31 个已安装 distribution 中按原字节复制的 LICENSE、LICENCE、COPYING、NOTICE、AUTHORS、COPYRIGHT 及 LicenseRef 文本，保留其目录结构，包含 pip、setuptools、NumPy 内嵌组件的许可。
- [Python 3.14.7 许可](licenses/python-3.14.7/LICENSE.txt)：从实际解释器安装目录的 LICENSE.txt 原字节复制，包含 PSF 许可与其中所附的历史/第三方条款。
- [项目 AGPL 副本](licenses/project/AGPL-3.0.txt)：从本项目根目录的 LICENSE 原字节复制。
- [licenses/official/](licenses/official/)：来自 GNU、Qt 官方站点的补充 GNU 许可全文、Qt 许可文档证据，以及 Qt 官方仓库 v6.12.1 标签下的 LGPL-3.0-only 文本。它们与 wheel 自带许可分开保存。

SOURCES.json 只保存依赖与公共许可元数据，不复制个人目录、账号、游戏会话、激活记录、旧工程私有配置或密钥。包内文件清单是某次构建的快照，重打包后须重新核对。

## 主要组件与许可

| 组件 | 本机版本 | 已核实声明与处理 |
| --- | --- | --- |
| 应用与 sona 算法改写 | 项目当前源码 | AGPL-3.0。保留 sona 来源、改写说明和完整项目源码；原项目链接见 NOTICE。旧 5.x 算法授权范围还需独立确认。 |
| CPython | 3.14.7 | 保留实际解释器 LICENSE.txt 中的 PSF 及附带条款。原生扩展、OpenSSL、压缩库及 VC 运行库不能只凭 Python 主许可概括。 |
| PySide6 / Essentials / Addons / shiboken6 | 6.12.1 | Metadata：`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`。已安装 wheel 仅附 Commercial 文本，详见下节。 |
| PySide6_Pdf / PySide6_WebEngine | 6.12.1.140 | 同一 metadata 许可表达式；已安装环境纳入清单。当前打包意图排除其运行时，须以最终包确认，不据此推断 Chromium/PDFium 许可已清理。 |
| requests / websocket-client | 2.34.2 / 1.9.2 | Apache-2.0；保留完整许可、版权与 requests 自带 NOTICE。 |
| urllib3 / charset-normalizer | 2.8.0 / 3.5.3 | MIT；保留各自完整版权与许可。 |
| cryptography、cffi、pycparser | 50.0.1、2.1.1、3.0 | Ed25519 通过 cryptography 验签，安装包声明分别为 Apache-2.0 OR BSD-3-Clause、MIT-0、BSD-3-Clause。相关原文见清单。 |
| certifi | 2026.11.20 | MPL-2.0；保留许可，对实际交付的 MPL 覆盖文件及修改确认对应源码获取方式。 |
| idna / psutil | 3.22 / 7.2.2 | BSD-3-Clause；保留版权、条件和免责声明。 |
| NumPy | 2.5.5 | Metadata：`BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`；收集全部安装包许可。当前打包排除 NumPy，若改变打包范围需核对其原生库。 |
| Pillow | 13.0.0 | Metadata：MIT-CMU；完整许可已复制。当前打包排除 PIL，若改变范围需核对图像编解码器原生依赖。 |
| PyInstaller | 6.22.3 | GPL-2.0-or-later 与 bootloader 特别例外；COPYING.txt 同时说明运行时 hook/附加运行时模块采用 Apache-2.0。保留完整原文，不能只写“GPL”。 |
| pyinstaller-hooks-contrib | 2026.11 | 保留其 LICENSE 中对 hooks、runtime hooks 等不同部分的条款，不能从工具包名称推定运行时许可。 |
| 其余构建/测试依赖 | 见 INDEX | 环境清单保留完整许可，包括 packaging 的 Apache-2.0 OR BSD-2-Clause 双许可和工具内嵌依赖。进入最终包的部分仍须核对。 |

逐项版本与版权以 SOURCES.json 和所复制原文为准。这里的简表不替代任何完整许可证。

## Qt / PySide wheel 核实结果

对已安装的 PySide6、PySide6_Essentials、PySide6_Addons、PySide6_Pdf、PySide6_WebEngine 和 shiboken6 六个 distribution 遍历 RECORD 后，列出的许可文件各只有一个 `LicenseRef-Qt-Commercial.txt`。其实际内容要求持有有效商业 Qt 许可，并指向 Qt 条款页面。**本项目没有据此声称持有商业 Qt 许可，也没有把 Commercial 文本改写为开源许可。**

另一方面，这六个 distribution 的 metadata 明确给出 LGPL-3.0-only、GPL-2.0-only、GPL-3.0-only 三选一。Qt 官方的 [Qt Licensing](https://doc.qt.io/qt-6/licensing.html) 同时确认 Qt 的 LGPLv3 / GPLv3 与商业许可选择，并说明某些模块只提供 GPLv3。Qt for Python 的 [第三方许可页](https://doc.qt.io/qtforpython-6/licenses.html) 还要求按实际使用的第三方组件核对许可。另已从 [Qt 官方 pyside 仓库 v6.12.1](https://code.qt.io/cgit/pyside/pyside-setup.git/plain/LICENSES/LGPL-3.0-only.txt?h=v6.12.1) 获取完整 LGPLv3 文本。相关下载的 URL 与散列均已记录。

这些证据支持“上游提供开源许可途径”，但**不足以独立认证当前每个 Qt DLL、QML 插件、图像/TLS 插件及其内嵌第三方库均已满足分发义务**。单独补上 GNU 文本不会消除准确来源、版权清单、对应源码或安装信息方面的缺口。本次没有核验商业合同、wheel 的原始下载签名/散列及其与上游构建的对应关系，也没有修改这些二进制。

若准备按开源途径发行，应以能够确认适用的 **LGPLv3 或 GPLv3** 选项设计合规方案，并逐模块核实；不能把 metadata 中的 GPL-2.0-only 选项直接当作本 AGPLv3 组合程序的通用许可依据。GPLv3 与 AGPLv3 的组合条款、以及各部分保留的许可仍应分别遵守。

按 LGPLv3 途径至少需要核实：醒目的 Qt 使用及版权提示、GNU GPLv3 与 LGPLv3 全文、实际分发库的对应源码及修改说明、允许调试库修改的逆向工程，以及接收者能够使用接口兼容的修改版库。目录式动态 DLL 打包有助于可替换性，但文件布局本身不能证明已履行这些条款；应实际验证替换/重链接及必要安装信息。具体条件以所附 LGPLv3 §4 和 GPLv3 §6 原文为准。

Qt 官方提供 [第三方代码清单](https://doc.qt.io/qt-6/licenses-used-in-qt.html)，并从 Qt 6.8 起提供 [SPDX SBOM 信息](https://doc.qt.io/qt-6/sbom.html)。对最终 6.12.1 构建，应将相应 SBOM、模块归属、第三方许可/版权和实际打包文件逐件对齐。本次环境收集不能替代该工作。

## 应用源码、素材与尚未确认的发行义务

1. **AGPL 对应源码。** 对外提供可执行副本时应按适用条款向接收者提供完整、可修改、与该构建对应的源码、构建/安装脚本及许可声明，保留既有版权、改写日期和修改说明。应用源码压缩包本身不能证明已涵盖 Qt 等依赖应提供的对应源码。若未来以修改版提供远程网络交互，应另核对 AGPL §13 对相关交互用户的源码获取要求。
2. **sona 及旧 5.x 算法。** 本次确认当前模块头部保留 sona 仓库链接、上游文件名和 TypeScript→Python 改写说明。尚未独立确认实际借用的 sona 提交/版本、完整上游版权清单，也没有公开再分发/按 AGPL 授权旧 5.x 算法的独立书面证据。项目所有者表示旧算法已有授权；公开发行前仍应确认授权范围。不得把私有授权、激活记录或账号信息打入包作为证明。
3. **英雄头像与游戏标识。** 自 8.0.16 起，客户程序和源码包均不包含英雄头像。头像由用户本机的游戏客户端提供，保存在用户自己的缓存中。请勿将运行时缓存打包或上传。运行时读取、展示及缓存游戏素材仍须遵守相应的使用条件。公开发布前应确认游戏名称、商标、素材和第三方应用政策允许拟定用途。
4. **Qt 和其他原生组件。** 最终交付中的 Qt、Python 扩展、OpenSSL、图像编解码器、压缩库、字体、VC/Universal CRT 等需要准确的版本/版权/许可与可再分发来源核对。本次复制 Python distribution 许可不构成完整原生 SBOM；缺失部分应补齐许可、声明、对应源码/获取方案及所需安装信息。
5. **MPL/Apache 等条件。** 应按实际交付部分履行 MPL 覆盖文件的源码提供与修改标记，保留 Apache 许可和适用 NOTICE/修改声明，以及 MIT/BSD 等版权/免责声明。未修改且上游公开可获取的文件也应确认准确版本的获取位置，不能只保留泛用首页。
6. **文档证据副本。** 随附 Qt 官方文档 HTML 快照保留原版权与 GNU FDL 1.3 声明；同名 TXT 是本收集脚本进行的正文提取，未添加产品许可结论。GNU FDL 1.3 全文随附。公开再分发这些文档副本前还应核对对应文档许可义务，或仅保留必要的引用与链接。

在这些事项完成前，推荐保持本机试用/验收交付状态。此建议不将现有开源许可替换为“禁止再分发”条款，也不表示本机交付可以免除已经触发的许可义务。

## 复查与重现

在项目根目录使用该虚拟环境解释器运行：

```powershell
.\.venv\Scripts\python.exe .\tools\collect_licenses.py
.\.venv\Scripts\python.exe .\tools\collect_licenses.py --verify
```

默认重新收集本机已安装 distribution 许可，并沿用先前已下载的官方证据；不安装依赖，不访问旧项目，不发现个人文件。需要更新固定列表的上游补充材料时显式使用 `--fetch-official`。`--verify` 只读取，检查所有副本的 SHA256、与本机原文的字节一致性和 distribution 版本集合；它验证材料完整性，不验证发行法律条件。

打包时应把项目 LICENSE、NOTICE.md、THIRD_PARTY.md、整个 licenses 目录及与该可执行文件对应的应用源码/构建资料一同交付。依赖或打包范围改变后应重新收集并审查；本文件不会自动授权新增组件。
