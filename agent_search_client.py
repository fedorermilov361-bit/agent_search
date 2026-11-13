"""
Клиент для вашего ИИ-агента к agent_search.py. Без зависимостей (только стандартная библиотека).

Два режима с ОДНИМ интерфейсом:

    from agent_search_client import connect
    c = connect()                                   # прямо в процессе: импортирует agent_search.py рядом (без сервера)
    c = connect("http://127.0.0.1:8000", api_key="...")   # через REST-сервер (python agent_search.py --serve)

    r = c.search("курс биткоина", n=5)                          # обычный поиск
    r = c.search("статья, где объясняют почему тают ледники", expand=True)   # поиск по описанию
    r = c.research("сравни X и Y", effort="deep")               # глубокое исследование (ждёт результата)
    job = c.start_research("вопрос")                            # в фоне
    for ev in c.stream(job["job_id"]): print(ev["event"], ev["data"].get("stage"))   # прогресс по ходу дела
    res = c.wait(job["job_id"])                                 # или просто дождаться
    col = c.collection("AI-стартапы", ["основан после 2022", "открытый код"], enrich=["сайт"], wait=True)
    m = c.monitor("новые релизы Rust", every_hours=12);  c.monitor_updates(m["monitor_id"])
    c.images("alpine glacier");  c.open("https://example.com");  c.similar("https://example.com")

Все методы синхронные. Для asyncio: `await asyncio.to_thread(c.search, ...)`.
"""
from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.request


class SearchError(RuntimeError):
    pass


class RestClient:
    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 300):
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout

    # ── низкий уровень
    def _req(self, method: str, path: str, body=None, params=None, stream=False):
        url = self.base + path
        if params:
            url += "?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items() if v is not None)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            raise SearchError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from None
        except urllib.error.URLError as e:
            raise SearchError(f"сервер недоступен: {e.reason}") from None
        if stream:
            return resp
        with resp:
            return json.loads(resp.read().decode("utf-8"))

    def _sse(self, path: str):
        resp = self._req("GET", path, stream=True)
        ev, data = "message", []
        with resp:
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line == "":
                    if data:
                        yield {"event": ev, "data": json.loads("\n".join(data))}
                    ev, data = "message", []
                elif line.startswith("event:"):
                    ev = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].lstrip())

    # ── поиск и чтение
    def search(self, query, n: int = 8, **kw):
        qs = [query] if isinstance(query, str) else list(query)
        return self._req("POST", "/search", {"queries": qs, "num_results": n, **kw})

    def open(self, url: str, **kw):
        return self._req("POST", "/open", {"url": url, **kw})

    def similar(self, url: str, n: int = 10, **kw):
        return self._req("POST", "/similar", {"url": url, "num_results": n, **kw})

    def answer(self, question: str, **kw):
        return self._req("POST", "/answer", {"question": question, **kw})

    def research(self, question: str, **kw):
        return self._req("POST", "/research", {"question": question, **kw})

    def images(self, query: str, n: int = 8):
        return self._req("POST", "/images", {"query": query, "num_results": n})

    # ── фоновые задачи
    def start_research(self, question: str, **kw):
        return self._req("POST", "/jobs/research", {"question": question, **kw})

    def job(self, job_id: str):
        return self._req("GET", f"/jobs/{job_id}")

    def cancel(self, job_id: str):
        return self._req("DELETE", f"/jobs/{job_id}")

    def stop(self, job_id: str):
        """Мягкая остановка исследования: вернётся частичный итог из собранного (partial=true)."""
        return self._req("POST", f"/jobs/{job_id}/stop")

    def stream(self, job_id: str):
        """События задачи: progress → … → done | failed (в data — статус и результат)."""
        yield from self._sse(f"/jobs/{job_id}/stream")

    def wait(self, job_id: str, poll: float = 1.5, timeout: float = 900, on_progress=None):
        t0, last = time.time(), None
        while True:
            j = self.job(job_id)
            if j.get("error") and "status" not in j:
                raise SearchError(j["error"])
            if on_progress and j["stage"] != last:
                last = j["stage"]
                on_progress(j)
            if j["status"] == "done":
                return j["result"]
            if j["status"] in ("failed", "cancelled"):
                raise SearchError(f"задача {j['status']}: {j.get('error')}")
            if time.time() - t0 > timeout:
                raise SearchError("ожидание задачи превысило таймаут")
            time.sleep(poll)

    # ── коллекции и мониторы
    def collection(self, query: str, criteria: list[str], *, wait: bool = False, timeout: float = 900, **kw):
        r = self._req("POST", "/collections", {"query": query, "criteria": criteria, **kw})
        if not wait:
            return r
        self.wait(r["job_id"], timeout=timeout)
        return self._req("GET", f"/collections/{r['collection_id']}")

    def collection_results(self, cid: str, only_matched: bool = True):
        return self._req("GET", f"/collections/{cid}", params={"only_matched": str(only_matched).lower()})

    def monitor(self, query: str, *, every_hours: float = 24, criteria=None, **kw):
        return self._req("POST", "/monitors", {"query": query, "interval_hours": every_hours, "criteria": criteria, **kw})

    def monitors(self):
        return self._req("GET", "/monitors")

    def monitor_check(self, mid: str):
        return self._req("POST", f"/monitors/{mid}/check")

    def monitor_updates(self, mid: str, only_unread: bool = True):
        return self._req("GET", f"/monitors/{mid}/updates", params={"only_unread": str(only_unread).lower()})

    def monitor_delete(self, mid: str):
        return self._req("DELETE", f"/monitors/{mid}")

    def health(self):
        return self._req("GET", "/health")


