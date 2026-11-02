"""中文向量检索：用 fastembed + BAAI/bge-small-zh-v1.5 替代 chromadb 默认的英文 MiniLM。

为什么要换：chromadb 默认 onnx-MiniLM-L6-v2 是英文模型，
中文语义检索很弱（实测问"迷路迷境和笛哨"，召回到的是"衣着"和"数字"卡）。

用法（app 里自动使用）：
    from zh_embedding import ZhEmbeddingFunction
    collection = client.get_or_create_collection(name=..., embedding_function=ZhEmbeddingFunction())
"""

from __future__ import annotations

import os
import threading

# 模型从镜像下载（直连 HF 经常超时）
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

MODEL_NAME = "BAAI/bge-small-zh-v1.5"

# BGE 中文模型推荐的查询指令（检索时加上，效果更好）
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                _model = TextEmbedding(model_name=MODEL_NAME)
    return _model


class ZhEmbeddingFunction:
    """chromadb 兼容的中文 embedding（实现 embed_documents / embed_query / __call__）。"""

    def __init__(self, model_name: str = MODEL_NAME) -> None:
        self._model_name = model_name

    # chromadb 0.4+ 会以 embed_documents(input=...) / embed_query(input=...) 调用
    def embed_documents(self, input):  # noqa: A002
        texts = [input] if isinstance(input, str) else list(input)
        model = _get_model()
        return [list(map(float, vec)) for vec in model.embed(texts)]

    def embed_query(self, input):  # noqa: A002
        texts = [input] if isinstance(input, str) else list(input)
        model = _get_model()
        return [
            list(map(float, vec))
            for vec in model.query_embed([QUERY_INSTRUCTION + text for text in texts])
        ]

    # 兼容旧接口
    def __call__(self, input):  # noqa: A002
        return self.embed_documents(input)

    @staticmethod
    def name() -> str:
        return "zh-fastembed-bge-small-zh"

    def is_legacy(self) -> bool:
        return False


def warm_up() -> None:
    """预加载模型（避免第一次检索等太久）。"""
    try:
        _get_model()
    except Exception:
        pass
