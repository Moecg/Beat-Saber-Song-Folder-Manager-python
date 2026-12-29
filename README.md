# Beat Saber 曲包管理器 · Python 版 

在 Windows 上整理 Beat Saber 自定义歌曲，管理 [SongCore](https://github.com/Kylemc1413/SongCore) 曲包，导出歌单和收藏。歌曲可以留在原来的文件夹里。

**Windows 10 / 11 x64** · 简体中文 · Python 3.12 + PySide6

从本仓库的 **Releases** 下载，双击即可使用，无需安装 Python。

![曲包管理器主界面，顶部可切换自动扫描，左下角显示扫描进度](docs/images/preview.png)

## 开始使用

| 使用场景 | 选择模式 | 保存位置 |
| --- | --- | --- |
| 在 PC 版游戏中显示曲包 | PC 游戏 | 游戏目录下的 `UserData/SongCore/folders.xml` |
| 整理本地歌曲，或为 Quest 准备歌单 | 本地 / Quest | `%LOCALAPPDATA%\BSSFM-Python\folders.xml` |

### 将曲包添加到 PC 游戏

1. 安装 SongCore，启动一次游戏后退出。管理器会尝试检测 Steam 和 Oculus 的游戏目录，也可以手动选择目录或拖入 `Beat Saber.exe`。
2. 将已解压的曲包文件夹拖入窗口。每首歌曲应有独立的子目录，例如 `我的曲包/歌曲 A/Info.dat`。
3. 选择曲包，调整名称、顺序和封面。可以设为独立曲包，也可以合并到自定义歌曲或练习曲包。
4. 点击「保存列表」，再启动游戏。请保留列表中曲包引用的歌曲目录和自选图片。

「SongCore 已安装」表示已找到插件及配置文件。管理器会提示插件待启用、缺少配置或最近游戏日志中的配置读取错误。实际加载情况请在游戏内确认。

如果 Windows 暂时阻止替换配置文件或移动导出的收藏目录，程序会短暂等待，最多重试三次。每次替换配置前都会检查原文件，发现其他程序已修改它时会停止保存并提示重新载入。

**恢复配置**　覆盖已有配置前，管理器会将旧文件备份至 `UserData/SongCore/Backups/`。恢复时先退出游戏和管理器，另存当前配置，再将所需备份复制回上级目录并命名为 `folders.xml`。

### 自动扫描与按需读取

窗口顶部的「自动扫描」默认开启。启动时先显示曲包列表和封面，再从当前曲包开始在后台逐个读取歌曲。左下角显示扫描进度。扫描期间可以继续编辑和保存列表，点击其他曲包会优先读取它。

关闭「自动扫描」后，已读取的明细会保留到本次退出。点击曲包、点击「查看歌曲明细」或输入搜索词即可按需读取。重新开启后会继续读取剩余曲包。开关状态会自动保存，PC 游戏和本地模式共用这一设置。

歌曲文件有变化时，按 F5 刷新当前曲包。浏览时只解析 `Info.dat` 并检查相关文件是否存在。可以直接导出尚未点开的曲包，程序会在导出时读取谱面并计算歌曲 ID。

### 批量移除曲包

在左侧按住 Ctrl 点选多个曲包，按住 Shift 连选，或点击「全选」。选中的行会以浅绿色高亮，「移除」按钮显示选中数量。单击一行即可恢复单选。

点击「移除」或在曲包列表中按 Delete，核对曲包名称和数量。**默认仅从列表移除，保留所有文件。** 下面两个选项可以单独勾选，每次打开时都默认关闭。

- **同时删除封面文件**　包括已保存的自动封面或自选的 JPG、PNG 原图。当前列表中其他曲包仍在使用的封面会保留。
- **同时删除歌曲文件**　红色选项会将已识别的歌曲文件夹及其中的音频、谱面和其他文件移至回收站。曲包根目录、未识别的目录、ZIP 以及包含子目录或链接的歌曲文件夹会保留。

选择清理文件后，点击「保存列表」会再次确认数量。点击「显示详情」可核对路径和跳过原因。「保存并清理」会先保存列表，成功后再将文件移至回收站。「仅保存列表」会保留全部文件。「取消」会返回编辑界面。

仅清理 Windows 本机固定磁盘上的文件。放弃更改或保存失败都不会清理文件。配置备份只包含曲包列表，已移至回收站的文件需单独还原。

[查看移除选项](docs/images/preview-remove.png) · [查看保存确认窗口](docs/images/preview-confirm.png)

### 封面与歌曲

<img src="docs/images/cover-preview.png" alt="自动生成的萌新包封面" width="144" align="right">

- 「自动」会按曲包名生成 512 × 512 的红蓝渐变封面，白字居中，无水印。也可以拖入 JPG 或 PNG 图片。
- PC 模式下，自动封面直接保存到游戏目录下的 `UserData/Beat-Saber-Song-Folder-Manager/`。
- 支持按歌名、艺术家、谱师搜索。双击歌曲打开所在目录。悬停可查看跳过原因，导出歌单后还可以查看歌曲 ID。

<br clear="right">

### 导出歌单和收藏

- **导出歌单**　导出当前曲包或全部曲包，每个有效曲包生成一份 `.bplist`。歌单包含曲目索引和封面，音频和谱面需另行保留。PC 端可配合 [PlaylistManager](https://github.com/rithik-b/PlaylistManager/blob/master/Guides/GettingStarted.md) 使用。
- **导出收藏**　点击按钮或拖入 `PlayerData.dat`，程序会读取并合并各本地玩家收藏的自定义歌曲，自动去重。可同时复制本地匹配到的歌曲文件，缺失歌曲的 ID 仍保留在歌单中。遇到同名输出时自动编号。
- **本地 / Quest**　在电脑上整理曲包并导出歌单，再将歌单和需要的歌曲分别复制到设备。导出 Quest 收藏时，先将存档从设备复制到电脑。

| 存档 | 常用路径 |
| --- | --- |
| PC | `%USERPROFILE%\AppData\LocalLow\Hyperbolic Magnetism\Beat Saber\PlayerData.dat` |
| Quest | `Android/data/com.beatgames.beatsaber/files/PlayerData.dat` |

支持常用的 v2、v3 和 v4 谱面。导出时按 [SongCore 的文件顺序](https://github.com/Kylemc1413/SongCore/blob/6033363ea10ca5eec705a1d1ab93d966e74db235/source/SongCore/Utilities/Hashing.cs) 计算歌曲 ID，同一曲包内相同 ID 只导出一次。因此，导出的歌曲数可能少于浏览时显示的歌曲文件夹数。导出前请解压 ZIP。扫描不检查音频解码或谱面玩法。

## 快捷键

| 按键 | 操作 | 按键 | 操作 |
| --- | --- | --- | --- |
| Ctrl+O | 添加曲包 | Ctrl+F | 搜索歌曲 |
| Ctrl+S | 保存列表 | F5 | 重新扫描当前曲包 |
| Ctrl+E | 导出歌单 | F1 | 打开帮助 |
| Ctrl+A | 全选曲包（焦点在曲包列表时） | Delete | 移除选中曲包（焦点在曲包列表时） |

## 从源码运行

在 Windows 上使用 Python 3.12 x64。在仓库根目录打开 PowerShell，执行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

可在 `main.py` 后加 `--local` 进入本地模式，或加 `--game "D:\SteamLibrary\steamapps\common\Beat Saber"` 指定游戏目录。

## 测试与打包

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe main.py --self-test
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe build.py
.\BSSFM-1.1.8-Fast.exe --self-test
```

[构建脚本](build.py) 使用 [PyInstaller 配置](BSSFM.spec)，默认在仓库根目录生成快速扫描版 EXE 和 `BSSFM-Python-source.zip`。程序内的「使用帮助 → 导出源码」也可以取出对应源码。中间文件放在 `temp/`。

[自动化测试](tests/) 和自检使用临时游戏目录、模拟存档与合成谱面，无需连接游戏或设备。自检成功时退出码为 0。真实 PC 游戏和 Quest 设备上的加载效果仍需实机验证。

## 来源与许可

本项目基于 **WGzeyu** 的 [Beat Saber Song Folder Manager](https://github.com/WGzeyu/Beat-Saber-Song-Folder-Manager/tree/9e3f78a25ec18d42022d2a1e314e63d3419badbc) 重写，采用 [GNU AGPL v3](LICENSE)。项目不包含游戏、模组或歌曲文件。构建依赖及许可说明见 [第三方声明](third_party/NOTICE.txt)。

![moecg-bssfm](https://count.getloli.com/@:moecg-bssfm)
