# CS:GO 数据录制完整文档（HDF5 模仿学习）

这份文档的目标是：
- 让你在 **Windows** 上从 0 到 1 录出可训练的数据。
- 数据格式为 `episode -> step`，每个 step 包含：`frame + state + action + done + timestamp`。

---

## 0. 你将得到什么

录制完成后，会得到类似文件：
- `dataset.h5`
- 或分片文件：`dataset_shard_000.h5`, `dataset_shard_001.h5`...

每个文件结构大致是：
- `episodes/ep_000000/frames`
- `episodes/ep_000000/state/*`
- `episodes/ep_000000/action/*`
- `episodes/ep_000000/done`
- `episodes/ep_000000/timestamps_ns`

---

## 1. 先决条件

1. 你的项目目录：`f:\project\cs-data`
2. 已安装 CS:GO（或 CS2，路径不同）
3. 以普通权限运行（若键鼠监听异常可尝试管理员权限）
4. 建议先用较低分辨率和 FPS（例如 `320x180 @ 15fps`）

---

## 2. 安装依赖

在项目根目录执行：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

如果 `python` 命令不可用，尝试：

```bash
py -3 -m venv .venv
.venv\Scripts\activate
py -3 -m pip install -r requirements.txt
```

---

## 3. 配置 GSI（游戏状态推送）

项目里已经有配置文件：
- `gamestate_integration_csgoml.cfg`

把它复制到游戏配置目录：

- CS:GO：`...\csgo\cfg\gamestate_integration_csgoml.cfg`
- CS2：`...\game\csgo\cfg\gamestate_integration_csgoml.cfg`

> 这一步必须做。否则只会录到画面和输入，状态字段会基本全是默认值。

---

## 4. 第一次快速录制（建议先 1~2 分钟）

### 4.1 推荐命令（稳定、干净）

```bash
python -m collector.capture_loop \
  --output dataset.h5 \
  --episode-seconds 120 \
  --episode-stop-mode round \
  --wait-for-player-ready-start \
  --wait-for-round-live-start \
  --start-wait-seconds 180 \
  --fps 15 \
  --width 320 \
  --height 180 \
  --monitor 1
```

### 4.2 这些参数先快速看懂（入门版）

- 持续录制模式
  - 现在不再使用 `--episodes`；会一直录，直到你手动停止（Ctrl+C 或 UI 的 Stop）。
- `--episode-seconds 120`
  - 每条 episode 最长 120 秒，防止卡死或异常长录。
- `--episode-stop-mode round`
  - 尽量按“回合”结束一条 episode。
- `--wait-for-player-ready-start`
  - 先等本地玩家就绪（避免观战阶段开录）。
- `--wait-for-round-live-start`
  - 先等新回合进入 live，再开录，减少 freeze time 噪声。
- `--start-wait-seconds 180`
  - 两个“等待门控”的最大等待时间；超时会回退为立即开录。
- `--fps 15 --width 320 --height 180`
  - 采样强度与文件体积核心参数：越高越清晰、越大。
- `--monitor 1`
  - 抓屏显示器编号（通常主屏是 1）。

### 4.3 全参数详解（CLI 完整版）

> 下面是 `python -m collector.capture_loop` 的完整参数解释。即使你主要用 UI，也建议通读一遍，便于理解录制行为。

#### A. 输出与切分

1. `--output <path>`
   - 类型：字符串路径
   - 默认：`dataset.h5`
   - 作用：输出 HDF5 主文件路径。
   - 细节：
     - 若开启分片，实际会生成 `xxx_shard_000.h5` 这类文件名。
     - 路径建议放到独立目录，避免和代码文件混在一起。

2. 持续录制（无 `--episodes`）
   - 作用：录制会持续运行并自动生成后续 episode，直到你手动停止。
   - 当前建议：长时间录制时配合分片或定期更换输出目录管理文件。

