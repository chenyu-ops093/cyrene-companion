"""jieba_fast.posseg 兼容模块：转发到 jieba.posseg。"""

from jieba.posseg import *  # noqa: F401,F403
import jieba.posseg as _posseg

cut = _posseg.cut
lcut = _posseg.lcut
pair = _posseg.pair
dt = getattr(_posseg, "dt", None)
postokenizer = getattr(_posseg, "postokenizer", None)
