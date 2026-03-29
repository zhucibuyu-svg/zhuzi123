import time
from typing import Any

import h5py
import numpy as np


class EpisodeWriter:
    def __init__(self, h5_path: str, image_shape: tuple[int, int, int], key_dim: int) -> None:
        self.h5 = h5py.File(h5_path, "a")
        self.h5.attrs["schema_version"] = "csgoml_v1"
        self.h5.attrs["game"] = "csgo"
        self.h5.attrs["created_at_unix_ns"] = np.int64(time.time_ns())

        self.image_shape = image_shape
        self.key_dim = key_dim

        if "episodes" not in self.h5:
            self.h5.create_group("episodes")
        self.episodes = self.h5["episodes"]

        self.cur = None
        self.step = 0

    def start_episode(self, episode_id: int, metadata: dict[str, Any] | None = None) -> None:
        ep_name = f"ep_{episode_id:06d}"
        if ep_name in self.episodes:
            raise ValueError(f"episode 已存在：{ep_name}")

        ep = self.episodes.create_group(ep_name)
        h, w, c = self.image_shape

        ep.create_dataset(
            "frames",
            shape=(0, h, w, c),
            maxshape=(None, h, w, c),
            dtype=np.uint8,
            chunks=(1, h, w, c),
            compression="gzip",
            compression_opts=4,
        )

        ep.create_dataset("timestamps_ns", shape=(0,), maxshape=(None,), dtype=np.int64, chunks=True)
        ep.create_dataset("done", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)

        state = ep.create_group("state")
        state.create_dataset("health", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("armor", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("money", shape=(0,), maxshape=(None,), dtype=np.int32, chunks=True)
        state.create_dataset("ammo_clip", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("ammo_reserve", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("kills", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("deaths", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("assists", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("flashed", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("burning", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("round_kills", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("round_killhs", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        state.create_dataset("position", shape=(0, 3), maxshape=(None, 3), dtype=np.float32, chunks=True)
        state.create_dataset("view", shape=(0, 2), maxshape=(None, 2), dtype=np.float32, chunks=True)
        state.create_dataset("velocity", shape=(0, 3), maxshape=(None, 3), dtype=np.float32, chunks=True)
        state.create_dataset("is_scoped", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)
        state.create_dataset("is_defusing", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)
        state.create_dataset("is_planting", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)
        state.create_dataset("team", shape=(0,), maxshape=(None,), dtype=np.int8, chunks=True)

        action = ep.create_group("action")
        action.create_dataset("keys", shape=(0, self.key_dim), maxshape=(None, self.key_dim), dtype=np.uint8, chunks=True)
        action.create_dataset("mouse_dx", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        action.create_dataset("mouse_dy", shape=(0,), maxshape=(None,), dtype=np.int16, chunks=True)
        action.create_dataset("mouse_lmb", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)
        action.create_dataset("mouse_rmb", shape=(0,), maxshape=(None,), dtype=np.bool_, chunks=True)
        action.create_dataset("wheel", shape=(0,), maxshape=(None,), dtype=np.int8, chunks=True)
        action.create_dataset("weapon_slot", shape=(0,), maxshape=(None,), dtype=np.int8, chunks=True)

        if metadata:
            for key, value in metadata.items():
                ep.attrs[key] = value

        self.cur = ep
        self.step = 0

    def _append(self, dataset: h5py.Dataset, value: Any) -> None:
        try:
            # 确保 dataset.shape 是一个元组
            if isinstance(dataset.shape, tuple):
                # 对于多维数据集
                if len(dataset.shape) > 1:
                    # 扩展数据集维度
                    new_shape = (self.step + 1,) + dataset.shape[1:]
                    dataset.resize(new_shape)
                else:
                    # 对于一维数据集，传入元组形式
                    dataset.resize((self.step + 1,))
            else:
                # 对于一维数据集，传入元组形式
                dataset.resize((self.step + 1,))
            
            # 确保 value 是正确的类型
            try:
                if isinstance(value, (int, float, bool)):
                    # 对于标量值
                    dataset[self.step] = value
                elif hasattr(value, '__iter__') and not isinstance(value, (str, bytes)):
                    # 对于可迭代对象
                    dataset[self.step] = value
                else:
                    # 其他情况
                    dataset[self.step] = value
            except Exception as e:
                # 如果直接赋值失败，尝试使用不同的方法
                print(f"[警告] 直接赋值失败: {e}")
                print(f"  尝试使用替代方法赋值")
                # 对于标量值，尝试使用切片赋值
                if isinstance(value, (int, float, bool)):
                    dataset[self.step:self.step+1] = [value]
                else:
                    # 对于其他值，尝试使用切片赋值
                    dataset[self.step:self.step+1] = [value]
        except Exception as e:
            print(f"[错误] _append 方法出错: {e}")
            print(f"  数据集名称: {dataset.name}")
            print(f"  数据集形状: {dataset.shape}")
            print(f"  数据集形状类型: {type(dataset.shape)}")
            print(f"  值: {value}")
            print(f"  值类型: {type(value)}")
            import traceback
            traceback.print_exc()

    def append_step(
        self,
        frame: np.ndarray,
        state: dict[str, Any],
        action: dict[str, Any],
        done: bool,
        timestamp_ns: int | None = None,
    ) -> None:
        if self.cur is None:
            raise RuntimeError("请先调用 start_episode，再调用 append_step")

        if timestamp_ns is None:
            timestamp_ns = time.time_ns()

        ep = self.cur

        self._append(ep["frames"], frame)
        self._append(ep["timestamps_ns"], np.int64(timestamp_ns))
        self._append(ep["done"], np.bool_(done))

        state_group = ep["state"]
        self._append(state_group["health"], state["health"])
        self._append(state_group["armor"], state["armor"])
        self._append(state_group["money"], state["money"])
        self._append(state_group["ammo_clip"], state["ammo_clip"])
        self._append(state_group["ammo_reserve"], state["ammo_reserve"])
        self._append(state_group["kills"], state["kills"])
        self._append(state_group["deaths"], state["deaths"])
        self._append(state_group["assists"], state["assists"])
        self._append(state_group["flashed"], state["flashed"])
        self._append(state_group["burning"], state["burning"])
        self._append(state_group["round_kills"], state["round_kills"])
        self._append(state_group["round_killhs"], state["round_killhs"])
        self._append(state_group["position"], np.asarray(state["position"], dtype=np.float32))
        self._append(state_group["view"], np.asarray(state["view"], dtype=np.float32))
        self._append(state_group["velocity"], np.asarray(state["velocity"], dtype=np.float32))
        self._append(state_group["is_scoped"], np.bool_(state["is_scoped"]))
        self._append(state_group["is_defusing"], np.bool_(state["is_defusing"]))
        self._append(state_group["is_planting"], np.bool_(state["is_planting"]))
        self._append(state_group["team"], np.int8(state["team"]))

        action_group = ep["action"]
        self._append(action_group["keys"], np.asarray(action["keys"], dtype=np.uint8))
        self._append(action_group["mouse_dx"], np.int16(action["mouse_dx"]))
        self._append(action_group["mouse_dy"], np.int16(action["mouse_dy"]))
        self._append(action_group["mouse_lmb"], np.bool_(action["mouse_lmb"]))
        self._append(action_group["mouse_rmb"], np.bool_(action["mouse_rmb"]))
        self._append(action_group["wheel"], np.int8(action["wheel"]))
        self._append(action_group["weapon_slot"], np.int8(action["weapon_slot"]))

        self.step += 1

    def end_episode(self) -> None:
        # 每个 episode 结束后立即 flush，降低异常中断导致的数据丢失风险。
        self.cur = None
        self.step = 0
        self.h5.flush()

    def mark_last_done(self) -> None:
        if self.cur is None or self.step <= 0:
            return
        self.cur["done"][self.step - 1] = np.bool_(True)

    def close(self) -> None:
        self.h5.flush()
        self.h5.close()
