from __future__ import annotations

import argparse
import threading
from datetime import datetime
from pathlib import Path
import sys

# 添加项目根目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from PySide6.QtCore import QObject, QSettings, QThread, Signal, Slot, QMetaObject, Qt, Q_ARG
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QComboBox,
    QSpinBox,
    QDoubleSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# 导入热键监听库
try:
    from pynput import keyboard
except ImportError:
    keyboard = None
    print("[警告] pynput 库未安装，热键功能将不可用")

from collector.capture_loop import run as capture_run


class RecorderWorker(QObject):
    finished = Signal()
    log = Signal(str)
    failed = Signal(str)
    strict_status = Signal(object)

    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__()
        self.args = args
        self.stop_event = threading.Event()

    @Slot()
    def run(self) -> None:
        try:
            capture_run(
                self.args,
                stop_event=self.stop_event,
                log_callback=self.log.emit,
                status_callback=self.strict_status.emit,
            )
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self.finished.emit()

    def request_stop(self) -> None:
        self.stop_event.set()


class SettingsDialog(QDialog):
    DEFAULTS: dict[str, object] = {
        "episode_seconds": 240,
        "stop_mode": "match",
        "wait_player_ready": True,
        "wait_round_live": True,
        "start_wait_seconds": 120.0,
        "fps": 30,
        "width": 320,
        "height": 180,
        "monitor": 1,
        "gsi_host": "127.0.0.1",
        "gsi_port": 5000,
        "gsi_token": "",
        "strict_in_game_only": False,
        "strict_gsi_max_stale_seconds": 1.0,
        "require_cs_foreground": False,
        "require_fullscreen": False,
        "hotkey_start": "f9",
        "hotkey_stop": "f11",
    }

    def __init__(self, values: dict[str, object], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(520, 420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.episode_seconds_spin = QSpinBox()
        self.episode_seconds_spin.setRange(1, 86400)
        self.episode_seconds_spin.setValue(int(values.get("episode_seconds", self.DEFAULTS["episode_seconds"])))

        self.stop_mode_combo = QComboBox()
        self.stop_mode_combo.addItems(["time", "round", "match"])
        stop_mode = str(values.get("stop_mode", self.DEFAULTS["stop_mode"]))
        idx = self.stop_mode_combo.findText(stop_mode)
        if idx >= 0:
            self.stop_mode_combo.setCurrentIndex(idx)

        self.wait_player_ready_check = QCheckBox("等待玩家就绪后开录")
        self.wait_player_ready_check.setChecked(bool(values.get("wait_player_ready", self.DEFAULTS["wait_player_ready"])))

        self.wait_round_live_check = QCheckBox("等待回合 live 后开录")
        self.wait_round_live_check.setChecked(bool(values.get("wait_round_live", self.DEFAULTS["wait_round_live"])))

        self.start_wait_seconds_spin = QDoubleSpinBox()
        self.start_wait_seconds_spin.setRange(1.0, 3600.0)
        self.start_wait_seconds_spin.setSingleStep(1.0)
        self.start_wait_seconds_spin.setValue(float(values.get("start_wait_seconds", self.DEFAULTS["start_wait_seconds"])))

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 120)
        self.fps_spin.setValue(int(values.get("fps", self.DEFAULTS["fps"])))

        self.width_spin = QSpinBox()
        self.width_spin.setRange(64, 3840)
        self.width_spin.setValue(int(values.get("width", self.DEFAULTS["width"])))

        self.height_spin = QSpinBox()
        self.height_spin.setRange(64, 2160)
        self.height_spin.setValue(int(values.get("height", self.DEFAULTS["height"])))

        self.monitor_spin = QSpinBox()
        self.monitor_spin.setRange(0, 16)
        self.monitor_spin.setValue(int(values.get("monitor", self.DEFAULTS["monitor"])))

        self.gsi_host_edit = QLineEdit(str(values.get("gsi_host", self.DEFAULTS["gsi_host"])))

        self.gsi_port_spin = QSpinBox()
        self.gsi_port_spin.setRange(1, 65535)
        self.gsi_port_spin.setValue(int(values.get("gsi_port", self.DEFAULTS["gsi_port"])))

        self.gsi_token_edit = QLineEdit(str(values.get("gsi_token", self.DEFAULTS["gsi_token"])))

        self.strict_in_game_only_check = QCheckBox("严格模式")
        self.strict_in_game_only_check.setChecked(
            bool(values.get("strict_in_game_only", self.DEFAULTS["strict_in_game_only"]))
        )

        self.strict_gsi_max_stale_spin = QDoubleSpinBox()
        self.strict_gsi_max_stale_spin.setRange(0.1, 10.0)
        self.strict_gsi_max_stale_spin.setSingleStep(0.1)
        self.strict_gsi_max_stale_spin.setValue(
            float(values.get("strict_gsi_max_stale_seconds", self.DEFAULTS["strict_gsi_max_stale_seconds"]))
        )

        self.require_cs_foreground_check = QCheckBox("要求 CS 在前台")
        self.require_cs_foreground_check.setChecked(
            bool(values.get("require_cs_foreground", self.DEFAULTS["require_cs_foreground"]))
        )

        self.require_fullscreen_check = QCheckBox("要求全屏匹配")
        self.require_fullscreen_check.setChecked(
            bool(values.get("require_fullscreen", self.DEFAULTS["require_fullscreen"]))
        )

        self.hotkey_start_edit = QLineEdit(str(values.get("hotkey_start", self.DEFAULTS["hotkey_start"])))
        self.hotkey_stop_edit = QLineEdit(str(values.get("hotkey_stop", self.DEFAULTS["hotkey_stop"])))

        form.addRow("每条时长(秒)", self.episode_seconds_spin)
        form.addRow("结束模式", self.stop_mode_combo)
        form.addRow("开录等待上限(秒)", self.start_wait_seconds_spin)
        form.addRow("fps", self.fps_spin)
        form.addRow("width", self.width_spin)
        form.addRow("height", self.height_spin)
        form.addRow("显示器索引", self.monitor_spin)
        form.addRow("玩家就绪门控", self.wait_player_ready_check)
        form.addRow("回合 live 门控", self.wait_round_live_check)
        form.addRow("gsi-host", self.gsi_host_edit)
        form.addRow("gsi-port", self.gsi_port_spin)
        form.addRow("gsi-token", self.gsi_token_edit)
        form.addRow("严格模式", self.strict_in_game_only_check)
        form.addRow("GSI 最大陈旧秒数", self.strict_gsi_max_stale_spin)
        form.addRow("严格要求前台", self.require_cs_foreground_check)
        form.addRow("严格要求全屏", self.require_fullscreen_check)
        form.addRow("开始录制热键", self.hotkey_start_edit)
        form.addRow("停止录制热键", self.hotkey_stop_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        restore_btn = buttons.addButton("恢复默认", QDialogButtonBox.ResetRole)
        restore_btn.clicked.connect(self.restore_defaults)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @Slot()
    def restore_defaults(self) -> None:
        self.episode_seconds_spin.setValue(int(self.DEFAULTS["episode_seconds"]))
        stop_mode = str(self.DEFAULTS["stop_mode"])
        idx = self.stop_mode_combo.findText(stop_mode)
        if idx >= 0:
            self.stop_mode_combo.setCurrentIndex(idx)
        self.wait_player_ready_check.setChecked(bool(self.DEFAULTS["wait_player_ready"]))
        self.wait_round_live_check.setChecked(bool(self.DEFAULTS["wait_round_live"]))
        self.start_wait_seconds_spin.setValue(float(self.DEFAULTS["start_wait_seconds"]))
        self.fps_spin.setValue(int(self.DEFAULTS["fps"]))
        self.width_spin.setValue(int(self.DEFAULTS["width"]))
        self.height_spin.setValue(int(self.DEFAULTS["height"]))
        self.monitor_spin.setValue(int(self.DEFAULTS["monitor"]))
        self.gsi_host_edit.setText(str(self.DEFAULTS["gsi_host"]))
        self.gsi_port_spin.setValue(int(self.DEFAULTS["gsi_port"]))
        self.gsi_token_edit.setText(str(self.DEFAULTS["gsi_token"]))
        self.strict_in_game_only_check.setChecked(bool(self.DEFAULTS["strict_in_game_only"]))
        self.strict_gsi_max_stale_spin.setValue(float(self.DEFAULTS["strict_gsi_max_stale_seconds"]))
        self.require_cs_foreground_check.setChecked(bool(self.DEFAULTS["require_cs_foreground"]))
        self.require_fullscreen_check.setChecked(bool(self.DEFAULTS["require_fullscreen"]))
        self.hotkey_start_edit.setText(str(self.DEFAULTS["hotkey_start"]))
        self.hotkey_stop_edit.setText(str(self.DEFAULTS["hotkey_stop"]))

    def values(self) -> dict[str, object]:
        return {
            "episode_seconds": self.episode_seconds_spin.value(),
            "stop_mode": self.stop_mode_combo.currentText(),
            "wait_player_ready": self.wait_player_ready_check.isChecked(),
            "wait_round_live": self.wait_round_live_check.isChecked(),
            "start_wait_seconds": self.start_wait_seconds_spin.value(),
            "fps": self.fps_spin.value(),
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
            "monitor": self.monitor_spin.value(),
            "gsi_host": self.gsi_host_edit.text().strip() or "127.0.0.1",
            "gsi_port": self.gsi_port_spin.value(),
            "gsi_token": self.gsi_token_edit.text(),
            "strict_in_game_only": self.strict_in_game_only_check.isChecked(),
            "strict_gsi_max_stale_seconds": self.strict_gsi_max_stale_spin.value(),
            "require_cs_foreground": self.require_cs_foreground_check.isChecked(),
            "require_fullscreen": self.require_fullscreen_check.isChecked(),
            "hotkey_start": self.hotkey_start_edit.text().strip(),
            "hotkey_stop": self.hotkey_stop_edit.text().strip(),
        }


class RecorderWindow(QMainWindow):
    SETTINGS_ORG = "cs-data"
    SETTINGS_APP = "recorder-ui"

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CS 数据录制工具 (PySide6)")
        self.resize(920, 780)

        self.settings = QSettings(self.SETTINGS_ORG, self.SETTINGS_APP)

        self.thread: QThread | None = None
        self.worker: RecorderWorker | None = None

        self.episode_seconds = 240
        self.stop_mode = "match"
        self.wait_player_ready = True
        self.wait_round_live = True
        self.start_wait_seconds = 120.0
        self.fps = 30
        self.width = 320
        self.height = 180
        self.monitor = 1
        self.gsi_host = "127.0.0.1"
        self.gsi_port = 5000  # 与 gamestate_integration_reactbot.cfg 配置一致
        self.gsi_token = ""
        self.strict_in_game_only = False
        self.strict_gsi_max_stale_seconds = 1.0
        self.require_cs_foreground = False
        self.require_fullscreen = False
        self.hotkey_start = "f9"
        self.hotkey_stop = "f11"
        self.hotkey_listener = None
        self.cs2_dir = ""  # CS2 游戏目录

        self._build_ui()
        self._load_settings()
        # 检查并生成 gamestate_integration_reactbot.cfg 文件
        self._check_gsi_config_file()
        self._start_hotkey_listener()

    def _check_gsi_config_file(self) -> None:
        """检查目标文件夹下是否有 gamestate_integration_reactbot.cfg 文件，如果没有则自动生成"""
        import os
        import sys
        import shutil
        
        # 源配置文件路径
        # 处理 PyInstaller 打包后的情况
        if hasattr(sys, '_MEIPASS'):
            # 当应用程序被打包时，使用临时目录中的文件
            source_config = os.path.join(sys._MEIPASS, "gamestate_integration_reactbot.cfg")
            self._append_log(f"[调试] 打包模式，源配置文件路径: {source_config}")
        else:
            # 当应用程序未被打包时，使用相对路径
            source_config = os.path.join(os.path.dirname(os.path.dirname(__file__)), "gamestate_integration_reactbot.cfg")
            self._append_log(f"[调试] 未打包模式，源配置文件路径: {source_config}")
        
        # 目标配置文件路径（CSGO 配置文件夹）
        # 优先使用用户在UI中选择的CS2游戏目录
        cs2_dir = self.cs2_dir_edit.text().strip()
        target_dir = ""
        
        if cs2_dir:
            # 如果用户指定了CS2目录，使用用户指定的路径
            # 检查路径是否已经包含 game 目录
            import os
            # 获取路径的最后一个目录名
            last_dir = os.path.basename(cs2_dir)
            if last_dir.lower() == "game":
                # 如果路径已经以 game 目录结尾，直接添加 csgo\cfg
                target_dir = os.path.join(cs2_dir, "csgo", "cfg")
            else:
                # 否则添加 game\csgo\cfg
                target_dir = os.path.join(cs2_dir, "game", "csgo", "cfg")
            self._append_log(f"[调试] 用户指定的CS2目录: {cs2_dir}")
            self._append_log(f"[调试] 构建的目标配置文件夹路径: {target_dir}")
        else:
            # 否则尝试默认路径
            # 优先检查 D 盘 Steam 路径
            target_dir = "D:\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\cfg"
            if not os.path.exists(target_dir):
                # 检查 C 盘 Steam 路径
                target_dir = "C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\cfg"
            self._append_log(f"[调试] 使用默认路径: {target_dir}")
        
        target_config = os.path.join(target_dir, "gamestate_integration_reactbot.cfg")
        self._append_log(f"[调试] 目标配置文件路径: {target_config}")
        
        if os.path.exists(source_config):
            self._append_log(f"[调试] 源配置文件存在: {source_config}")
            if not os.path.exists(target_dir):
                self._append_log(f"[警告] CSGO 配置文件夹不存在: {target_dir}")
                # 尝试创建目录
                try:
                    os.makedirs(target_dir, exist_ok=True)
                    self._append_log(f"[信息] 已创建配置文件夹: {target_dir}")
                except Exception as e:
                    self._append_log(f"[错误] 创建配置文件夹失败: {e}")
                    return
            
            if not os.path.exists(target_config):
                try:
                    shutil.copy2(source_config, target_config)
                    self._append_log(f"[信息] 已生成 gamestate_integration_reactbot.cfg 文件到: {target_config}")
                except Exception as e:
                    self._append_log(f"[错误] 生成 gamestate_integration_reactbot.cfg 文件失败: {e}")
                    # 尝试使用不同的复制方法
                    try:
                        with open(source_config, 'r') as src_file:
                            content = src_file.read()
                        with open(target_config, 'w') as dst_file:
                            dst_file.write(content)
                        self._append_log(f"[信息] 使用文件读写方式生成配置文件成功: {target_config}")
                    except Exception as e2:
                        self._append_log(f"[错误] 使用文件读写方式生成配置文件失败: {e2}")
            else:
                self._append_log(f"[信息] gamestate_integration_reactbot.cfg 文件已存在: {target_config}")
                # 验证文件内容
                try:
                    with open(target_config, 'r') as f:
                        content = f.read()
                    if "reactbot" in content and "http://127.0.0.1:5000" in content:
                        self._append_log(f"[信息] 配置文件内容正确")
                    else:
                        self._append_log(f"[警告] 配置文件内容可能不正确，将重新生成")
                        try:
                            shutil.copy2(source_config, target_config)
                            self._append_log(f"[信息] 已重新生成配置文件")
                        except Exception as e:
                            self._append_log(f"[错误] 重新生成配置文件失败: {e}")
                except Exception as e:
                    self._append_log(f"[错误] 读取配置文件失败: {e}")
        else:
            self._append_log(f"[错误] 源配置文件不存在: {source_config}")
            # 尝试直接创建配置文件
            try:
                config_content = '''"reactbot"
{
    "uri" "http://127.0.0.1:5000"
    "timeout" "1.1"
    "buffer"  "0.1"
    "throttle" "0.1"
    "heartbeat" "30.0"
    "data"
    {
        "provider"                 "1"
        "map"                      "1"
        "map_round_wins"           "1"
        "round"                    "1"
        "phase_countdowns"         "1"
        "player_id"                "1"
        "player_state"             "1"
        "player_position"          "1"
        "player_weapons"           "1"
        "player_match_stats"       "1"
        "player_activity"          "1"
        "server"                   "1"
        "allgrenades"              "1"
        "bomb"                     "1"
    }
}''' 
                if not os.path.exists(target_dir):
                    os.makedirs(target_dir, exist_ok=True)
                with open(target_config, 'w') as f:
                    f.write(config_content)
                self._append_log(f"[信息] 已直接创建配置文件: {target_config}")
            except Exception as e:
                self._append_log(f"[错误] 直接创建配置文件失败: {e}")

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        path_group = QGroupBox("路径设置")
        path_form = QFormLayout(path_group)

        # 输出目录
        out_row = QHBoxLayout()
        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setPlaceholderText("请选择输出目录")
        out_browse = QPushButton("浏览目录")
        out_browse.clicked.connect(self.on_browse_output_dir)
        out_row.addWidget(self.output_dir_edit)
        out_row.addWidget(out_browse)

        # CS2 游戏目录
        cs2_row = QHBoxLayout()
        self.cs2_dir_edit = QLineEdit()
        self.cs2_dir_edit.setPlaceholderText("请选择 CS2 游戏目录")
        cs2_browse = QPushButton("浏览 CS2 目录")
        cs2_browse.clicked.connect(self.on_browse_cs2_dir)
        cs2_row.addWidget(self.cs2_dir_edit)
        cs2_row.addWidget(cs2_browse)

        path_form.addRow("输出目录", out_row)
        path_form.addRow("CS2 游戏目录", cs2_row)
        layout.addWidget(path_group)

        settings_menu = self.menuBar().addMenu("设置")
        open_settings_action = settings_menu.addAction("打开设置")
        open_settings_action.triggered.connect(self.on_open_settings)

        settings_hint = QLabel("录制参数和 GSI 配置：顶部菜单 -> 设置 -> 打开设置")
        layout.addWidget(settings_hint)

        control_row = QHBoxLayout()
        self.status_label = QLabel("空闲")
        self.strict_dot = QLabel(" ")
        self.strict_dot.setFixedWidth(14)
        self.strict_text = QLabel("严格模式：空闲")
        self.start_btn = QPushButton("开始录制")
        self.start_btn.clicked.connect(self.on_start_clicked)
        self.stop_btn = QPushButton("停止")
        self.stop_btn.clicked.connect(self.on_stop_clicked)
        self.stop_btn.setEnabled(False)

        control_row.addWidget(self.status_label)
        control_row.addSpacing(8)
        control_row.addWidget(self.strict_dot)
        control_row.addWidget(self.strict_text)
        control_row.addStretch(1)
        control_row.addWidget(self.start_btn)
        control_row.addWidget(self.stop_btn)
        layout.addLayout(control_row)

        self._set_strict_indicator(None, "严格模式：空闲")

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setPlaceholderText("运行日志")
        layout.addWidget(self.log_text, stretch=1)



    def _start_hotkey_listener(self):
        """启动热键监听器"""
        if keyboard is None:
            return
        
        # 停止之前的监听器
        self._stop_hotkey_listener()
        
        # 创建热键监听器
        try:
            def on_press(key):
                try:
                    # 处理特殊键
                    if hasattr(key, 'name'):
                        key_name = key.name
                        if key_name == self.hotkey_start:
                            self._trigger_start()
                        elif key_name == self.hotkey_stop:
                            self._trigger_stop()
                    # 处理普通字符键
                    elif hasattr(key, 'char') and key.char:
                        key_char = key.char.lower()
                        if key_char == self.hotkey_start:
                            self._trigger_start()
                        elif key_char == self.hotkey_stop:
                            self._trigger_stop()
                except Exception as e:
                    self._append_log(f"[错误] 热键处理失败: {e}")
            
            self.hotkey_listener = keyboard.Listener(on_press=on_press)
            self.hotkey_listener.start()
            self._append_log(f"[信息] 热键监听器已启动，开始热键: {self.hotkey_start}, 停止热键: {self.hotkey_stop}")
        except Exception as e:
            self._append_log(f"[错误] 启动热键监听器失败: {e}")
            self.hotkey_listener = None

    def _stop_hotkey_listener(self):
        """停止热键监听器"""
        if self.hotkey_listener:
            try:
                self.hotkey_listener.stop()
                self.hotkey_listener = None
            except Exception:
                pass
    
    def _trigger_start(self):
        """通过热键触发开始录制"""
        # 确保在主线程中执行
        QMetaObject.invokeMethod(self, "_do_start", Qt.QueuedConnection)
    
    @Slot()
    def _do_start(self):
        """在主线程中执行开始录制"""
        if not self.output_dir_edit.text().strip():
            self._append_log("[错误] 请先设置输出目录")
            return
        self.on_start_clicked()
    
    def _trigger_stop(self):
        """通过热键触发停止录制"""
        # 确保在主线程中执行
        QMetaObject.invokeMethod(self, "on_stop_clicked", Qt.QueuedConnection)

    def _append_log(self, text: str) -> None:
        # 确保在主线程中更新UI
        QMetaObject.invokeMethod(self.log_text, "append", Qt.QueuedConnection, Q_ARG(str, text))

    def _set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.status_label.setText("运行中" if running else "空闲")
        if not running:
            self._set_strict_indicator(None, "严格模式：空闲")

    def _set_strict_indicator(self, state: bool | None, text: str) -> None:
        # 三态指示灯：有效(绿)/无效(黄)/未知或关闭(灰)
        if state is True:
            color = "#1f8f4d"
        elif state is False:
            color = "#b8860b"
        else:
            color = "#6b7280"
        self.strict_dot.setStyleSheet(
            f"background:{color}; border-radius:7px; min-width:14px; min-height:14px; max-width:14px; max-height:14px;"
        )
        self.strict_text.setText(text)

    def _strict_reason_to_zh(self, reason: str) -> str:
        reason_map = {
            "gsi_stale_or_missing": "GSI 过期或缺失",
            "not_live_in_game": "不在局内 live",
            "cs_not_foreground": "CS 不在前台",
            "not_fullscreen_on_target_monitor": "未在目标显示器全屏",
            "strict_state_lost": "严格条件丢失",
            "strict_gate_timeout": "严格门控超时",
            "waiting_for_strict_gate": "等待严格门控",
        }
        return reason_map.get(reason, reason)

    def _save_settings(self) -> None:
        self.settings.setValue("output_dir", self.output_dir_edit.text().strip())
        self.settings.setValue("cs2_dir", self.cs2_dir_edit.text().strip())

        self.settings.setValue("episode_seconds", self.episode_seconds)
        self.settings.setValue("stop_mode", self.stop_mode)
        self.settings.setValue("wait_player_ready", self.wait_player_ready)
        self.settings.setValue("wait_round_live", self.wait_round_live)
        self.settings.setValue("start_wait_seconds", self.start_wait_seconds)

        self.settings.setValue("fps", self.fps)
        self.settings.setValue("width", self.width)
        self.settings.setValue("height", self.height)
        self.settings.setValue("monitor", self.monitor)

        self.settings.setValue("gsi_host", self.gsi_host)
        self.settings.setValue("gsi_port", self.gsi_port)
        self.settings.setValue("gsi_token", self.gsi_token)
        self.settings.setValue("strict_in_game_only", self.strict_in_game_only)
        self.settings.setValue("strict_gsi_max_stale_seconds", self.strict_gsi_max_stale_seconds)
        self.settings.setValue("require_cs_foreground", self.require_cs_foreground)
        self.settings.setValue("require_fullscreen", self.require_fullscreen)
        self.settings.setValue("hotkey_start", self.hotkey_start)
        self.settings.setValue("hotkey_stop", self.hotkey_stop)

    def _load_settings(self) -> None:
        self.output_dir_edit.setText(self.settings.value("output_dir", "", str))
        self.cs2_dir_edit.setText(self.settings.value("cs2_dir", "", str))

        self.episode_seconds = int(self.settings.value("episode_seconds", 240))
        self.stop_mode = self.settings.value("stop_mode", "match", str)
        self.wait_player_ready = self.settings.value("wait_player_ready", True, bool)
        self.wait_round_live = self.settings.value("wait_round_live", True, bool)
        self.start_wait_seconds = float(self.settings.value("start_wait_seconds", 120.0))

        self.fps = int(self.settings.value("fps", 30))
        self.width = int(self.settings.value("width", 320))
        self.height = int(self.settings.value("height", 180))
        self.monitor = int(self.settings.value("monitor", 1))

        self.gsi_host = self.settings.value("gsi_host", "127.0.0.1", str)
        self.gsi_port = int(self.settings.value("gsi_port", 5000))
        self.gsi_token = self.settings.value("gsi_token", "", str)
        self.strict_in_game_only = self.settings.value("strict_in_game_only", False, bool)
        self.strict_gsi_max_stale_seconds = float(self.settings.value("strict_gsi_max_stale_seconds", 1.0))
        self.require_cs_foreground = self.settings.value("require_cs_foreground", False, bool)
        self.require_fullscreen = self.settings.value("require_fullscreen", False, bool)
        self.hotkey_start = self.settings.value("hotkey_start", "f9", str)
        self.hotkey_stop = self.settings.value("hotkey_stop", "f11", str)

    @Slot()
    def on_open_settings(self) -> None:
        dialog = SettingsDialog(
            {
                "episode_seconds": self.episode_seconds,
                "stop_mode": self.stop_mode,
                "wait_player_ready": self.wait_player_ready,
                "wait_round_live": self.wait_round_live,
                "start_wait_seconds": self.start_wait_seconds,
                "fps": self.fps,
                "width": self.width,
                "height": self.height,
                "monitor": self.monitor,
                "gsi_host": self.gsi_host,
                "gsi_port": self.gsi_port,
                "gsi_token": self.gsi_token,
                "strict_in_game_only": self.strict_in_game_only,
                "strict_gsi_max_stale_seconds": self.strict_gsi_max_stale_seconds,
                "require_cs_foreground": self.require_cs_foreground,
                "require_fullscreen": self.require_fullscreen,
                "hotkey_start": self.hotkey_start,
                "hotkey_stop": self.hotkey_stop,
            },
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return

        values = dialog.values()
        self.episode_seconds = int(values["episode_seconds"])
        self.stop_mode = str(values["stop_mode"])
        self.wait_player_ready = bool(values["wait_player_ready"])
        self.wait_round_live = bool(values["wait_round_live"])
        self.start_wait_seconds = float(values["start_wait_seconds"])
        self.fps = int(values["fps"])
        self.width = int(values["width"])
        self.height = int(values["height"])
        self.monitor = int(values["monitor"])
        self.gsi_host = str(values["gsi_host"])
        self.gsi_port = int(values["gsi_port"])
        self.gsi_token = str(values["gsi_token"])
        self.strict_in_game_only = bool(values["strict_in_game_only"])
        self.strict_gsi_max_stale_seconds = float(values["strict_gsi_max_stale_seconds"])
        self.require_cs_foreground = bool(values["require_cs_foreground"])
        self.require_fullscreen = bool(values["require_fullscreen"])
        self.hotkey_start = str(values["hotkey_start"])
        self.hotkey_stop = str(values["hotkey_stop"])
        self._save_settings()
        # 重启热键监听器以应用新的热键设置
        self._stop_hotkey_listener()
        self._start_hotkey_listener()
        self._append_log("[信息] 设置已更新")

    def _build_args(self) -> argparse.Namespace:
        output_dir_text = self.output_dir_edit.text().strip()
        if not output_dir_text:
            raise ValueError("必须先选择输出目录")
        output_dir = Path(output_dir_text)
        output_dir.mkdir(parents=True, exist_ok=True)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_name = f"dataset_{stamp}.h5"

        output_path = output_dir / output_name

        return argparse.Namespace(
            output=str(output_path),
            episode_seconds=self.episode_seconds,
            start_episode=0,
            episode_stop_mode=self.stop_mode,
            episodes_per_file=0,
            wait_for_player_ready_start=self.wait_player_ready,
            wait_for_round_live_start=self.wait_round_live,
            start_wait_seconds=self.start_wait_seconds,
            fps=self.fps,
            width=self.width,
            height=self.height,
            monitor=self.monitor,
            gsi_host=self.gsi_host.strip() or "127.0.0.1",
            gsi_port=self.gsi_port,
            gsi_token=self.gsi_token,
            strict_in_game_only=self.strict_in_game_only,
            strict_gsi_max_stale_seconds=self.strict_gsi_max_stale_seconds,
            require_cs_foreground=self.require_cs_foreground,
            require_fullscreen=self.require_fullscreen,
        )

    @Slot()
    def on_browse_output_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "选择输出目录", self.output_dir_edit.text().strip() or "")
        if selected:
            self.output_dir_edit.setText(selected)

    @Slot()
    def on_browse_cs2_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "选择 CS2 游戏目录", self.cs2_dir_edit.text().strip() or "")
        if selected:
            self.cs2_dir_edit.setText(selected)
            # 保存设置
            self._save_settings()
            # 重新检查GSI配置文件
            self._check_gsi_config_file()

    @Slot()
    def on_start_clicked(self) -> None:
        try:
            args = self._build_args()
        except Exception as exc:
            QMessageBox.warning(self, "参数错误", str(exc))
            return

        self._save_settings()
        self.log_text.clear()
        self._append_log(f"[信息] 输出文件: {args.output}")

        self.thread = QThread(self)
        self.worker = RecorderWorker(args)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.log.connect(self._append_log)
        self.worker.strict_status.connect(self.on_strict_status)
        self.worker.failed.connect(self.on_worker_failed)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)

        self._set_running(True)
        if args.strict_in_game_only:
            self._set_strict_indicator(False, "严格模式：等待满足录制条件")
        else:
            self._set_strict_indicator(None, "严格模式：已关闭")
        self.thread.start()

    @Slot()
    def on_stop_clicked(self) -> None:
        if self.worker is not None:
            self._append_log("[信息] 用户请求停止录制")
            self.worker.request_stop()

    @Slot(str)
    def on_worker_failed(self, err: str) -> None:
        self._append_log(f"[错误] {err}")
        QMessageBox.critical(self, "录制失败", err)

    @Slot(object)
    def on_strict_status(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return

        valid = bool(payload.get("valid", False))
        phase = str(payload.get("phase", ""))
        reasons = payload.get("reasons", [])
        if not isinstance(reasons, list):
            reasons = []

        if valid:
            self._set_strict_indicator(True, "严格模式：条件满足（录制中）")
            return

        if phase == "recording":
            reason_text = ", ".join(self._strict_reason_to_zh(str(x)) for x in reasons) if reasons else "条件不满足"
            self._set_strict_indicator(False, f"严格模式：录制中条件失效（{reason_text}）")
            return

        reason_text = ", ".join(self._strict_reason_to_zh(str(x)) for x in reasons) if reasons else "等待中"
        self._set_strict_indicator(False, f"严格模式：等待中（{reason_text}）")

    @Slot()
    def on_worker_finished(self) -> None:
        self._append_log("[信息] 录制线程已结束")
        self._set_running(False)
        self.worker = None
        self.thread = None

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._save_settings()
        if self.worker is not None:
            self.worker.request_stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication([])
    window = RecorderWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
