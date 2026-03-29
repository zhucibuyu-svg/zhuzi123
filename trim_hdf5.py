#!/usr/bin/env python3
"""
修剪 HDF5 数据集文件，删除帧数为 0 或无效的 episode
"""

import argparse
import h5py
import numpy as np
from pathlib import Path


def trim_hdf5(input_path: str, output_path: str | None = None) -> None:
    """
    修剪 HDF5 文件，删除帧数为 0 的 episode
    
    Args:
        input_path: 输入 HDF5 文件路径
        output_path: 输出 HDF5 文件路径，如果为 None 则覆盖原文件
    """
    input_path = Path(input_path)
    if not input_path.exists():
        raise FileNotFoundError(f"输入文件不存在: {input_path}")
    
    if output_path is None:
        output_path = input_path
    else:
        output_path = Path(output_path)
    
    # 读取输入文件
    with h5py.File(input_path, 'r') as h5_in:
        if 'episodes' not in h5_in:
            raise ValueError("无效文件：缺少顶层 'episodes' 分组")
        
        # 收集有效的 episode
        valid_episodes = []
        total_episodes = 0
        deleted_episodes = 0
        
        for ep_name in sorted(h5_in['episodes'].keys()):
            total_episodes += 1
            ep_group = h5_in['episodes'][ep_name]
            
            # 检查是否有 frames 数据集且帧数大于 0
            if 'frames' in ep_group:
                length = int(ep_group['frames'].shape[0])
                if length > 0:
                    valid_episodes.append((ep_name, ep_group))
                else:
                    deleted_episodes += 1
                    print(f"删除无效 episode: {ep_name} (帧数={length})")
            else:
                deleted_episodes += 1
                print(f"删除无效 episode: {ep_name} (缺少 frames 数据集)")
        
        print(f"总 episode 数: {total_episodes}")
        print(f"有效 episode 数: {len(valid_episodes)}")
        print(f"删除的 episode 数: {deleted_episodes}")
        
        if not valid_episodes:
            raise ValueError("未找到有效 episode")
        
        # 创建输出文件
        with h5py.File(output_path, 'w') as h5_out:
            # 创建 episodes 分组
            episodes_group = h5_out.create_group('episodes')
            
            # 复制有效 episode
            for ep_name, ep_group in valid_episodes:
                new_ep_group = episodes_group.create_group(ep_name)
                for ds_name in ep_group.keys():
                    if ds_name == 'frames':
                        # 复制 frames 数据集
                        data = ep_group[ds_name][:]
                        new_ep_group.create_dataset(
                            ds_name,
                            data=data,
                            compression="gzip",
                            compression_opts=4
                        )
                    else:
                        # 复制其他数据集
                        new_ep_group.create_dataset(
                            ds_name,
                            data=ep_group[ds_name][:]
                        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="修剪 HDF5 数据集文件")
    parser.add_argument("input", help="输入 HDF5 文件路径")
    parser.add_argument("--output", help="输出 HDF5 文件路径 (默认覆盖输入文件)")
    
    args = parser.parse_args()
    trim_hdf5(args.input, args.output)