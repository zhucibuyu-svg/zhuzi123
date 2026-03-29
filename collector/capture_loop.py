from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import threading
from pathlib import Path
import sys
import time
from typing import Any, Callable

import cv2
import mss
import numpy as np



from collector.episode_writer import EpisodeWriter
from collector.gsi_server import GSIReceiver
from collector.input_logger import InputLogger





class EpisodeStopper:
    def __init__(self, mode: str, max_seconds: int) -> None:
        """按策略控制 episode 何时结束。

        输入:
            mode: 停止模式，time/round/match。
            max_seconds: 单条最大时长上限（秒）。
        输出:
            无，初始化内部状态。
        """
        self.mode = mode
        self.max_seconds = max_seconds
        self.started_at = time.time()
        self._round_live_seen = False
        self._round_over_seen = False

    def should_stop(self, gsi_payload: dict[str, Any]) -> bool:
        """基于时间与 GSI 状态判断当前 episode 是否应结束。

        输入:
            gsi_payload: 当前帧对应的 GSI 载荷。
        输出:
            True 表示应结束，False 表示继续录制。
        """
        if time.time() - self.started_at >= self.max_seconds:
            return True

        if self.mode == "time":
            return False

        round_phase = str(_safe_get(gsi_payload, "round", "phase", default="")).lower()
        map_phase = str(_safe_get(gsi_payload, "map", "phase", default="")).lower()

        if self.mode == "match":
            return map_phase in {"gameover", "postgame"}

        if self.mode == "round":
            if round_phase in {"live", "freezetime"}:
                self._round_live_seen = True
            if self._round_live_seen and round_phase in {"over", "intermission"}:
                self._round_over_seen = True
            if self._round_live_seen and self._round_over_seen and round_phase in {"freezetime", "live"}:
                return True

        return False


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.wintypes.DWORD),
        ("dwMemoryLoad", ctypes.wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _safe_get(mapping: dict[str, Any], *keys: str, default: Any) -> Any:
    """安全读取嵌套字典值。

    输入:
        mapping: 源字典。
        *keys: 逐层键路径。
        default: 任一层缺失时返回的默认值。
    输出:
        读取到的值或 default。
    """
    cur: Any = mapping
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def extract_state(gsi_payload: dict[str, Any]) -> dict[str, Any]:
    """从 GSI 载荷提取并标准化训练状态字段。

    输入:
        gsi_payload: 原始 GSI JSON 字典。
    输出:
        可直接写入数据集的 state 字典。
    """
    player_state = _safe_get(gsi_payload, "player", "state", default={})
    player = _safe_get(gsi_payload, "player", default={})
    match_stats = _safe_get(gsi_payload, "player", "match_stats", default={})
    weapons = _safe_get(gsi_payload, "player", "weapons", default={})

    ammo_clip = 0
    ammo_reserve = 0
    for _, weapon_data in weapons.items():
        if not isinstance(weapon_data, dict):
            continue
        if weapon_data.get("state") == "active":
            ammo_clip = int(weapon_data.get("ammo_clip", 0) or 0)
            ammo_reserve = int(weapon_data.get("ammo_reserve", 0) or 0)
            break

    position_str = str(player.get("position", "0,0,0"))
    forward_str = str(player.get("forward", "0,0,0"))
    velocity_str = str(player.get("velocity", "0,0,0"))

    def parse_vec3(text: str) -> list[float]:
        try:
            vals = [float(x) for x in text.split(",")]
            return [vals[0], vals[1], vals[2]]
        except Exception:
            return [0.0, 0.0, 0.0]

    pos = parse_vec3(position_str)
    velocity = parse_vec3(velocity_str)
    fw = parse_vec3(forward_str)

    yaw = float(np.degrees(np.arctan2(fw[1], fw[0]))) if (fw[0] != 0 or fw[1] != 0) else 0.0
    pitch = float(np.degrees(np.arctan2(-fw[2], max(1e-6, np.linalg.norm(fw[:2])))))

    team_name = str(player.get("team", "")).upper()
    team = 1 if team_name == "T" else 2 if team_name == "CT" else 0

    return {
        "health": int(player_state.get("health", 0) or 0),
        "armor": int(player_state.get("armor", 0) or 0),
        "money": int(player_state.get("money", 0) or 0),
        "ammo_clip": ammo_clip,
        "ammo_reserve": ammo_reserve,
        "kills": int(match_stats.get("kills", 0) or 0),
        "deaths": int(match_stats.get("deaths", 0) or 0),
        "assists": int(match_stats.get("assists", 0) or 0),
        "flashed": int(player_state.get("flashed", 0) or 0),
        "burning": int(player_state.get("burning", 0) or 0),
        "round_kills": int(player_state.get("round_kills", 0) or 0),
        "round_killhs": int(player_state.get("round_killhs", 0) or 0),
        "position": pos,
        "view": [pitch, yaw],
        "velocity": velocity,
        "is_scoped": bool(player_state.get("scoped", False)),
        "is_defusing": bool(player_state.get("defusing", False)),
        "is_planting": bool(player_state.get("planting", False)),
        "team": team,
    }


def capture_frame(sct: mss.mss, monitor: dict[str, int], width: int, height: int) -> np.ndarray:
    """抓取屏幕并转换为固定尺寸 RGB 帧。

    输入:
        sct: mss 截图对象。
        monitor: 采集区域（left/top/width/height）。
        width: 输出宽度。
        height: 输出高度。
    输出:
        uint8 的 RGB 图像数组，形状 [H, W, 3]。
    """
    raw = np.asarray(sct.grab(monitor), dtype=np.uint8)
    bgr = raw[:, :, :3]
    resized = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    return rgb


def build_output_path(output: str, episodes_per_file: int, absolute_episode_id: int, start_episode: int) -> str:
    """根据分片策略生成当前 episode 对应的输出文件路径。

    输入:
        output: 基础输出路径。
        episodes_per_file: 每个文件包含的 episode 数，<=0 表示不分片。
        absolute_episode_id: 当前绝对 episode ID。
        start_episode: 起始 episode ID。
    输出:
        当前应写入的 HDF5 文件路径。
    """
    if episodes_per_file <= 0:
        return output

    base = Path(output)
    shard_idx = (absolute_episode_id - start_episode) // episodes_per_file
    return str(base.with_name(f"{base.stem}_shard_{shard_idx:03d}{base.suffix}"))


def wait_for_round_live_start(gsi: GSIReceiver, timeout_seconds: float, stop_event: threading.Event | None = None) -> bool:
    """等待“经历过非 live 后再次进入 live”作为新回合开始信号，或者如果已经在 live 状态且不在冻结期，直接返回 True。

    输入:
        gsi: GSI 接收器。
        timeout_seconds: 最大等待秒数。
        stop_event: 外部停止事件（可选）。
    输出:
        True 表示检测到新回合 live，False 表示超时或被停止。
    """
    # 立即检查一次，如果已经在 live 状态且不在冻结期，直接返回 True
    payload = gsi.latest().payload
    round_phase = str(_safe_get(payload, "round", "phase", default="")).lower()
    freeze_period = int(_safe_get(payload, "round", "freeze_period", default=0))
    if round_phase == "live" and freeze_period == 0:
        return True
    
    started = time.time()
    saw_non_live = False

    while time.time() - started < timeout_seconds:
        if stop_event is not None and stop_event.is_set():
            return False

        payload = gsi.latest().payload
        round_phase = str(_safe_get(payload, "round", "phase", default="")).lower()
        freeze_period = int(_safe_get(payload, "round", "freeze_period", default=0))

        # 如果已经在 live 状态且不在冻结期，直接返回 True
        if round_phase == "live" and freeze_period == 0:
            return True

        # 当检测到非live状态时，标记为已看到非live
        if round_phase and round_phase != "live":
            saw_non_live = True

        # 当看到非live状态后，且当前为live状态且不在冻结期时，认为新回合开始
        if saw_non_live and round_phase == "live" and freeze_period == 0:
            return True

        time.sleep(0.01)  # 减少等待时间，提高响应速度

    return False


def _is_player_ready(payload: dict[str, Any]) -> bool:
    """判断玩家是否满足“可开录”基础条件。

    输入:
        payload: GSI 载荷。
    输出:
        True 表示玩家存在、阵营有效且活动状态允许。
    """
    player = _safe_get(payload, "player", default={})
    if not isinstance(player, dict) or len(player) == 0:
        return False

    team = str(player.get("team", "")).upper()
    if team not in {"T", "CT"}:
        return False

    # 移除对 activity 的检查，因为即使 activity 不是 playing 或 menu，只要玩家存在且有阵营，就认为玩家就绪
    # activity = str(_safe_get(payload, "provider", "player", "activity", default="")).lower()
    # if activity and activity not in {"playing", "menu"}:
    #     return False

    return True


def wait_for_player_ready(gsi: GSIReceiver, timeout_seconds: float, stop_event: threading.Event | None = None) -> bool:
    """轮询等待玩家进入就绪状态。

    输入:
        gsi: GSI 接收器。
        timeout_seconds: 最大等待秒数。
        stop_event: 外部停止事件（可选）。
    输出:
        True 表示玩家就绪，False 表示超时或被停止。
    """
    # 立即检查一次，如果玩家已经就绪，直接返回 True
    payload = gsi.latest().payload
    if _is_player_ready(payload):
        return True
    
    started = time.time()
    while time.time() - started < timeout_seconds:
        if stop_event is not None and stop_event.is_set():
            return False

        payload = gsi.latest().payload
        if _is_player_ready(payload):
            return True
        time.sleep(0.01)  # 减少等待时间，提高响应速度
    return False


def _get_available_memory_bytes() -> int | None:
    """读取系统可用物理内存（仅 Windows）。

    输出:
        可用内存字节数；非 Windows 或读取失败时返回 None。
    """
    if sys.platform != "win32":
        return None

    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(_MemoryStatusEx)
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    if ok == 0:
        return None
    return int(status.ullAvailPhys)


def _is_gsi_fresh(received_at_ns: int, max_stale_seconds: float) -> bool:
    """判断最新 GSI 数据是否在可接受陈旧阈值内。

    输入:
        received_at_ns: 最新 GSI 接收时间（纳秒）。
        max_stale_seconds: 最大允许陈旧秒数。
    输出:
        True 表示数据足够新鲜。
    """
    if received_at_ns <= 0:
        return False
    age_seconds = (time.time_ns() - received_at_ns) / 1e9
    return age_seconds <= max_stale_seconds


def _is_live_in_game(payload: dict[str, Any]) -> bool:
    """判断当前是否处于可录制的局内 live 状态。

    输入:
        payload: GSI 载荷。
    输出:
        True 表示玩家就绪、存活、回合 live 且地图未结束。
    """
    if not _is_player_ready(payload):
        return False

    # 检查玩家是否存活（生命值 > 0）
    health = int(_safe_get(payload, "player", "state", "health", default=0))
    if health <= 0:
        return False

    # 检查是否处于冻结期
    round_phase = str(_safe_get(payload, "round", "phase", default="")).lower()
    if round_phase == "freezetime":
        return False

    if round_phase != "live":
        return False

    map_phase = str(_safe_get(payload, "map", "phase", default="")).lower()
    if map_phase in {"gameover", "postgame"}:
        return False

    return True


def _get_foreground_window_info() -> tuple[str, int, int]:
    """获取当前前台窗口标题及尺寸。

    输出:
        (标题, 宽, 高)，获取失败时返回空标题和 0 尺寸。
    """
    if sys.platform != "win32":
        return "", 0, 0

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if hwnd == 0:
        return "", 0, 0

    title_buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title_buf, len(title_buf))
    title = title_buf.value

    rect = ctypes.wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)) == 0:
        return title, 0, 0

    width = max(0, int(rect.right - rect.left))
    height = max(0, int(rect.bottom - rect.top))
    return title, width, height