class LocalClient:
    """То же самое без сервера: вызывает функции agent_search напрямую (в отдельном event loop-потоке)."""

    def __init__(self, module=None):
        if module is None:
            import agent_search as module
        self.m = module
        import threading
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def _run(self, coro, timeout=None):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def search(self, query, n: int = 8, **kw):
        if "type" in kw:                      # у REST поле называется type (как у Exa), у функции — search_type
            kw["search_type"] = kw.pop("type")
        return self._run(self.m.search(query, n=n, **kw))

    def open(self, url, **kw):
        return self._run(self.m.fetch_page(url, kw.get("max_age_hours"), kw.get("max_chars")))

    def similar(self, url, n: int = 10, **kw):
        return self._run(self.m.find_similar(url, n, **kw))

    def answer(self, question, **kw):
        return self._run(self.m.answer(question, **kw))

    def research(self, question, **kw):
        return self._run(self.m.research(question, **kw))

    def images(self, query, n: int = 8):
        return self._run(self.m.image_search(query, n))

    def start_research(self, question, **kw):
        return self._run(self.m.research_start(question, **kw))

    def job(self, job_id):
        return self.m.job_status(job_id)

    def stop(self, job_id):
        self.loop.call_soon_threadsafe(self.m.job_stop, job_id)
        return {"id": job_id, "status": "stopping"}

    def cancel(self, job_id):
        self.loop.call_soon_threadsafe(self.m.job_cancel, job_id)      # отмена задачи — только из потока event loop
        return {"id": job_id, "status": "cancelling"}

    def stream(self, job_id):
        last = None
        while True:
            v = self.job(job_id)
            if v.get("error") and "status" not in v:
                yield {"event": "failed", "data": v}
                return
            if v["stage"] != last:
                last = v["stage"]
                yield {"event": "progress", "data": {k: v[k] for k in ("status", "stage", "elapsed_s", "log")}}
            if v["status"] != "running":
                yield {"event": "done" if v["status"] == "done" else "failed", "data": v}
                return
            time.sleep(0.4)

    def wait(self, job_id, poll: float = 0.5, timeout: float = 900, on_progress=None):
        return RestClient.wait(self, job_id, poll, timeout, on_progress)

    def collection(self, query, criteria, *, wait: bool = False, timeout: float = 900, **kw):
        r = self._run(self.m.collection_create(query, criteria, **kw))
        if not wait:
            return r
        self.wait(r["job_id"], timeout=timeout)
        return self.m.collection_get(r["collection_id"])

    def collection_results(self, cid, only_matched: bool = True):
        return self.m.collection_get(cid, only_matched=only_matched)

    def monitor(self, query, *, every_hours: float = 24, criteria=None, **kw):
        return self.m.monitor_create(query, interval_h=every_hours, criteria=criteria, **kw)

    def monitors(self):
        return self.m.monitor_list()

    def monitor_check(self, mid):
        return self._run(self.m.monitor_check(mid))

    def monitor_updates(self, mid, only_unread: bool = True):
        return self.m.monitor_updates(mid, only_unread=only_unread)

    def monitor_delete(self, mid):
        return self.m.monitor_delete(mid)

    def health(self):
        return {"index": self.m.web_index.stats()}


def connect(base_url: str | None = None, api_key: str | None = None):
    """Без адреса — прямой вызов в процессе; с адресом — через REST-сервер."""
    return RestClient(base_url, api_key) if base_url else LocalClient()
