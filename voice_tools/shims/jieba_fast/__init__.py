"""jieba_fast 兼容包（转发到纯 Python 的 jieba）。

GPT-SoVITS 的中文前端会 `import jieba_fast as jieba` 和 `import jieba_fast.posseg as psg`，
但 jieba_fast 是 C 扩展、没有 MSVC 编不出来。它和 jieba 的 API 一致，这里直接转发。
"""

import jieba as _jieba
from jieba import *  # noqa: F401,F403

cut = _jieba.cut
cut_for_search = _jieba.cut_for_search
lcut = _jieba.lcut
lcut_for_search = _jieba.lcut_for_search
Tokenizer = _jieba.Tokenizer
dt = _jieba.dt
initialize = _jieba.initialize
load_userdict = _jieba.load_userdict
set_dictionary = _jieba.set_dictionary