def _is_cs_window_foreground() -> bool:
    """判断前台窗口是否为 Counter-Strike。

    输出:
        True 表示窗口标题匹配 CS 关键词。
    """
    title, _, _ = _get_foreground_window_info()
    title_lower = title.lower()
    if not title_lower:
        return False
    return any(
        token in title_lower
        for token in ("counter-strike", "global offensive", "cs2", "反恐精英")
    )


def _is_foreground_fullscreen_on_monitor(monitor: dict[str, int], tolerance_px: int = 8) -> bool:
    """判断前台窗口尺寸是否与目标显示器近似全屏匹配。

    输入:
        monitor: 目标显示器配置。
        tolerance_px: 像素容差。
    输出:
        True 表示尺寸在容差内匹配。
    """
    _, win_w, win_h = _get_foreground_window_info()
    mon_w = int(monitor.get("width", 0) or 0)
    mon_h = int(monitor.get("height", 0) or 0)

    if win_w <= 0 or win_h <= 0 or mon_w <= 0 or mon_h <= 0:
        return False

    return abs(win_w - mon_w) <= tolerance_px and abs(win_h - mon_h) <= tolerance_px


def _build_strict_state_snapshot(
    gsi_payload: dict[str, Any],
    gsi_received_at_ns: int,
    max_gsi_stale_seconds: float,
    require_cs_foreground: bool,
    require_fullscreen: bool,
    monitor: dict[str, int],
) -> dict[str, Any]:
    """构建严格模式状态快照，供状态栏与门控逻辑复用。

    输出:
        包含 valid、各子条件布尔值和 reasons 列表的字典。
    """
    gsi_fresh = _is_gsi_fresh(gsi_received_at_ns, max_stale_seconds=max_gsi_stale_seconds)
    live_in_game = _is_live_in_game(gsi_payload)
    cs_foreground = (not require_cs_foreground) or _is_cs_window_foreground()
    fullscreen_ok = (not require_fullscreen) or _is_foreground_fullscreen_on_monitor(monitor)

    valid = gsi_fresh and live_in_game and cs_foreground and fullscreen_ok
    reasons: list[str] = []
    if not gsi_fresh:
        reasons.append("gsi_stale_or_missing")
    if not live_in_game:
        reasons.append("not_live_in_game")
    if not cs_foreground:
        reasons.append("cs_not_foreground")
    if not fullscreen_ok:
        reasons.append("not_fullscreen_on_target_monitor")

    return {
        "valid": valid,
        "gsi_fresh": gsi_fresh,
        "live_in_game": live_in_game,
        "cs_foreground": cs_foreground,
        "fullscreen_ok": fullscreen_ok,
        "reasons": reasons,
    }


