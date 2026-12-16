<div align="center">

<img src="docs/ScopeLab.png" alt="ScopeLab" width="78">

# ScopeLab

**从示波器波形到一页分析报告**

Offline oscilloscope analysis for Windows · Python & PySide6 · 简体中文

[下载 Windows x64 便携版](https://github.com/Csssshhhh/ScopeLab/releases/latest) · [测量方法](docs/measurements.md) · [示例数据](example/demo.csv) · [反馈问题](https://github.com/Csssshhhh/ScopeLab/issues)

</div>

![ScopeLab 桌面版，双记录对比与单边幅度谱](docs/desktop.png)

ScopeLab 是一款开源桌面工具，面向需要反复处理示波器导出文件的实验人员、电子工程师和学生。比如改动一个滤波电路后，你可以把前后两次采集拖进工作台，在相同参数下对比有效值、谱峰和目标频带，最后导出可追溯的图表和数据。

**不需要登录，没有遥测。** 全部数值测量与报表在本机完成。内置示例使用合成数据，打开即可体验。

## 第一次使用

1. 从 [Releases](https://github.com/Csssshhhh/ScopeLab/releases/latest) 下载名称以 `windows-x64.zip` 结尾的文件。完整解压后运行 `ScopeLab.exe`，保留同级的 `_internal` 文件夹。无需安装 Python。Windows 包未做代码签名，可核对发行页 SHA-256。
2. 默认展示两组模拟波形。滚轮缩放、拖动平移、双击显示完整范围。按住 **Shift 拖动**，点击 **分析选区**，查看频谱和数值如何变化。按 **Esc** 恢复。
3. 用 **Ctrl+O** 打开随附的 `demo.csv`，确认时间列 s、电压列 V、数据首行为第 2 行。测得的峰峰值应为 **1.8 V**。打开 **单音与谐波**，确认基波 1000 Hz，可得到 **10% THD**。
4. 用 **Ctrl+B** 添加对比记录。点击 **全部指标** 查看 A、B、差值和相对变化。**Ctrl+E** 会在指定位置新建一个带时间戳的报告文件夹。

## 工作台

| 任务 | 功能 |
| --- | --- |
| 导入和检查 | CSV、TXT、TSV、XLSX 首表、MAT 等长向量。预览首行、列映射、单位与采样间隔，支持同表双通道或独立 A/B 文件 |
| 时域测量 | 双游标、峰峰值、平均值、总 RMS 与交流 RMS、周期、频率、脉宽、占空比、边沿与周期标准差 |
| 频域分析 | 5 种窗函数、单边 Vpk、dB、PSD、候选峰和带内 RMS |
| 信号处理 | 低通、高通、带通、带阻、陷波、滑动平均、中值滤波，参数模板可导入导出 |
| 单音分析 | 相干单音条件下估计 THD、SNR、SINAD、SFDR、基波增益及共用时间轴的相位差 |
| 批量任务 | 用 A 的映射与参数汇总同结构文件至 Excel，单独记录无法处理的文件 |
| 实验报告 | PDF、Word、PNG、SVG、Excel、CSV、JSON，附来源指纹、波形数据和分析参数 |

<details>
<summary>展开查看实际导出的报告（合成示例）</summary>

![白底双通道波形分析报告](docs/report.png)

</details>

### 数据边界

当前版本处理**离线、均匀采样的时域电压**，最多两条记录。请确认量纲、探头倍率、耦合方式、测量位置和带宽。已覆盖常规双列表、双行单位表头、计数器与增量、侧边元数据等构造样例。各品牌的实机格式尚待逐型号验证。暂不支持直接连接仪器、WFM / ISF 原厂二进制文件、实时触发和计量认证。

谱峰、噪声和谐波结论受采样条件影响。读数不足时部分字段显示 `—`。详见[测量定义、阈值与可复核样例](docs/measurements.md)。

### 分析助手和隐私

默认使用内置规则，可解释频谱、有效值及采集差异。自由问答需要另行配置本机 Ollama 与离线模型，在分析助手里勾选后输入模型名。发送前可预览请求，程序仅向 `127.0.0.1:11434` 提交确认后的问题及统计摘要，不提交原始波形、源文件名、路径和哈希。模型输出仅供复核，不能改写测量。导出物含原始文件名和测量数据，请自行选择分享范围。

## 从源码启动

推荐 Windows x64、Python 3.12。以下命令使用 PowerShell。

```powershell
git clone https://github.com/Csssshhhh/ScopeLab.git
Set-Location ScopeLab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

运行测试与构建 Windows 包。请在没有同名 `dist` 产物的工作目录构建。

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe build.py
```

构建脚本会运行打包的程序，校验示例导入、单音计算、批量处理和多格式导出，然后输出 ZIP 与 SHA-256。独立的早期命令行示例 `scope.py` 仅接受标准两列 CSV，生成图片还需另装 Matplotlib。

## 参与开发

- [records.py](records.py) 解析数据、校验时基和单位。[analysis_core.py](analysis_core.py) 与 [tones.py](tones.py) 负责数值计算。
- [app.py](app.py)、[charts.py](charts.py)、[dialogs.py](dialogs.py) 与 [skin.py](skin.py) 实现 Qt 工作台、原生交互图表和对话框。
- [reports.py](reports.py) 生成报告和可复核数据。[test_desktop.py](test_desktop.py) 覆盖导入、数值、界面操作、报告回读和异常分支。

欢迎提交新机型的适配、测试和改进建议。请在 Issue 中说明仪器型号、采集模式、预期读数和操作步骤。只附获准公开的匿名或合成样本，避免上传客户资料、专有数据和密钥。

## English

ScopeLab is a local Chinese-language Windows desktop workbench for uniformly sampled time–voltage traces. Inspect two captures side by side, select a measurement interval, compare FFT and PSD, apply digital filters and export reproducible reports. A deterministic numeric engine powers all measurements. Local Ollama explanations are optional. [Download the portable build](https://github.com/Csssshhhh/ScopeLab/releases/latest), extract the entire archive and run **ScopeLab.exe**.

## 许可证

ScopeLab 源码采用 [MIT](LICENSE)。第三方组件保留各自许可。便携包内含可替换的 Qt / PySide6 动态库及 [第三方说明](notices/README.txt)。
