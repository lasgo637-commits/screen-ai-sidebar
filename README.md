# 屏识 AI（Screen AI Sidebar v2.1）

<p align="center">
  <img src="assets/demo.gif" alt="屏识 AI 实机演示" width="640" />
</p>

一个开源、高颜值的 Windows 桌面一键识屏侧边栏工具（BYOK — 自备任意厂家 API 密钥即可使用）。支持全局快捷键、剪贴板 `Ctrl+V` 贴图、框选放大镜与红圈标注，原生调用多模态视觉模型**逐字流式返回**结构化中文回答（含思维链折叠、表格与数学公式美化），并支持一键导出 Markdown 笔记。

## 核心特性

- **多厂家 AI 自由切换（本机 DPAPI 加密保存密钥）**：
  - 支持 **Google Gemini**、**OpenAI**、**Anthropic Claude**、**智谱清言 (GLM-4V)**、**通义千问 (Qwen-VL)**、**硅基流动 (SiliconFlow)**、**OpenRouter**、**本地 Ollama（免 Key）** 以及任意 **自定义 OpenAI 兼容接口**（OneAPI / NewAPI / vLLM 等）。
  - 点击顶部 `厂商 · 模型` 徽章可**一键秒切模型或服务商**；在设置弹窗点击 **`🔄 获取`** 可自动拉取当前接口可用模型列表。
- **多种极速识屏与标注方式**：
  - `Alt + Q` **框选识屏**（带高精度十字辅助线 + **4× 像素放大镜**，按 `Enter` 识别全屏，`Esc`/右键取消）
  - `Alt + S` **一键识屏**（直接抓取当前活动窗口或整个主屏幕）
  - `Ctrl + V` / `🖼 贴图` **剪贴板 & 本地图片识别**（复制微信/浏览器图片后直接在侧边栏按下 `Ctrl+V` 立即识图；输入框有文字时自动作为本次指令）
  - `✏ 标注` **重点圈选重识**（截图后用红圈或蓝框标出重点区域再发给 AI）
- **自定义预设指令 & 思考链 Markdown 渲染**：
  - 内置 `智能识别`、`翻译提炼`、`代码排错`、`要点总结`、`解题推导` 5 种模式，点击预设栏右侧 **`＋`** 可自由增删改自定义提示词。
  - 支持代码块一键复制、标准 Markdown 表格、LaTeX 常见公式美化，以及推理模型的 **`💭 思考过程`** 折叠块。
  - 历史记录自动持久化到本机（含缩略图），支持 **`📤 导出`** 为 `.md` 笔记。
- **《Blinding Lights》液态玻璃 & 托盘自启**：
  - `Alt + A` 随时展开 / 收起右侧置顶侧边栏；收起后变为右边缘可拖动迷你胶囊。
  - 原生 **Windows 系统托盘图标**（左键呼出、右键菜单操作）与设置内 **开机自动启动** 开关。

## 支持的模型服务商

| 服务商 | 默认协议 | 默认推荐视觉模型 | 获取 API Key |
| :--- | :--- | :--- | :--- |
| **Google Gemini** | 官方 GenAI SDK | `gemini-4-hydrogen` | [Google AI Studio](https://aistudio.google.com/api-keys) |
| **OpenAI (GPT)** | OpenAI 兼容 | `gpt-4o-mini` | [OpenAI Platform](https://platform.openai.com/api-keys) |
| **Anthropic (Claude)** | Anthropic Messages | `claude-sonnet-4-20250514` | [Anthropic Console](https://console.anthropic.com/settings/keys) |
| **智谱清言 (GLM)** | OpenAI 兼容 | `glm-4v-flash` | [智谱开放平台](https://open.bigmodel.cn/usercenter/apikeys) |
| **通义千问 (Qwen-VL)** | OpenAI 兼容 | `qwen-vl-plus` | [阿里云百炼](https://bailian.console.aliyun.com/) |
| **硅基流动 (SiliconFlow)** | OpenAI 兼容 | `Qwen/Qwen2.5-VL-72B-Instruct` | [SiliconFlow](https://cloud.siliconflow.cn/account/ak) |
| **OpenRouter** | OpenAI 兼容 | `openai/gpt-4o-mini` | [OpenRouter Keys](https://openrouter.ai/keys) |
| **本地 Ollama** | OpenAI 兼容（免 Key） | `qwen2.5vl` | [Ollama](https://ollama.com/) |
| **自定义接口** | OpenAI 兼容 | 自定义填写 | 自建 OneAPI / vLLM 等 |

> 安全提示：所有 API 密钥均使用 **Windows DPAPI** 加密后仅保存在本机 `%APPDATA%\ScreenGeminiSidebar\config.json`（历史会话保存在同目录 `history.json`），不会上传到任何第三方服务器；亦支持通过环境变量提供密钥。

## 快速开始

### 方式一：免 Python 绿色版（推荐普通用户）
若已推送 GitHub Tag（`v*`），仓库内置的 [GitHub Actions 工作流](.github/workflows/release.yml) 会自动使用 PyInstaller 构建并发布免 Python 依赖的独立 `.zip` 包，解压后双击 `屏识 AI.exe` 即可运行。

### 方式二：源码安装（Windows 10 / 11 + Python 3.10+）
1. 安装依赖（或直接双击 `一键安装到桌面.bat`）：
   ```bash
   pip install -r requirements.txt
   ```
2. 直接运行源码或安装为桌面应用：
   ```powershell
   # 直接运行
   python app.py

   # 或一键编译生成 .exe 与桌面/开始菜单快捷方式
   powershell -ExecutionPolicy Bypass -File install_app.ps1
   ```

## 默认快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| `Alt + Q` | 自由框选屏幕区域（带 4× 放大镜） |
| `Alt + S` | 一键抓取当前窗口并识屏 |
| `Alt + A` | 展开 / 收起右侧边栏 |
| `Ctrl + V` | 在侧边栏直接粘贴剪贴板图片识屏 |

> 所有快捷键、厂商接口地址、模型名称、网络代理与开机自启均可点击右上角 **⚙ 设置** 自定义，并支持“🔄 获取”模型列表与“测试连接”。

## 目录结构

- `app.py` — 程序入口与 DPI 感知初始化
- `config.py` — 多厂商 DPAPI 加密配置管理、自定义预设与 `HistoryStore`
- `ai_client.py` — 统一多模态流式客户端（含思维链与模型列表拉取）
- `gemini_client.py` — Google GenAI Interactions API 客户端
- `win_utils.py` — Win32 全局快捷键、系统托盘图标、DPAPI、开机自启与 DWM 边框
- `capture.py` — 屏幕抓取、剪贴板读图、4× 像素放大镜与红圈标注编辑器
- `glass_widgets.py` — 2x 超采样液态玻璃渲染器与 Canvas 交互控件
- `markdown_view.py` — 暗色 Markdown 表格、LaTeX 公式美化、代码复制与思考链折叠
- `ui_sidebar.py` — 侧边栏主窗、模型快切菜单、自定义预设窗与系统设置
- `icon_gen.py` — 3D 切面液态玻璃图标生成器
- `.github/workflows/release.yml` — GitHub Actions 自动打包免 Python Windows 版
- `tests/test_core.py` — 核心单元测试

## 开源协议

[MIT License](LICENSE) · Author: **tianx**