def _is_strict_valid_state(
    gsi_payload: dict[str, Any],
    gsi_received_at_ns: int,
    max_gsi_stale_seconds: float,
    require_cs_foreground: bool,
    require_fullscreen: bool,
    monitor: dict[str, int],
) -> bool:
    """严格模式有效性的布尔封装。

    输入:
        与 _build_strict_state_snapshot 相同。
    输出:
        True 表示严格条件全部满足。
    """
    snapshot = _build_strict_state_snapshot(
        gsi_payload=gsi_payload,
        gsi_received_at_ns=gsi_received_at_ns,
        max_gsi_stale_seconds=max_gsi_stale_seconds,
        require_cs_foreground=require_cs_foreground,
        require_fullscreen=require_fullscreen,
        monitor=monitor,
    )
    return bool(snapshot["valid"])


def wait_for_strict_ready(
    gsi: GSIReceiver,
    timeout_seconds: float,
    max_gsi_stale_seconds: float,
    require_cs_foreground: bool,
    require_fullscreen: bool,
    monitor: dict[str, int],
    stop_event: threading.Event | None = None,
    status_callback: Callable[[dict[str, Any]], None] | None = None,
) -> bool:
    """在超时范围内等待严格模式所有条件满足。

    输入:
        gsi: GSI 接收器。
        timeout_seconds: 最大等待时长。
        max_gsi_stale_seconds: GSI 最大陈旧秒数。
        require_cs_foreground: 是否要求 CS 前台。
        require_fullscreen: 是否要求全屏匹配。
        monitor: 目标显示器信息。
        stop_event: 外部停止事件（可选）。
        status_callback: 每次轮询回传状态快照（可选）。
    输出:
        True 表示严格条件已满足；False 表示超时或停止。
    """
    started = time.time()
    while time.time() - started < timeout_seconds:
        if stop_event is not None and stop_event.is_set():
            return False

        gsi_data = gsi.latest()
        snapshot = _build_strict_state_snapshot(
            gsi_payload=gsi_data.payload,
            gsi_received_at_ns=gsi_data.received_at_ns,
            max_gsi_stale_seconds=max_gsi_stale_seconds,
            require_cs_foreground=require_cs_foreground,
            require_fullscreen=require_fullscreen,
            monitor=monitor,
        )
        if status_callback is not None:
            status_callback(snapshot)
        if snapshot["valid"]:
            return True

        time.sleep(0.05)

    return False


