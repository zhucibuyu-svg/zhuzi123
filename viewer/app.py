from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)


@dataclass
class EpisodeInfo:
    name: str
    length: int


class H5Dataset:
    def __init__(self) -> None:
        self.h5: h5py.File | None = None
        self.episodes: list[EpisodeInfo] = []

    def close(self) -> None:
        if self.h5 is not None:
            self.h5.close()
            self.h5 = None
            self.episodes = []

    def open(self, path: str, mode: str = "r+") -> None:
        self.close()
        self.h5 = h5py.File(path, mode)

        if "episodes" not in self.h5:
            raise ValueError("无效文件：缺少顶层 'episodes' 分组")

        items: list[EpisodeInfo] = []
        for ep_name in sorted(self.h5["episodes"].keys()):
            ep_group = self.h5["episodes"][ep_name]
            if "frames" not in ep_group:
                continue
            length = int(ep_group["frames"].shape[0])
            items.append(EpisodeInfo(name=ep_name, length=length))

        if not items:
            raise ValueError("未找到包含 frames 的有效 episode")

        self.episodes = items

    def delete_episode(self, episode_name: str) -> None:
        """删除指定的episode"""
        h5 = self._ensure_open()
        if episode_name in h5["episodes"]:
            del h5["episodes"][episode_name]
            # 更新episodes列表
            self.episodes = [ep for ep in self.episodes if ep.name != episode_name]

    def delete_empty_episodes(self) -> list[str]:
        """删除所有帧数为0的episode"""
        h5 = self._ensure_open()
        deleted_episodes = []
        
        # 收集所有帧数为0的episode
        empty_episodes = []
        for ep_name in h5["episodes"].keys():
            ep_group = h5["episodes"][ep_name]
            if "frames" in ep_group:
                length = int(ep_group["frames"].shape[0])
                if length == 0:
                    empty_episodes.append(ep_name)

        # 删除这些episode
        for ep_name in empty_episodes:
            del h5["episodes"][ep_name]
            deleted_episodes.append(ep_name)

        # 更新episodes列表
        self.episodes = [ep for ep in self.episodes if ep.name not in deleted_episodes]
        
        return deleted_episodes

    def _ensure_open(self) -> h5py.File:
        if self.h5 is None:
            raise RuntimeError("数据集尚未打开")
        return self.h5

    def episode_group(self, episode_name: str) -> h5py.Group:
        h5 = self._ensure_open()
        return h5["episodes"][episode_name]

    def frame(self, episode_name: str, step: int) -> np.ndarray:
        ep = self.episode_group(episode_name)
        arr = np.asarray(ep["frames"][step], dtype=np.uint8)
        if arr.ndim != 3 or arr.shape[2] != 3:
            raise ValueError(f"帧尺寸异常：{arr.shape}")
        return arr

    def scalar_or_list(self, value: Any) -> Any:
        arr = np.asarray(value)
        if arr.ndim == 0:
            item = arr.item()
            if isinstance(item, (np.integer, np.floating, np.bool_)):
                return item.item()
            return item
        return arr.tolist()

    def step_info(self, episode_name: str, step: int) -> dict[str, Any]:
        ep = self.episode_group(episode_name)

        timestamps = ep["timestamps_ns"]
        done = ep["done"]
        state_group = ep["state"]
        action_group = ep["action"]

        state_data = {
            key: self.scalar_or_list(state_group[key][step])
            for key in sorted(state_group.keys())
        }
        action_data = {
            key: self.scalar_or_list(action_group[key][step])
            for key in sorted(action_group.keys())
        }

        return {
            "timestamp_ns": self.scalar_or_list(timestamps[step]),
            "done": bool(done[step]),
            "state": state_data,
            "action": action_data,
        }


