# -*- coding: utf-8 -*-
"""realtime_server.py — V0.7.0 实时估值页面与 /api/live_now 服务.

用法：
    python src/realtime_server.py --port 8765 --refresh 20

- GET /                返回 realtime.html（单文件页面，内嵌初始快照，可离线兜底）
- GET /console         返回 valuation-console.html（原观测台，含内嵌「今日实时」标签）
- GET /api/live_now    返回最新 output/realtime/live_now.json
- POST /api/refresh    立即重新抓取行情并返回最新快照（页面「立即刷新」按钮）
- GET /api/health      返回服务与刷新状态
后台线程按 --refresh 秒刷新实时估算并写文件；刷新失败时保留上次成功结果并暴露错误信息。
"""
from __future__ import annotations

import argparse
import gzip
import json
import hmac
import os
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

import realtime_estimator as E

ROOT = Path(__file__).resolve().parents[1]
BJ = ZoneInfo("Asia/Shanghai")
DEFAULT_HTML = ROOT / "realtime.html"
DEFAULT_CONSOLE = ROOT / "valuation-console.html"
DEFAULT_JSON = ROOT / "output" / "realtime" / "live_now.json"
HEARTBEAT = ROOT / "output" / "realtime" / "server_heartbeat.json"


class RefreshState:
    def __init__(self):
        self.lock = threading.Lock()
        self.last_ok: Optional[str] = None
        self.last_error: Optional[str] = None
        self.last_attempt: Optional[str] = None
        self.refreshing = False
        self.refresh_sec: Optional[int] = None
        self.port: Optional[int] = None


STATE = RefreshState()