def _resolve_monitor(sct: mss.mss, monitor_idx: int) -> tuple[int, dict[str, int]]:
    """规范化显示器索引并返回实际 monitor 配置。

    输入:
        sct: mss 截图对象。
        monitor_idx: 用户配置的显示器索引。
    输出:
        (实际索引, monitor 配置字典)。
    """
    all_monitors = sct.monitors
    if len(all_monitors) <= 1:
        selected_idx = 0
    else:
        selected_idx = max(1, min(monitor_idx, len(all_monitors) - 1))
    return selected_idx, all_monitors[selected_idx]


def _read_strict_options(args: argparse.Namespace) -> tuple[bool, float, bool, bool]:
    """从 args 读取严格模式相关配置并做类型规范化。

    输入:
        args: 运行参数。
    输出:
        (strict_in_game_only, strict_gsi_max_stale_seconds, require_cs_foreground, require_fullscreen)
    """
    strict_in_game_only = bool(getattr(args, "strict_in_game_only", False))
    strict_gsi_max_stale_seconds = float(getattr(args, "strict_gsi_max_stale_seconds", 1.0))
    require_cs_foreground = bool(getattr(args, "require_cs_foreground", False))
    require_fullscreen = bool(getattr(args, "require_fullscreen", False))
    return strict_in_game_only, strict_gsi_max_stale_seconds, require_cs_foreground, require_fullscreen


