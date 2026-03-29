# CS:GO Imitation Learning Data Collector

这个项目用于采集 CS:GO 的模仿学习数据集（HDF5）。

完整录制文档请看：`RECORDING_GUIDE.md`
录制 UI 文档请看：`RECORDER_UI_GUIDE.md`
数据可视化文档请看：`VIEWER_GUIDE.md`

每个 episode 包含多个 step；每个 step 包含：
- 游戏画面（RGB）
- 玩家状态（血量、护甲、弹药、经济、击杀、姿态等）
- 动作（键盘 multi-hot + 鼠标增量/按键/滚轮）

## 1. 安装依赖

```bash
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
```

## 2. 配置 CS:GO GSI

把 `gamestate_integration_csgoml.cfg` 复制到：

- CS:GO: `...\\csgo\\cfg\\gamestate_integration_csgoml.cfg`
- CS2（如果你后续迁移）: `...\\game\\csgo\\cfg\\gamestate_integration_csgoml.cfg`

## 3. 启动采集

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 90 --fps 15 --width 320 --height 180 --monitor 1
```

常用参数：

- `--episode-stop-mode time|round|match`
  - `time`：按 `--episode-seconds` 固定时长结束（默认）
  - `round`：尽量按一整回合结束（同时受 `--episode-seconds` 上限保护）
  - `match`：尽量打到整场结束（同时受 `--episode-seconds` 上限保护）
- 录制默认持续进行（不再有 `--episodes` 上限），直到你手动停止进程/UI
- `--episodes-per-file N`
  - `N<=0`：全部 episode 写入一个 HDF5（默认）
  - `N>0`：每 N 个 episode 分片到一个 HDF5，例如 `dataset_shard_000.h5`
- `--wait-for-player-ready-start`
  - 每个 episode 开始前等待“本地玩家已存在且阵营为 T/CT”（避免观战状态开录）
- `--wait-for-round-live-start`
  - 每个 episode 开始前等待“新回合进入 live 阶段”再开录，减少 freeze time 噪声
- `--start-wait-seconds`
  - 等待开录门控（player-ready / round-live）的最大秒数，超时后自动回退为立刻开录（默认 `120`）
- `--memory-warn-available-mb`
  - 可用内存低于该阈值时输出告警日志（默认 `1024` MB）

示例（每个 episode 按一回合结束，每 10 个 episode 一个文件）：

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 240 --episode-stop-mode round --episodes-per-file 10 --fps 15 --width 320 --height 180 --monitor 1
```

示例（只在新回合开始时开录，每个 episode 按一回合结束）：

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 240 --episode-stop-mode round --wait-for-round-live-start --start-wait-seconds 180 --fps 15 --width 320 --height 180 --monitor 1
```

示例（先等本地玩家 ready，再等新回合 live 开录）：

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 240 --episode-stop-mode round --wait-for-player-ready-start --wait-for-round-live-start --start-wait-seconds 180 --fps 15 --width 320 --height 180 --monitor 1
```

## 4. 数据结构

```text
dataset.h5
└─ episodes/
   └─ ep_000000/
      ├─ frames [T,H,W,3] uint8
      ├─ timestamps_ns [T] int64
      ├─ done [T] bool
      ├─ state/
      │  ├─ health, armor, money, ammo_clip, ammo_reserve
      │  ├─ kills, deaths, assists, flashed, burning
      │  ├─ round_kills, round_killhs
      │  ├─ position[3], view[2], velocity[3]
      │  ├─ is_scoped, is_defusing, is_planting, team
      └─ action/
         ├─ keys [T,K] uint8
         ├─ mouse_dx, mouse_dy
         ├─ mouse_lmb, mouse_rmb
         ├─ wheel, weapon_slot
```

## 5. 注意事项

1. 这是第一版采集框架，重点是数据结构和时序对齐。
2. `InputLogger` 是系统级键鼠监听，采集时尽量只操作游戏窗口。
3. episode 结束支持 `time/round/match` 三种模式，建议先用 `time` 做小样本验证。
4. 建议先做 1~2 个短 episode 验证 HDF5，再开始长时间录制。

## 6. 数据集校验

采集后可以运行：

```bash
python -m collector.validate_dataset --input dataset.h5
```

校验会检查：
- 关键组是否存在（`frames/timestamps_ns/done/state/action`）
- 每个字段长度是否一致
- 时间戳是否单调不降
- `done` 标记是否合理（最后一步通常应为 `True`）

## 7. 数据可视化（PySide6）

```bash
python -m viewer.app --input dataset.h5
```

如需详细说明见 `VIEWER_GUIDE.md`。

## 8. 录制 UI（PySide6）

```bash
python -m recorder_ui.app
```

如需详细说明见 `RECORDER_UI_GUIDE.md`。