3. `--start-episode <int>`（CLI 高级项）
   - 类型：整数（>=0）
   - 默认：`0`
   - 作用：episode 编号起点（例如从 ep_000200 继续录）。
   - 适用场景：断点续录、批次拼接。

4. `--episodes-per-file <int>`（CLI 高级项）
   - 类型：整数（>=0）
   - 默认：`0`
   - 作用：每个文件最多包含多少条 episode。
   - 规则：
     - `<=0`：不分片，全部写入一个文件。
     - `>0`：自动分片到多个 shard 文件。

#### B. Episode 结束策略

5. `--episode-stop-mode <time|round|match>`
   - 默认：`time`
   - 作用：定义一条 episode 的“正常结束条件”。
   - 三种模式：
     - `time`：按 `episode-seconds` 到时结束。
     - `round`：尽量在完整回合边界结束。
     - `match`：尽量等整场结束。
   - 实战建议：
     - 快速验链路：`time`
     - 训练更干净：`round`
     - 想要整场语义：`match`

6. `--episode-seconds <int>`
   - 类型：整数秒
   - 默认：`120`
   - 作用：每条 episode 的“时间上限保护”。
   - 关键点：
     - 即使 stop mode=round/match，也会受该上限保护。
     - 如果你希望一局完整录下，`match` 模式下要给足够大值（例如 1800~3600）。

#### C. 开录门控（过滤无效起始片段）

7. `--wait-for-player-ready-start`
   - 类型：布尔开关（带上即开启）
   - 默认：关闭
   - 作用：每条 episode 开始前，先等待“本地玩家存在且阵营为 T/CT”。
   - 价值：过滤观战、未入局、异常状态。

8. `--wait-for-round-live-start`
   - 类型：布尔开关
   - 默认：关闭
   - 作用：每条 episode 开始前，等待新回合进入 `live`。
   - 价值：减少 freeze time 和回合切换噪声。

9. `--start-wait-seconds <float>`
   - 类型：浮点秒
   - 默认：`120.0`
   - 作用：上述门控等待的最大时间。
   - 行为：
     - 超时后不会报错退出，而是回退为“立即开录”。

#### D. 采样密度与画面参数

10. `--fps <int>`
    - 默认：`15`
    - 作用：每秒采样 step 数。
    - 影响：
      - 更高 fps：动作更细腻、体积更大、CPU 更高。
      - 更低 fps：轻量但可能丢失快速对枪细节。
    - 建议：
      - 初期：10~15
      - 追求细节：20~30（注意磁盘与性能）

11. `--width <int>` / `--height <int>`
    - 默认：`320 x 180`
    - 作用：写入数据集的帧尺寸（统一 resize 后再存）。
    - 影响：分辨率越高，文件和训练显存占用越大。
    - 建议：
      - 快速迭代：320x180
      - 稍高质量：640x360

12. `--monitor <int>`
    - 默认：`1`
    - 作用：mss 抓取的显示器编号。
    - 常见坑：
      - 编号不对会录到桌面/错误屏幕。
      - 多屏时先用短录制验证画面来源。

#### E. GSI 接收参数

13. `--gsi-host <str>`
    - 默认：`127.0.0.1`
    - 作用：本地 GSI 接收服务绑定地址。
    - 一般保持默认即可。

14. `--gsi-port <int>`
    - 默认：`5000`
    - 作用：GSI HTTP 接收端口。
    - 要求：与 `gamestate_integration_csgoml.cfg` 的 `uri` 端口一致。

15. `--gsi-token <str>`
    - 默认：空
    - 作用：可选 token 校验。
    - 说明：如果你在 cfg 里配置 token，就要在这里填同样的 token。

16. `--memory-warn-available-mb <int>`
    - 默认：`1024`
    - 作用：系统可用内存低于阈值时，输出警告日志。
    - 说明：
      - 这是“告警”，不是自动停止。
      - 设为 `<=0` 可关闭内存告警。