def _build_low_memory_warner(
    args: argparse.Namespace,
    log: Callable[[str], None],
) -> Callable[[], None]:
    """构造低内存告警函数（内部带时间节流）。

    输入:
        args: 含内存阈值与告警间隔配置。
        log: 日志输出函数。
    输出:
        无参函数 maybe_warn_low_memory()，调用时按需发告警。
    """
    memory_warn_available_mb = max(0, int(getattr(args, "memory_warn_available_mb", 1024)))
    memory_warn_interval_seconds = max(5.0, float(getattr(args, "memory_warn_interval_seconds", 30.0)))
    last_memory_check_at = 0.0

    def maybe_warn_low_memory() -> None:
        nonlocal last_memory_check_at
        if memory_warn_available_mb <= 0:
            return

        # 低内存检查按时间节流，避免每帧都调用系统 API。
        now_monotonic = time.monotonic()
        if now_monotonic - last_memory_check_at < memory_warn_interval_seconds:
            return
        last_memory_check_at = now_monotonic

        avail_bytes = _get_available_memory_bytes()
        if avail_bytes is None:
            return

        avail_mb = avail_bytes / (1024 * 1024)
        if avail_mb <= memory_warn_available_mb:
            log(
                "[警告] 系统可用内存偏低:"
                f" {avail_mb:.0f} MB <= {memory_warn_available_mb} MB"
            )

    return maybe_warn_low_memory


def _run_pre_episode_gates(
    ep: int,
    args: argparse.Namespace,
    gsi: GSIReceiver,
    stop_event: threading.Event | None,
    log: Callable[[str], None],
    emit_status: Callable[[dict[str, Any]], None],
    strict_in_game_only: bool,
    strict_gsi_max_stale_seconds: float,
    require_cs_foreground: bool,
    require_fullscreen: bool,
    monitor: dict[str, int],
) -> str:
    """执行 episode 开始前的所有门控流程。

    输出:
        "ready": 门控通过可开始录制。
        "skip": 本条应跳过并进入下一轮。
        "stop": 收到停止请求，应终止主循环。
    """
    # 先检查玩家是否就绪，这样可以更快地开始录制
    if args.wait_for_player_ready_start:
        log(f"[信息] episode {ep} 等待本地玩家就绪 (timeout={args.start_wait_seconds}s)")
        player_ready = wait_for_player_ready(gsi, timeout_seconds=args.start_wait_seconds, stop_event=stop_event)
        if player_ready:
            log(f"[信息] episode {ep} 本地玩家已就绪")
        else:
            if stop_event is not None and stop_event.is_set():
                log("[信息] 在玩家就绪门控阶段收到停止请求")
                return "stop"
            if strict_in_game_only:
                log(f"[警告] episode {ep} 玩家就绪门控超时；严格模式下跳过")
                return "skip"
            log(f"[警告] episode {ep} 玩家就绪等待超时；回退为立即开录")

    if stop_event is not None and stop_event.is_set():
        log("[信息] 在开录前门控阶段收到停止请求")
        return "stop"

    # 检查回合是否在 live 状态
    if args.wait_for_round_live_start:
        log(f"[信息] episode {ep} 等待新回合进入 live (timeout={args.start_wait_seconds}s)")
        started_on_live = wait_for_round_live_start(gsi, timeout_seconds=args.start_wait_seconds, stop_event=stop_event)
        if started_on_live:
            log(f"[信息] episode {ep} 检测到回合 live 开始")
        else:
            if stop_event is not None and stop_event.is_set():
                log("[信息] 在回合 live 门控阶段收到停止请求")
                return "stop"
            if strict_in_game_only:
                log(f"[警告] episode {ep} 回合 live 门控超时；严格模式下跳过")
                return "skip"
            log(f"[警告] episode {ep} 等待超时；回退为立即开录")

    if stop_event is not None and stop_event.is_set():
        log("[信息] 在写入 episode 前收到停止请求")
        return "stop"

    # 最后检查严格模式条件
    if strict_in_game_only:
        log(
            f"[信息] episode {ep} 等待严格开录门控"
            f" (timeout={args.start_wait_seconds}s)"
        )
        strict_ready = wait_for_strict_ready(
            gsi,
            timeout_seconds=args.start_wait_seconds,
            max_gsi_stale_seconds=strict_gsi_max_stale_seconds,
            require_cs_foreground=require_cs_foreground,
            require_fullscreen=require_fullscreen,
            monitor=monitor,
            stop_event=stop_event,
            status_callback=lambda snap: emit_status({"phase": "strict_wait", **snap}),
        )
        if not strict_ready:
            if stop_event is not None and stop_event.is_set():
                log("[信息] 在严格开录门控阶段收到停止请求")
                return "stop"
            log(
                f"[警告] episode {ep} 严格开录门控超时；为避免脏数据，跳过该 episode"
            )
            emit_status({"phase": "strict_wait", "valid": False, "reasons": ["strict_gate_timeout"]})
            return "skip"
        log(f"[信息] episode {ep} 严格门控已通过")
        emit_status({"phase": "recording", "valid": True, "reasons": []})

    return "ready"


