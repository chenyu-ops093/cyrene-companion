# tests/ —— 能重复跑的测试

```powershell
python -m unittest discover -s tests -t . -v
```

`python check.py` 会自动跑这一套，所以平时不用单独跑。

## 为什么不是 pytest

pytest 没装在这个环境里，而这几条测试的价值不值得为它多一个依赖。
用标准库 `unittest`，谁拿到都能跑。

## 现在有什么

| 文件 | 测什么 | 花不花钱 / 要不要网 |
| --- | --- | --- |
| `test_sandbox_memory.py` | 删记忆只动 `test_sandbox_db/`，不碰真实 `chroma_db/` | 离线、免费 |
| `test_rag.py` | 长期记忆库能打开、公开方法都在（**只读**） | 离线、免费（要下载/加载 embedding 模型） |
| `test_weather.py` | 和风天气 geo + now 两个接口 | 要网；没配 `QWEATHER_API_KEY` 自动跳过 |
| `test_heavy.py` | 「重话抽屉」判据：天气/浓词/越界不收，问天气不掏心，轮换与冷却，按人隔离 | 离线、免费（用临时目录，不碰真实 `heavy_lines.json`） |

## 什么不进这里

- **要花钱的**（真调模型）不放这儿，放 `scripts/eval/`，用 `python check.py --eval` 跑。
- 原来根目录那个 `_who_test.py`（让她看贴纸认人）已经挪到 `tools/who_test.py`——
  它会真调模型，属于"手动探针"，不是回归测试。

## 加测试的规矩

1. 文件名 `test_*.py`，类继承 `unittest.TestCase`。
2. **默认不许联网、不许调模型、不许写真实数据目录。** 要网的用 `unittest.skipUnless(环境变量, "原因")`。
3. 测试要能在别人的机器上跑：不依赖你本地 `sessions.db` 或 `chroma_db/` 里有什么。
