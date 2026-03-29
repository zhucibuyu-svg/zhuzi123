# 录制 UI 使用指南（PySide6）

你可以不写命令行，直接通过录制 UI 配置并开始采集。

## 1. 启动

```bash
python -m recorder_ui.app
```

## 2. 基本流程

1. 选择 `Output Folder`
2. 点击顶部菜单 `Settings -> Open Settings`，配置参数和 CS GSI 设置
3. 点击 `Start Recording`
4. 录制中可点击 `Stop`

> 所有参数会自动保存，下次打开 UI 会恢复上次配置。

## 3. 参数说明

- `episode-seconds`：每条 episode 的上限时长
- `episode-stop-mode`：`time / round / match`
- `wait-for-player-ready-start`：等待本地玩家就绪（避免观战）
- `wait-for-round-live-start`：等待新回合 live 再开始录制
- `start-wait-seconds`：开录门控最大等待时间
- `fps/width/height/monitor`：画面采集参数
- `gsi-host/gsi-port/gsi-token`：GSI 接收参数

> UI 已移除 `episodes` 参数：现在是持续录制模式，会一直录到你点击 `Stop`。

### 严格无瑕疵模式（可在 Settings 开关）

你可以在 `Settings -> Open Settings` 里启用或关闭严格模式：

- 关闭 strict mode：放宽门控，先保证能录上数据
- 开启 strict mode：只保留高质量局内样本

strict mode 开启时的条件：

- 仅当满足以下条件才会开始录制：
  - GSI 是新鲜数据（默认 <= 1 秒）
  - 本地玩家在局内（T/CT）
  - 回合状态是 `live`
  - 前台窗口识别为 Counter-Strike
  - 前台窗口尺寸与目标显示器一致（全屏/无边框全屏）
- 若在 `start-wait-seconds` 内条件不满足：
  - **不会回退立即开录**，而是跳过该 episode（避免脏数据）
- 录制过程中若严格条件丢失（如切桌面/最小化）：
  - 当前 episode 会立即结束，避免继续写入无效片段
- 运行中若系统可用内存过低：
  - 日志会输出 `[WARN] low available system memory ...` 预警

## 4. 输出规则

UI 会把输出文件固定到你选择的 `Output Folder` 下：
- 文件名完全自动：`Output Folder/dataset_YYYYMMDD_HHMMSS_microseconds.h5`
- 不再需要手动输入文件名
- `start-episode` 固定为 `0`
- `episodes-per-file` 固定为 `0`（不分片）

## 5. 建议

- 先录 1~2 个短 episode 做验证
- 录完运行：

```bash
python -m collector.validate_dataset --input <your_file.h5>
```

再开始批量录制。

## 6. 严格状态灯（新）

控制栏里有 `Strict` 状态灯：

- 绿色：`Strict: valid (recording)`
  - 当前满足严格条件，正在录制有效样本。
- 黄色：`Strict: waiting (...)` 或 `Strict: invalid during recording (...)`
  - 当前不满足严格条件，UI 会显示原因。

常见原因说明：

- `gsi_stale_or_missing`：GSI 没收到新数据（检查 cfg、端口和游戏是否在发包）
- `not_live_in_game`：不在 live 回合（可能在观战、菜单、freeze time、回合结束）
- `cs_not_foreground`：当前前台不是 Counter-Strike 窗口
- `not_fullscreen_on_target_monitor`：窗口尺寸与目标显示器不一致（非全屏/屏幕选错）
