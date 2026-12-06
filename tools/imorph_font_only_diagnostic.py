#!/usr/bin/env python3
"""Dedicated launcher for the font-only diagnostic build."""
import os
import sys
import traceback

os.environ["IMORPH_FONT_ONLY"] = "1"

import imorph_china_zhcn_patcher as patcher


if __name__ == "__main__":
    try:
        raise SystemExit(patcher.main())
    except SystemExit:
        raise
    except Exception as exc:
        print()
        print("诊断补丁生成失败：", exc)
        traceback.print_exc()
        patcher.pause()
        raise SystemExit(1)