def _ensure_writer_for_episode(
    args: argparse.Namespace,
    ep: int,
    key_dim: int,
    writer: EpisodeWriter | None,
    current_output_path: str | None,
) -> tuple[EpisodeWriter, str]:
    """确保当前 episode 对应的 writer 已就绪（含分片切换）。

    输出:
        (writer, current_output_path)
    """
    target_output_path = build_output_path(
        output=args.output,
        episodes_per_file=args.episodes_per_file,
        absolute_episode_id=ep,
        start_episode=args.start_episode,
    )

    if target_output_path != current_output_path:
        if writer is not None:
            writer.close()
        writer = EpisodeWriter(
            h5_path=target_output_path,
            image_shape=(args.height, args.width, 3),
            key_dim=key_dim,
        )
        current_output_path = target_output_path

    assert writer is not None
    return writer, current_output_path


def _record_episode(
    ep: int,
    args: argparse.Namespace,
    sct: mss.mss,
    monitor: dict[str, int],
    mon_idx: int,
    gsi: GSIReceiver,
    input_logger: InputLogger,
    writer: EpisodeWriter,
    output_path: str,
    stop_event: threading.Event | None,
    maybe_warn_low_memory: Callable[[], None],
    log: Callable[[str], None],
    emit_status: Callable[[dict[str, Any]], None],
    strict_in_game_only: bool,
    strict_gsi_max_stale_seconds: float,
    require_cs_foreground: bool,
    require_fullscreen: bool,
) -> None:
    """录制单条 episode 主循环：采样、写入、严格模式校验与收尾。

    输入:
        ep: 当前 episode ID。
        args: 录制参数。
        sct/monitor: 截图对象与目标区域。
        mon_idx: 显示器索引（用于写 metadata）。
        gsi/input_logger/writer: 数据来源与写入器。
        output_path: 当前输出文件路径。
        stop_event: 外部停止事件。
        maybe_warn_low_memory: 低内存告警函数。
        log/emit_status: 日志与状态回调。
        strict_*: 严格模式判定参数。
    输出:
        无；函数内部完成该 episode 的写入与收尾。
    """
    frame_dt = 1.0 / args.fps

    writer.start_episode(
        ep,
        metadata={
            "target_fps": args.fps,
            "monitor": mon_idx,
            "width": args.width,
            "height": args.height,
            "episode_seconds": args.episode_seconds,
            "episode_stop_mode": args.episode_stop_mode,
            "output_file": output_path,
        },
    )

    log(f"[信息] episode {ep} 已开始")
    stopper = EpisodeStopper(mode=args.episode_stop_mode, max_seconds=args.episode_seconds)
    done = False

    # 记录初始回合数
    gsi_data = gsi.latest()
    initial_round = int(_safe_get(gsi_data.payload, "map", "round", default=0))
    
    while not done:
        if stop_event is not None and stop_event.is_set():
            done = True

        maybe_warn_low_memory()

        tick_begin = time.perf_counter()
        gsi_data = gsi.latest()

        # 检查是否需要结束当前episode
        health = int(_safe_get(gsi_data.payload, "player", "state", "health", default=0))
        round_phase = str(_safe_get(gsi_data.payload, "round", "phase", default="")).lower()
        current_round = int(_safe_get(gsi_data.payload, "map", "round", default=0))
        
        # 当health <= 0、round_phase为freezetime或回合数发生变化时结束当前episode
        if health <= 0 or round_phase == "freezetime" or current_round > initial_round:
            if current_round > initial_round:
                log(f"[信息] episode {ep} 结束：回合数从 {initial_round} 变为 {current_round}")
            else:
                log(f"[信息] episode {ep} 结束：health={health}, round_phase={round_phase}")
            done = True

            elapsed = time.perf_counter() - tick_begin
            sleep_time = max(0.0, frame_dt - elapsed)
            if sleep_time > 0:
                time.sleep(sleep_time)
            continue

        if strict_in_game_only and not _is_strict_valid_state(
            gsi_payload=gsi_data.payload,
            gsi_received_at_ns=gsi_data.received_at_ns,
            max_gsi_stale_seconds=strict_gsi_max_stale_seconds,
            require_cs_foreground=require_cs_foreground,
            require_fullscreen=require_fullscreen,
            monitor=monitor,
        ):
            snapshot = _build_strict_state_snapshot(
                gsi_payload=gsi_data.payload,
                gsi_received_at_ns=gsi_data.received_at_ns,
                max_gsi_stale_seconds=strict_gsi_max_stale_seconds,
                require_cs_foreground=require_cs_foreground,
                require_fullscreen=require_fullscreen,
                monitor=monitor,
            )
            emit_status({"phase": "recording", **snapshot})
            # 严格模式下仅跳过当前无效帧，不再立刻终止整条 episode。
            log(f"[警告] episode {ep} 严格条件丢失；跳过当前帧")
            done = done or stopper.should_stop(gsi_data.payload)

            elapsed = time.perf_counter() - tick_begin
            sleep_time = max(0.0, frame_dt - elapsed)
            if sleep_time > 0:
                time.sleep(sleep_time)
            continue

        if strict_in_game_only:
            snapshot = _build_strict_state_snapshot(
                gsi_payload=gsi_data.payload,
                gsi_received_at_ns=gsi_data.received_at_ns,
                max_gsi_stale_seconds=strict_gsi_max_stale_seconds,
                require_cs_foreground=require_cs_foreground,
                require_fullscreen=require_fullscreen,
                monitor=monitor,
            )
            emit_status({"phase": "recording", **snapshot})

        frame = capture_frame(sct, monitor, args.width, args.height)
        state = extract_state(gsi_data.payload)
        action_sample = input_logger.sample()

        now = time.time_ns()
        done = done or stopper.should_stop(gsi_data.payload)

        writer.append_step(
            frame=frame,
            state=state,
            action={
                "keys": action_sample.keys,
                "mouse_dx": action_sample.mouse_dx,
                "mouse_dy": action_sample.mouse_dy,
                "mouse_lmb": action_sample.mouse_lmb,
                "mouse_rmb": action_sample.mouse_rmb,
                "wheel": action_sample.wheel,
                "weapon_slot": action_sample.weapon_slot,
            },
            done=done,
            timestamp_ns=now,
        )

        elapsed = time.perf_counter() - tick_begin
        sleep_time = max(0.0, frame_dt - elapsed)
        if sleep_time > 0:
            time.sleep(sleep_time)

    writer.end_episode()
    log(f"[信息] episode {ep} 已结束")