def frame_to_qpixmap(frame_rgb: np.ndarray, target_width: int, target_height: int) -> QPixmap:
    h, w, _ = frame_rgb.shape
    bytes_per_line = 3 * w
    image = QImage(frame_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888).copy()
    pixmap = QPixmap.fromImage(image)
    if target_width > 0 and target_height > 0:
        pixmap = pixmap.scaled(target_width, target_height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return pixmap


class DatasetViewerWindow(QMainWindow):
    KEY_ORDER = ["w", "a", "s", "d", "space", "ctrl", "shift", "r", "e", "q", "f", "g", "1", "2", "3", "4"]

    def __init__(self, initial_path: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("CS 数据查看器 (PySide6)")
        self.resize(1300, 820)

        self.dataset = H5Dataset()
        self.current_episode: EpisodeInfo | None = None
        self.current_step = 0
        self.key_labels: dict[str, QLabel] = {}

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.on_timer_tick)

        self._build_ui()

        if initial_path:
            self.load_file(initial_path)

    def _build_ui(self) -> None:
        toolbar = QToolBar("主工具栏")
        self.addToolBar(toolbar)

        open_action = QAction("打开 HDF5", self)
        open_action.triggered.connect(self.on_open_file_clicked)
        toolbar.addAction(open_action)

        # 添加删除功能按钮
        delete_action = QAction("删除当前回合", self)
        delete_action.triggered.connect(self.on_delete_current_episode)
        toolbar.addAction(delete_action)

        delete_empty_action = QAction("删除空回合", self)
        delete_empty_action.triggered.connect(self.on_delete_empty_episodes)
        toolbar.addAction(delete_empty_action)

        # 添加压缩文件功能按钮
        compress_action = QAction("压缩文件", self)
        compress_action.triggered.connect(self.on_compress_file)
        toolbar.addAction(compress_action)

        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)

        file_row = QHBoxLayout()
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("请选择数据集 .h5 文件")
        browse_btn = QPushButton("浏览")
        browse_btn.clicked.connect(self.on_open_file_clicked)
        load_btn = QPushButton("加载")
        load_btn.clicked.connect(self.on_load_clicked)
        file_row.addWidget(self.file_path_edit)
        file_row.addWidget(browse_btn)
        file_row.addWidget(load_btn)
        root_layout.addLayout(file_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        root_layout.addWidget(splitter, stretch=1)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.addWidget(QLabel("回合列表"))
        self.episode_list = QListWidget()
        self.episode_list.currentTextChanged.connect(self.on_episode_selected)
        left_layout.addWidget(self.episode_list)
        splitter.addWidget(left_panel)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)

        self.frame_label = QLabel("暂无画面")
        self.frame_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.frame_label.setMinimumHeight(420)
        self.frame_label.setStyleSheet("background:#111; color:#ddd; border:1px solid #444;")
        right_layout.addWidget(self.frame_label, stretch=4)

        controls = QHBoxLayout()
        self.prev_btn = QPushButton("上一帧")
        self.prev_btn.clicked.connect(self.on_prev)
        self.play_btn = QPushButton("播放")
        self.play_btn.setCheckable(True)
        self.play_btn.toggled.connect(self.on_play_toggled)
        self.next_btn = QPushButton("下一帧")
        self.next_btn.clicked.connect(self.on_next)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 60)
        self.fps_spin.setValue(10)
        self.fps_spin.valueChanged.connect(self.on_fps_changed)

        self.step_label = QLabel("帧: -")

        controls.addWidget(self.prev_btn)
        controls.addWidget(self.play_btn)
        controls.addWidget(self.next_btn)
        controls.addWidget(QLabel("回放 FPS"))
        controls.addWidget(self.fps_spin)
        controls.addStretch(1)
        controls.addWidget(self.step_label)
        right_layout.addLayout(controls)

        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setMinimum(0)
        self.step_slider.setMaximum(0)
        self.step_slider.sliderMoved.connect(self.on_slider_moved)
        right_layout.addWidget(self.step_slider)

        action_vis_panel = QWidget()
        action_vis_layout = QVBoxLayout(action_vis_panel)
        action_vis_layout.setContentsMargins(0, 0, 0, 0)

        action_vis_layout.addWidget(QLabel("动作可视化"))

        key_grid = QGridLayout()
        for idx, key_name in enumerate(self.KEY_ORDER):
            row = idx // 8
            col = idx % 8
            label = QLabel(key_name.upper())
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumHeight(28)
            label.setStyleSheet("background:#2b2b2b; color:#bdbdbd; border:1px solid #4a4a4a; border-radius:4px;")
            key_grid.addWidget(label, row, col)
            self.key_labels[key_name] = label
        action_vis_layout.addLayout(key_grid)

        mouse_row = QHBoxLayout()
        self.mouse_lmb_label = QLabel("LMB: 0")
        self.mouse_rmb_label = QLabel("RMB: 0")
        self.mouse_dxdy_label = QLabel("dx: 0, dy: 0")
        self.mouse_wheel_label = QLabel("wheel: 0")

        for widget in [self.mouse_lmb_label, self.mouse_rmb_label, self.mouse_dxdy_label, self.mouse_wheel_label]:
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            widget.setMinimumHeight(28)
            widget.setStyleSheet("background:#202020; color:#d6d6d6; border:1px solid #464646; border-radius:4px; padding:2px 8px;")
            mouse_row.addWidget(widget)
        action_vis_layout.addLayout(mouse_row)

        right_layout.addWidget(action_vis_panel)

        text_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.meta_text = QTextEdit()
        self.meta_text.setReadOnly(True)
        self.meta_text.setPlaceholderText("当前帧元信息")
        self.state_text = QTextEdit()
        self.state_text.setReadOnly(True)
        self.state_text.setPlaceholderText("状态字段")
        self.action_text = QTextEdit()
        self.action_text.setReadOnly(True)
        self.action_text.setPlaceholderText("动作字段")

        text_splitter.addWidget(self.meta_text)
        text_splitter.addWidget(self.state_text)
        text_splitter.addWidget(self.action_text)
        right_layout.addWidget(text_splitter, stretch=3)

        splitter.addWidget(right_panel)
        splitter.setSizes([240, 1060])

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.timer.stop()
        self.dataset.close()
        super().closeEvent(event)

    def on_open_file_clicked(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(self, "打开 HDF5 数据集", "", "HDF5 文件 (*.h5 *.hdf5)")
        if selected:
            self.file_path_edit.setText(selected)
            self.load_file(selected)

    def on_load_clicked(self) -> None:
        path = self.file_path_edit.text().strip()
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> None:
        try:
            self.dataset.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "加载失败", str(exc))
            return

        self.file_path_edit.setText(path)
        self.episode_list.clear()
        for item in self.dataset.episodes:
            self.episode_list.addItem(f"{item.name} (帧数={item.length})")

        if self.dataset.episodes:
            self.episode_list.setCurrentRow(0)

    def on_delete_current_episode(self) -> None:
        """删除当前选中的episode"""
        if not self.current_episode:
            QMessageBox.warning(self, "警告", "请先选择一个回合")
            return

        # 确认删除
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除回合 {self.current_episode.name} 吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                self.dataset.delete_episode(self.current_episode.name)
                # 更新UI
                self.episode_list.clear()
                for item in self.dataset.episodes:
                    self.episode_list.addItem(f"{item.name} (帧数={item.length})")
                
                if self.dataset.episodes:
                    self.episode_list.setCurrentRow(0)
                else:
                    self.current_episode = None
                    self.render_current_step()
                
                QMessageBox.information(self, "成功", f"回合 {self.current_episode.name if self.current_episode else ''} 已删除")
            except Exception as exc:
                QMessageBox.critical(self, "删除失败", f"删除回合时出错: {exc}")

    def on_delete_empty_episodes(self) -> None:
        """删除所有空episode"""
        try:
            deleted_episodes = self.dataset.delete_empty_episodes()
            # 更新UI
            self.episode_list.clear()
            for item in self.dataset.episodes:
                self.episode_list.addItem(f"{item.name} (帧数={item.length})")
            
            if self.dataset.episodes:
                self.episode_list.setCurrentRow(0)
            else:
                self.current_episode = None
                self.render_current_step()
            
            if deleted_episodes:
                QMessageBox.information(self, "成功", f"已删除 {len(deleted_episodes)} 个空回合\n\n注意：删除数据后文件大小不会立即减小，需要压缩文件来释放空间。")
            else:
                QMessageBox.information(self, "信息", "没有发现空回合")
        except Exception as exc:
            QMessageBox.critical(self, "删除失败", f"删除空回合时出错: {exc}")

    def on_compress_file(self) -> None:
        """压缩文件，释放删除数据后占用的空间"""
        if not self.file_path_edit.text().strip():
            QMessageBox.warning(self, "警告", "请先打开一个HDF5文件")
            return

        # 确认压缩
        reply = QMessageBox.question(
            self, "确认压缩", 
            "压缩文件会创建一个新文件并复制数据，这可能需要一些时间。确定要继续吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                import tempfile
                import shutil
                
                # 获取当前文件路径
                current_path = self.file_path_edit.text().strip()
                
                # 创建临时文件
                with tempfile.NamedTemporaryFile(suffix=".h5", delete=False) as temp_file:
                    temp_path = temp_file.name
                
                # 关闭当前文件
                self.dataset.close()
                
                # 打开原文件和新文件
                with h5py.File(current_path, "r") as src, h5py.File(temp_path, "w") as dst:
                    # 复制顶层组
                    src.copy("episodes", dst)
                
                # 用新文件替换旧文件
                import os
                import shutil
                # 使用shutil.copy2()来处理跨驱动器的复制
                shutil.copy2(temp_path, current_path)
                # 删除临时文件
                os.remove(temp_path)
                
                # 重新打开文件
                self.load_file(current_path)
                
                QMessageBox.information(self, "成功", "文件压缩完成，已释放删除数据占用的空间")
            except Exception as exc:
                QMessageBox.critical(self, "压缩失败", f"压缩文件时出错: {exc}")
                # 重新打开原文件
                if self.file_path_edit.text().strip():
                    self.load_file(self.file_path_edit.text().strip())

    def _episode_info_from_label(self, text: str) -> EpisodeInfo | None:
        if not text:
            return None
        ep_name = text.split(" ", 1)[0]
        for ep in self.dataset.episodes:
            if ep.name == ep_name:
                return ep
        return None

    def on_episode_selected(self, text: str) -> None:
        ep = self._episode_info_from_label(text)
        self.current_episode = ep
        self.current_step = 0
        self.play_btn.setChecked(False)

        if ep is None:
            self.step_slider.setMaximum(0)
            self.render_current_step()
            return

        self.step_slider.setMaximum(max(0, ep.length - 1))
        self.step_slider.setValue(0)
        self.render_current_step()

    def on_prev(self) -> None:
        if self.current_episode is None:
            return
        self.current_step = max(0, self.current_step - 1)
        self.step_slider.setValue(self.current_step)
        self.render_current_step()

    def on_next(self) -> None:
        if self.current_episode is None:
            return
        self.current_step = min(self.current_episode.length - 1, self.current_step + 1)
        self.step_slider.setValue(self.current_step)
        self.render_current_step()

    def on_slider_moved(self, value: int) -> None:
        if self.current_episode is None:
            return
        self.current_step = value
        self.render_current_step()

    def on_play_toggled(self, checked: bool) -> None:
        if checked:
            self.play_btn.setText("暂停")
            interval_ms = int(1000 / self.fps_spin.value())
            self.timer.start(max(1, interval_ms))
        else:
            self.play_btn.setText("播放")
            self.timer.stop()

    def on_fps_changed(self, value: int) -> None:
        if self.play_btn.isChecked():
            self.timer.start(max(1, int(1000 / value)))

    def on_timer_tick(self) -> None:
        if self.current_episode is None:
            self.play_btn.setChecked(False)
            return

        if self.current_step >= self.current_episode.length - 1:
            self.play_btn.setChecked(False)
            return

        self.current_step += 1
        self.step_slider.setValue(self.current_step)
        self.render_current_step()

    def render_current_step(self) -> None:
        if self.current_episode is None:
            self.frame_label.setText("未选择回合")
            self.meta_text.clear()
            self.state_text.clear()
            self.action_text.clear()
            self.step_label.setText("帧: -")
            return

        try:
            frame = self.dataset.frame(self.current_episode.name, self.current_step)
            info = self.dataset.step_info(self.current_episode.name, self.current_step)
        except Exception as exc:
            self.frame_label.setText(f"渲染失败: {exc}")
            return

        pixmap = frame_to_qpixmap(frame, self.frame_label.width() - 8, self.frame_label.height() - 8)
        self.frame_label.setPixmap(pixmap)

        self.meta_text.setPlainText(
            json.dumps(
                {
                    "episode": self.current_episode.name,
                    "step": self.current_step,
                    "episode_length": self.current_episode.length,
                    "timestamp_ns": info["timestamp_ns"],
                    "done": info["done"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        self.state_text.setPlainText(json.dumps(info["state"], ensure_ascii=False, indent=2))
        self.action_text.setPlainText(json.dumps(info["action"], ensure_ascii=False, indent=2))
        self.render_action_visuals(info["action"])
        self.step_label.setText(f"帧: {self.current_step} / {self.current_episode.length - 1}")

    def _set_indicator(self, label: QLabel, active: bool, text: str) -> None:
        if active:
            label.setStyleSheet("background:#0f6a3d; color:#f2fff8; border:1px solid #1fb56b; border-radius:4px;")
        else:
            label.setStyleSheet("background:#2b2b2b; color:#bdbdbd; border:1px solid #4a4a4a; border-radius:4px;")
        label.setText(text)

    def render_action_visuals(self, action: dict[str, Any]) -> None:
        # 将动作向量映射为按键/鼠标状态，便于快速肉眼核对标签正确性。
        keys = action.get("keys", [])
        if not isinstance(keys, list):
            keys = []

        for idx, key_name in enumerate(self.KEY_ORDER):
            is_pressed = bool(idx < len(keys) and int(keys[idx]) != 0)
            label = self.key_labels[key_name]
            self._set_indicator(label, is_pressed, key_name.upper())

        lmb = bool(action.get("mouse_lmb", False))
        rmb = bool(action.get("mouse_rmb", False))
        mouse_dx = int(action.get("mouse_dx", 0) or 0)
        mouse_dy = int(action.get("mouse_dy", 0) or 0)
        wheel = int(action.get("wheel", 0) or 0)

        self._set_indicator(self.mouse_lmb_label, lmb, f"LMB: {1 if lmb else 0}")
        self._set_indicator(self.mouse_rmb_label, rmb, f"RMB: {1 if rmb else 0}")
        self.mouse_dxdy_label.setStyleSheet("background:#202020; color:#d6d6d6; border:1px solid #464646; border-radius:4px; padding:2px 8px;")
        self.mouse_wheel_label.setStyleSheet("background:#202020; color:#d6d6d6; border:1px solid #464646; border-radius:4px; padding:2px 8px;")
        self.mouse_dxdy_label.setText(f"dx: {mouse_dx}, dy: {mouse_dy}")
        self.mouse_wheel_label.setText(f"wheel: {wheel}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PySide6 数据查看器：浏览 CS 模仿学习 HDF5 数据集")
    parser.add_argument("--input", type=str, default="", help="数据集 .h5 文件路径")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    app = QApplication([])
    window = DatasetViewerWindow(initial_path=args.input if args.input else None)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
