from __future__ import annotations

import argparse
from dataclasses import dataclass

import h5py
import numpy as np


@dataclass
class ValidationResult:
    errors: list[str]
    warnings: list[str]


def validate_episode(ep_name: str, ep_group: h5py.Group) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    required_root = ["frames", "timestamps_ns", "done", "state", "action"]
    for key in required_root:
        if key not in ep_group:
            errors.append(f"{ep_name}: 缺少 '{key}'")

    if errors:
        return ValidationResult(errors=errors, warnings=warnings)

    frames = ep_group["frames"]
    timestamps = ep_group["timestamps_ns"]
    done = ep_group["done"]
    state = ep_group["state"]
    action = ep_group["action"]

    length = int(frames.shape[0])
    if length == 0:
        errors.append(f"{ep_name}: episode 为空")
        return ValidationResult(errors=errors, warnings=warnings)

    if timestamps.shape[0] != length:
        errors.append(f"{ep_name}: timestamps 长度 {timestamps.shape[0]} != frames 长度 {length}")
    if done.shape[0] != length:
        errors.append(f"{ep_name}: done 长度 {done.shape[0]} != frames 长度 {length}")

    for key in state.keys():
        ds_len = int(state[key].shape[0])
        if ds_len != length:
            errors.append(f"{ep_name}: state/{key} 长度 {ds_len} != frames 长度 {length}")

    for key in action.keys():
        ds_len = int(action[key].shape[0])
        if ds_len != length:
            errors.append(f"{ep_name}: action/{key} 长度 {ds_len} != frames 长度 {length}")

    ts_np = np.asarray(timestamps[:], dtype=np.int64)
    ts_diff = np.diff(ts_np)
    if np.any(ts_diff < 0):
        errors.append(f"{ep_name}: timestamps 不是单调不减")

    done_np = np.asarray(done[:], dtype=bool)
    if not bool(done_np[-1]):
        warnings.append(f"{ep_name}: 最后一步 done 标记为 False")
    if np.count_nonzero(done_np[:-1]) > 0:
        warnings.append(f"{ep_name}: 在最后一步之前出现 done=True")

    if frames.dtype != np.uint8:
        warnings.append(f"{ep_name}: frames 数据类型为 {frames.dtype}，期望 uint8")
    if len(frames.shape) != 4 or frames.shape[-1] != 3:
        warnings.append(f"{ep_name}: frames 形状为 {frames.shape}，期望 [T,H,W,3]")

    return ValidationResult(errors=errors, warnings=warnings)


def validate_file(h5_path: str) -> int:
    all_errors: list[str] = []
    all_warnings: list[str] = []

    with h5py.File(h5_path, "r") as h5:
        if "episodes" not in h5:
            print("[错误] 缺少顶层分组: episodes")
            return 2

        episodes = h5["episodes"]
        if len(episodes.keys()) == 0:
            print("[错误] 未找到任何 episode")
            return 2

        for ep_name in sorted(episodes.keys()):
            result = validate_episode(ep_name, episodes[ep_name])
            all_errors.extend(result.errors)
            all_warnings.extend(result.warnings)

    for item in all_warnings:
        print(f"[警告] {item}")
    for item in all_errors:
        print(f"[错误] {item}")

    print(
        f"[汇总] warnings={len(all_warnings)} errors={len(all_errors)}"
    )
    return 1 if all_errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 CS:GO 模仿学习 HDF5 数据集")
    parser.add_argument("--input", type=str, required=True, help="HDF5 数据集文件路径")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    raise SystemExit(validate_file(args.input))
