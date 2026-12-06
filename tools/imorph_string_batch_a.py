#!/usr/bin/env python3
"""Launcher for translation batch A diagnostic build."""
import os
import imorph_china_zhcn_patcher as patcher

os.environ["IMORPH_TRANSLATION_BATCH"] = "A"

if __name__ == "__main__":
    raise SystemExit(patcher.main())
