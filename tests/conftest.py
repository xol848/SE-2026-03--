# -*- coding: utf-8 -*-
"""确保运行 pytest 时项目根目录可被导入。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
