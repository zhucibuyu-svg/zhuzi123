# 数据查看指南（PySide6 可视化）

你可以使用独立模块 `viewer` 来可视化 HDF5 数据集。

## 1. 安装依赖

```bash
pip install -r requirements.txt
```

> 需要 `PySide6`。

## 2. 启动查看器

### 方式 A：先启动再选文件

```bash
python -m viewer.app
```

### 方式 B：启动时直接打开文件

```bash
python -m viewer.app --input dataset.h5
```

## 3. 界面功能

- 左侧：episode 列表
- 中间：当前 step 的游戏画面
- 中部动作可视化：
  - 键盘按键网格（W/A/S/D、Space、Ctrl、Shift、R/E/Q/F/G、1/2/3/4）
  - 鼠标状态（LMB/RMB 高亮、dx/dy、wheel）
- 下方：
  - `Prev / Next` 单步浏览
  - `Play / Pause` 自动播放
  - `Playback FPS` 控制播放速度
  - 滑条快速跳 step
- 右下三栏：
  - Meta（episode、step、timestamp、done）
  - State（血量、弹药、位置等）
  - Action（keys、鼠标、滚轮、武器槽位）

## 4. 推荐查看流程

1. 打开 `dataset.h5` 或 `dataset_shard_000.h5`
2. 先看几个 episode 的首尾 step
3. 检查 `done` 是否在 episode 末尾为 True
4. 检查 state/action 是否随行为变化

## 5. 常见问题

### 5.1 无法启动 UI

- 先确认你当前 Python 环境安装了 `PySide6`
- 用 `python -m pip show PySide6` 检查

### 5.2 画面显示异常

- 检查 HDF5 中 `frames` 是否为 `[T,H,W,3]` uint8
- 用校验脚本先检查：

```bash
python -m collector.validate_dataset --input dataset.h5
```

### 5.3 文件打开失败

- 确认 HDF5 含有 `episodes` 顶层组
- 每个 episode 至少包含 `frames`
