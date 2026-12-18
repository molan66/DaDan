# 大蛋小助手：版权、来源与本机验收说明

应用源码整体按 [GNU Affero General Public License version 3](LICENSE) 提供。各原始作者保留各自版权；第三方依赖、游戏素材、商标与文档保留各自许可。本通知不能替代任何第三方许可，完整清单见 [THIRD_PARTY.md](THIRD_PARTY.md)、[licenses/INDEX.md](licenses/INDEX.md) 和 [licenses/SOURCES.json](licenses/SOURCES.json)。

本次为用户既有电脑上的试用与验收交付，**未完成公开发行审核**。这项交付状态说明不缩减开源许可证授予的使用、修改、获取源码或再分发权利。将任何副本交付给其他主体仍可能触发相应许可证义务。

## 算法来源

队友战力与海克斯评分算法保留并改写自 **sona**：

- 官方仓库：[WJZ-P/sona](https://github.com/WJZ-P/sona)，上游许可为 AGPL-3.0。
- 当前应用模块：[dadan/rating/strength_score.py](dadan/rating/strength_score.py)。
- 模块头部列明上游 `src/lib/player-strength-score.ts`、`src/lib/hex-mayhem-score.ts`、`src/lib/features.ts`；改写包括 TypeScript→Python、数据输入和展示方式的调整。原算法常量与阈值来源应继续保留标注。
- 实际使用的上游提交/版本及完整版权清单尚未独立核验，公开发行前应补全，不以当前仓库最新状态替代实际来源。

旧 5.x 项目的授权算法按项目所有者已提供的授权用于本次重写。旧项目、原作者及其版权不因改写而消失；当前没有把该私有授权自动解释为对外发布或任意再许可。公开发行前应确认允许的授权范围，并保留适当且不含个人信息的来源说明。

## Qt、Python 与其他依赖

本应用使用 Python、Qt for Python（PySide6 / Shiboken）和 Qt。感谢其原作者及贡献者。当前解释器为 Python 3.14.7，主要 Qt for Python 分发包版本为 6.12.1；完整环境版本与逐文件声明见许可证目录。

Qt for Python 分发包 metadata 提供 LGPLv3 / GPLv2 / GPLv3 选择，但当前 wheel 附带的许可文件只有 Qt Commercial 文本。商业文本已按原样保留，**不构成本项目持有 Qt 商业许可的声明**。GNU 官方补充文本、Qt 官方许可页和版本标签文本分别随附；最终 Qt 模块、内嵌第三方组件、对应源码和替换/重链接义务尚未完成逐项核实。

PyInstaller bootloader 的 GPL 特别例外、运行时 hook 的 Apache 条款、requests 的 NOTICE、各依赖的原始版权与免责声明随原文保留。第三方声明不能删减为单一的“AGPL”或“MIT”。

## 游戏素材与标识

自 8.0.16 起，正式版与配套源码均不随附英雄头像。运行时从已连接的本机游戏客户端读取并缓存头像。游戏名称、标识、头像及其他游戏素材的权利归相应权利人。应用源码许可不授予游戏素材的公开发行或商用权利，也不表示本项目获得 Riot Games 或其关联方背书。

公开发布前应核实素材、标识、相关官方政策和旧算法授权，完成原生依赖许可审查，提供与发行构建匹配的完整对应源码及必要安装资料。

## 资料与免责声明

本次许可收集只复制已安装公开分发包的许可、项目公开许可和固定官方来源材料。没有复制旧项目的私有激活记录、个人账号、会话凭据或私钥。第三方许可的精确条款以各原文为准。

本软件按适用许可证规定的“按原样”方式提供，无相应许可证所排除的担保。测试结果与本机验收不等同于公开发行许可结论。