def run(
    args: argparse.Namespace,
    stop_event: threading.Event | None = None,
    log_callback: Callable[[str], None] | None = None,
    status_callback: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    """采集主入口。

    输入:
        args: 全部录制参数。
        stop_event: 外部停止信号（可选）。
        log_callback: 日志回调（可选）。
        status_callback: 严格模式状态回调（可选）。
    输出:
        无。持续录制直到停止，并在 finally 中执行资源清理。
    """
    def log(msg: str) -> None:
        if log_callback is not None:
            log_callback(msg)
        else:
            print(msg)

    def emit_status(payload: dict[str, Any]) -> None:
        if status_callback is not None:
            status_callback(payload)

    # 使用 GSI 方式获取游戏数据
    from collector.gsi_server import GSIReceiver
    gsi = GSIReceiver(host=args.gsi_host, port=args.gsi_port, token=args.gsi_token)
    gsi.start()
    print("[信息] 使用 GSI 方式获取游戏数据")

    input_logger = InputLogger()
    input_logger.start()

    key_dim = len(InputLogger.KEY_ORDER)
    writer: EpisodeWriter | None = None
    current_output_path: str | None = None
    episodes_recorded = 0
    maybe_warn_low_memory = _build_low_memory_warner(args, log)

    try:
        with mss.mss() as sct:
            mon_idx, monitor = _resolve_monitor(sct, args.monitor)

            strict_in_game_only, strict_gsi_max_stale_seconds, require_cs_foreground, require_fullscreen = (
                _read_strict_options(args)
            )

            log(f"[信息] 采集显示器索引={mon_idx} 区域={monitor}")
            if strict_in_game_only:
                log(
                    "[信息] 已启用严格录制: 要求局内 live"
                    f", GSI 陈旧阈值<= {strict_gsi_max_stale_seconds:.2f}s"
                    f", 要求前台窗口={require_cs_foreground}"
                    f", 要求全屏匹配={require_fullscreen}"
                )
                emit_status({"phase": "strict_wait", "valid": False, "reasons": ["waiting_for_strict_gate"]})

            ep = args.start_episode
            while True:
                if stop_event is not None and stop_event.is_set():
                    log("[信息] 在 episode 开始前收到停止请求")
                    break

                maybe_warn_low_memory()

                pre_gate_result = _run_pre_episode_gates(
                    ep=ep,
                    args=args,
                    gsi=gsi,
                    stop_event=stop_event,
                    log=log,
                    emit_status=emit_status,
                    strict_in_game_only=strict_in_game_only,
                    strict_gsi_max_stale_seconds=strict_gsi_max_stale_seconds,
                    require_cs_foreground=require_cs_foreground,
                    require_fullscreen=require_fullscreen,
                    monitor=monitor,
                )
                if pre_gate_result == "stop":
                    break
                if pre_gate_result == "skip":
                    continue

                writer, current_output_path = _ensure_writer_for_episode(
                    args=args,
                    ep=ep,
                    key_dim=key_dim,
                    writer=writer,
                    current_output_path=current_output_path,
                )

                _record_episode(
                    ep=ep,
                    args=args,
                    sct=sct,
                    monitor=monitor,
                    mon_idx=mon_idx,
                    gsi=gsi,
                    input_logger=input_logger,
                    writer=writer,
                    output_path=current_output_path,
                    stop_event=stop_event,
                    maybe_warn_low_memory=maybe_warn_low_memory,
                    log=log,
                    emit_status=emit_status,
                    strict_in_game_only=strict_in_game_only,
                    strict_gsi_max_stale_seconds=strict_gsi_max_stale_seconds,
                    require_cs_foreground=require_cs_foreground,
                    require_fullscreen=require_fullscreen,
                )
                episodes_recorded += 1
                ep += 1
    finally:
        if writer is not None:
            writer.close()
        if episodes_recorded == 0:
            log("[信息] 停止前未录到任何 episode；输出文件会在第一个 episode 开始时才创建")
        input_logger.stop()


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。

    输出:
        argparse.ArgumentParser 实例。
    """
    parser = argparse.ArgumentParser(description="采集 CS:GO 模仿学习数据并写入 HDF5")
    parser.add_argument("--output", type=str, default="dataset.h5", help="输出 HDF5 文件")
    parser.add_argument("--episode-seconds", type=int, default=240, help="每条 episode 的秒数上限")
    parser.add_argument("--start-episode", type=int, default=0, help="episode 起始 ID")
    parser.add_argument(
        "--episode-stop-mode",
        type=str,
        choices=["time", "round", "match"],
        default="match",
        help="episode 结束方式：固定时长 / 一整回合 / 整场结束",
    )
    parser.add_argument(
        "--episodes-per-file",
        type=int,
        default=0,
        help="按 episode 数分片输出；<=0 表示全部写入一个文件",
    )
    parser.add_argument(
        "--wait-for-player-ready-start",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="每个 episode 开始前等待本地玩家存在且阵营为 T/CT（默认开启）",
    )
    parser.add_argument(
        "--wait-for-round-live-start",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="每个 episode 开始前等待新回合进入 live（默认开启）",
    )
    parser.add_argument(
        "--start-wait-seconds",
        type=float,
        default=120.0,
        help="开录门控最大等待秒数，超时后回退为立即开录",
    )
    parser.add_argument("--fps", type=int, default=30, help="采样帧率")
    parser.add_argument("--width", type=int, default=320, help="画面宽度")
    parser.add_argument("--height", type=int, default=180, help="画面高度")
    parser.add_argument("--monitor", type=int, default=1, help="mss 显示器索引（1 为主屏）")
    parser.add_argument("--gsi-host", type=str, default="127.0.0.1")
    parser.add_argument("--gsi-port", type=int, default=5000)
    parser.add_argument("--gsi-token", type=str, default="")
    parser.add_argument(
        "--strict-in-game-only",
        action="store_true",
        help="严格模式：仅在 GSI 新鲜且处于局内 live 时录制；超时将跳过 episode",
    )
    parser.add_argument(
        "--strict-gsi-max-stale-seconds",
        type=float,
        default=1.0,
        help="严格模式专用：最新 GSI 数据允许的最大陈旧秒数",
    )
    parser.add_argument(
        "--require-cs-foreground",
        action="store_true",
        help="严格模式专用：要求当前前台窗口为 Counter-Strike",
    )
    parser.add_argument(
        "--require-fullscreen",
        action="store_true",
        help="严格模式专用：要求前台窗口尺寸与采集显示器匹配",
    )
    parser.add_argument(
        "--memory-warn-available-mb",
        type=int,
        default=1024,
        help="可用内存低于该阈值(MB)时报警；<=0 关闭报警",
    )
    parser.add_argument(
        "--memory-warn-interval-seconds",
        type=float,
        default=30.0,
        help="低内存报警最小间隔秒数",
    )
    return parser


if __name__ == "__main__":
    run(build_parser().parse_args())