17. `--memory-warn-interval-seconds <float>`
    - 默认：`30.0`
    - 作用：限制低内存告警最小间隔，避免刷屏。

### 4.4 CLI 与录制 UI 的参数映射（很重要）

当前录制 UI（`python -m recorder_ui.app`）为了简化体验，做了以下固定策略：

- 文件名：**完全自动**（`dataset_YYYYMMDD_HHMMSS_microseconds.h5`）
- `start_episode`：固定 `0`
- `episodes_per_file`：固定 `0`（不分片）

也就是说：
- 如果你想用最省心流程，直接用 UI。
- 如果你要断点续录或强制分片，使用 CLI 更灵活。

---

## 5. 录制时正确操作姿势

1. 先启动录制命令，再切入游戏。
2. 尽量只操作游戏窗口（输入是系统级监听）。
3. 保持游戏窗口在目标显示器上（与 `--monitor` 一致）。
4. 建议先打 bot 或死斗，连续录几局看数据质量。

---

## 6. 录制完成后怎么验证

### 6.1 运行内置校验

```bash
python -m collector.validate_dataset --input dataset.h5
```

若用了分片，则分别验证：

```bash
python -m collector.validate_dataset --input dataset_shard_000.h5
python -m collector.validate_dataset --input dataset_shard_001.h5
```

### 6.2 期望结果

- `errors=0`：结构基本正确，可用于训练前处理。
- 可能有 `warnings`：先看告警内容（例如最后一步 done 不是 True）。

---

## 7. 推荐录制策略（用于模仿学习）

1. **先小规模验链路**：3~10 个 episode，确认格式和分布。
2. **再批量录制**：100+ episodes，覆盖不同地图、武器、局势。
3. **保持参数一致**：同一批数据尽量固定 FPS/分辨率/按键映射。
4. **避免混入非目标行为**：菜单、Alt-Tab、挂机会污染 action。

---

## 8. 常见问题排查

### 8.1 状态全是 0（health/armor/money 等）

排查顺序：
1. 是否已复制 `gamestate_integration_csgoml.cfg` 到正确目录。
2. 录制期间是否真的进入了对局（不是主菜单）。
3. 采集日志里是否有 episode 正常开始/结束信息。

### 8.2 画面不是游戏（录到桌面）

1. 检查 `--monitor` 是否正确。
2. 游戏是否在该屏幕显示。
3. 使用窗口化或无边框窗口更容易稳定抓取。

### 8.3 动作看起来不对

1. 输入采集是全局的，录制时不要切出去聊天/浏览器。
2. 检查是否有外设宏或驱动注入导致异常输入。

### 8.4 文件很大

1. 降低 `--fps`（例如 15 -> 10）。
2. 降低分辨率（例如 320x180）。
3. 使用 `--episodes-per-file` 做分片管理。

---

## 9. 实用命令模板

### 9.1 最简开始（按时间切 episode）

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 90 --episode-stop-mode time --fps 15 --width 320 --height 180 --monitor 1
```

### 9.2 按回合切 episode + 分片

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 240 --episode-stop-mode round --wait-for-player-ready-start --wait-for-round-live-start --episodes-per-file 10 --fps 15 --width 320 --height 180 --monitor 1
```

### 9.3 按整场结束切 episode

```bash
python -m collector.capture_loop --output dataset.h5 --episode-seconds 3600 --episode-stop-mode match --wait-for-player-ready-start --fps 12 --width 320 --height 180 --monitor 1
```

---

## 10. 录制质量 Checklist（每次开录前看一遍）

- [ ] GSI 配置已复制到正确游戏目录
- [ ] 虚拟环境已激活，依赖安装完成
- [ ] `--monitor` 指向游戏所在屏幕
- [ ] 启用了 `--wait-for-player-ready-start`
- [ ] 如按回合切分，启用 `--wait-for-round-live-start`
- [ ] 先录 1 个短 episode 做校验
- [ ] 校验脚本 `errors=0`

完成以上后，就可以稳定开始批量录制。
