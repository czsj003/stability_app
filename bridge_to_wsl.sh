#!/bin/bash
# 参数：颜色 + 落子序列
color=$1
shift
moves=("$@")

# 转到你的 WSL 目录
cd /home/czsj003/kg/KataGo/cpp || exit 1

# 构造 GTP 输入
{
  for i in "${!moves[@]}"; do
    if (( i % 2 == 0 )); then
      echo "play B ${moves[$i]}"
    else
      echo "play W ${moves[$i]}"
    fi
  done
  echo "stability_score $color ${moves[-1]}"
} | python3 stability_score_gtp.py