def write_heartbeat(path: Path = HEARTBEAT, **extra) -> None:
    """V0.9.0：写服务心跳，供 schedule_tick 判断服务存活/是否切静态兜底。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ts": datetime.now(tz=BJ).isoformat(timespec="seconds"),
            "pid": __import__("os").getpid(),
            "last_ok": STATE.last_ok,
            "last_error": STATE.last_error,
            "last_attempt": STATE.last_attempt,
            "refreshing": STATE.refreshing,
            "refresh_sec": extra.get("refresh_sec", STATE.refresh_sec),
            "port": extra.get("port", STATE.port),
            "scope": extra.get("scope", "all_active"),
            "all_ok": extra.get("all_ok"),
            "summary_at": extra.get("summary_at"),
        }
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass


def refresh_once(out_path: Path = DEFAULT_JSON, heartbeat_path: Path = HEARTBEAT) -> dict:
    """同步构建一次实时快照并写盘；线程安全由调用方/STATE 控制。"""
    with STATE.lock:
        STATE.refreshing = True
        STATE.last_attempt = datetime.now(tz=BJ).isoformat(timespec="seconds")
        try:
            data = E.build_live_now()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = out_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(out_path)
            E.append_history(data["today_live"], ts=data.get("generated_at"))
            if data.get("prev_close") and data["prev_close"].get("valuation_date") != data["today_live"].get("valuation_date"):
                E.append_history(data["prev_close"], ts=data.get("generated_at"))
            STATE.last_ok = data.get("generated_at")
            STATE.last_error = None
            write_heartbeat(heartbeat_path)
            return data
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            STATE.last_error = f"{type(e).__name__}: {e}"
            write_heartbeat(heartbeat_path)
            traceback.print_exc()
            raise
        finally:
            STATE.refreshing = False


def refresh_all_once(heartbeat_path: Path = HEARTBEAT) -> dict:
    """V3.3.5：服务模式同一轮刷新全部 active 基金（012920 + 新产品），再写心跳。"""
    from fundcore import realtime_refresh as RR
    with STATE.lock:
        STATE.refreshing = True
        STATE.last_attempt = datetime.now(tz=BJ).isoformat(timespec="seconds")
        try:
            summary = RR.refresh_all(ROOT)
            STATE.last_ok = summary.get("finished_at")
            STATE.last_error = None if summary.get("all_ok") else json.dumps(
                summary.get("errors") or [], ensure_ascii=False)[:400]
            write_heartbeat(heartbeat_path, all_ok=summary.get("all_ok"),
                            summary_at=summary.get("finished_at"))
            return summary
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            STATE.last_error = f"{type(e).__name__}: {e}"
            write_heartbeat(heartbeat_path, all_ok=False)
            traceback.print_exc()
            raise
        finally:
            STATE.refreshing = False


def refresh_loop(interval: int, out_path: Path, stop: threading.Event, heartbeat_path: Path = HEARTBEAT):
    while not stop.is_set():
        try:
            refresh_all_once(heartbeat_path)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
        stop.wait(max(5, interval))


def _load_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def refresh_auth_ok(client_ip: str, headers, token: Optional[str] = None) -> bool:
    """S3-07：POST /api/refresh 鉴权。

    - 设置 FV_API_TOKEN：必须带匹配的 X-FV-Token；
    - 未设置：仅允许本机（127.0.0.1 / ::1）。
    """
    tok = token if token is not None else os.environ.get("FV_API_TOKEN", "")
    if tok:
        got = ""
        try:
            got = headers.get("X-FV-Token", "") or ""
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            got = ""
        return hmac.compare_digest(str(got), str(tok))
    return str(client_ip or "") in ("127.0.0.1", "::1", "localhost")


def make_handler(html_path: Path, json_path: Path, console_path: Optional[Path] = None):
    console_path = console_path or DEFAULT_CONSOLE

    class Handler(BaseHTTPRequestHandler):
        server_version = "012920-Realtime/V3.3.5"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            print("[realtime_server] " + fmt % args)

        def _send(self, code: int, body: bytes, ctype: str):
            payload = body
            # 优化：页面/JSON 在浏览器支持 gzip 时压缩传输（约 120KB → 15-20KB）
            if (code not in (204, 304) and len(body) >= 512
                    and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()):
                payload = gzip.compress(body, compresslevel=6)
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if payload is not body:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if code in (204, 304):
                return
            try:
                self.wfile.write(payload)
            except BrokenPipeError:
                pass

        def _fund_live_path(self, fund: str) -> Path:
            if not fund or fund == "012920":
                return json_path
            root = json_path.parents[2] if len(json_path.parents) > 2 else ROOT
            return root / "output" / "funds" / fund / "realtime" / "live_now.json"

        def _funds_list(self):
            out = []
            for pj in sorted((ROOT / "funds").glob("*/product.json")):
                try:
                    spec = json.loads(pj.read_text(encoding="utf-8"))
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                    continue
                code = str(spec.get("code") or pj.parent.name)
                out.append({"code": code, "name": spec.get("name"), "short_name": spec.get("short_name"),
                            "lifecycle": spec.get("lifecycle"), "model_profile": spec.get("model_profile"),
                            "live_url": "/api/live_now?fund=" + code})
            return out

        def do_GET(self):
            u = urlparse(self.path)
            path = u.path
            qs = parse_qs(u.query or "")
            if path == "/api/funds":
                body = json.dumps({"ok": True, "funds": self._funds_list()}, ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
                return
            if path in ("/", "/index.html", "/realtime.html"):
                try:
                    body = html_path.read_bytes()
                except FileNotFoundError:
                    self._send(404, b"realtime.html not found", "text/plain; charset=utf-8")
                    return
                self._send(200, body, "text/html; charset=utf-8")
                return
            if path in ("/console", "/console.html", "/valuation-console.html"):
                try:
                    body = console_path.read_bytes()
                except FileNotFoundError:
                    self._send(404, b"console not found", "text/plain; charset=utf-8")
                    return
                self._send(200, body, "text/html; charset=utf-8")
                return
            if path == "/api/live_now":
                fund = (qs.get("fund") or ["012920"])[0]
                target = self._fund_live_path(fund)
                data = _load_json(target)
                if data is None:
                    if fund != "012920":
                        self._send(404, json.dumps({"ok": False, "error": "live_now not found", "fund": fund}, ensure_ascii=False).encode("utf-8"),
                                   "application/json; charset=utf-8")
                        return
                    # 首次尚无文件时同步构建一次（012920 原路径逻辑）
                    try:
                        data = refresh_once(json_path)
                    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                        self._send(503, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode("utf-8"),
                                   "application/json; charset=utf-8")
                        return
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
                return
            if path == "/api/health":
                data = _load_json(json_path)
                payload = {
                    "ok": True,
                    "last_ok": STATE.last_ok,
                    "last_error": STATE.last_error,
                    "last_attempt": STATE.last_attempt,
                    "refreshing": STATE.refreshing,
                    "file_mtime": datetime.fromtimestamp(json_path.stat().st_mtime, tz=BJ).isoformat(timespec="seconds")
                    if json_path.exists() else None,
                    "valuation_date": (data or {}).get("valuation_date"),
                    "phase": (data or {}).get("phase"),
                }
                self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8")
                return
            self._send(404, b"not found", "text/plain; charset=utf-8")

        def do_POST(self):
            u = urlparse(self.path)
            path = u.path
            qs = parse_qs(u.query or "")
            if path in ("/api/refresh", "/api/refresh_now"):
                if not refresh_auth_ok(self.client_address[0], self.headers):
                    body = json.dumps({"ok": False, "error": "unauthorized"}, ensure_ascii=False).encode("utf-8")
                    self._send(401, body, "application/json; charset=utf-8")
                    return
                fund = (qs.get("fund") or ["012920"])[0]
                try:
                    if fund == "all":
                        data = refresh_all_once(HEARTBEAT)
                    elif fund and fund != "012920":
                        from fundcore.registry import get_registry
                        from fundcore import realtime_engine as RT
                        ctx = get_registry(root=ROOT).get(fund)
                        data = RT.run_fund(ctx, fetch=True)
                    else:
                        data = refresh_once(json_path)
                    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                except Exception as e:
                    # HTTP 请求边界：任何异常都转 503 JSON，不让服务线程崩溃
                    traceback.print_exc()
                    body = json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode("utf-8")
                    self._send(503, body, "application/json; charset=utf-8")
                return
            self._send(404, b"not found", "text/plain; charset=utf-8")

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description="V0.7.0 实时估值 HTTP 服务")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--refresh", type=int, default=20, help="后台刷新间隔（秒，最小 5）")
    ap.add_argument("--html", default=str(DEFAULT_HTML))
    ap.add_argument("--console", default=str(DEFAULT_CONSOLE))
    ap.add_argument("--json", default=str(DEFAULT_JSON))
    args = ap.parse_args(argv)

    html_path = Path(args.html).resolve()
    console_path = Path(args.console).resolve()
    json_path = Path(args.json).resolve()
    refresh = max(5, args.refresh)

    STATE.refresh_sec = refresh
    STATE.port = args.port
    # 启动时先写一次心跳，保证调度器尽快识别服务存活
    write_heartbeat(HEARTBEAT)
    # 启动时若没有快照，先同步生成一次，避免页面首屏空白
    if not json_path.exists():
        try:
            refresh_once(json_path, HEARTBEAT)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            print("[realtime_server] 首次生成快照失败，页面将使用内嵌快照兜底")
            write_heartbeat(HEARTBEAT)

    stop = threading.Event()
    th = threading.Thread(target=refresh_loop, args=(refresh, json_path, stop, HEARTBEAT), daemon=True)
    th.start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(html_path, json_path, console_path))
    print(f"[realtime_server] listening on http://{args.host}:{args.port} (refresh={refresh}s, html={html_path.name}, console=/console)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
