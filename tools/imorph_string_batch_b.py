#!/usr/bin/env python3
"""Launcher for translation batch B diagnostic build."""
import os
import imorph_china_zhcn_patcher as patcher

os.environ["IMORPH_TRANSLATION_BATCH"] = "B"

if __name__ == "__main__":
    raise SystemExit(patcher.main())
