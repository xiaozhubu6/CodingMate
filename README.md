# fastapi-shop

小型电商 API 示例：FastAPI + Redis 缓存 + MySQL 持久层。

## 本地运行

```bash
docker compose up -d redis
uvicorn app.main:app --reload
pytest tests/ -q
```


## 已知问题

- /health 偶发 ConnectionError（排查中，见 issue #42）
- Redis 连接池未设置超时与重试


.venv/bin/python -m pytest tests/test_web_live_structure.py tests/test_server_bridge.py -q