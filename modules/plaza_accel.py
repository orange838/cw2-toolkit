"""插件广场下载加速 —— 模块。

触发时机：插件加载且本模块启用时 ``load()`` 挂钩 CW2 的
``src.core.plugin.download.PluginDownloader.download``；本模块停用 / 插件卸载时
``unload()`` 还原原始方法。

副作用：只替换进程内 ``PluginDownloader.download`` 这一个方法；不改 CW2 文件与配置。
下载时按需访问 GitHub 镜像（CW2 自带的「网络镜像」设置会被尊重：``network.mirror_enabled``
关掉时不会用 CW2 的镜像），并且用多连接分块（HTTP Range）下载。

为什么需要它：插件广场的 release 接口会 302 到 ``github.com`` 的 release 资源，
而 CW2 自带的镜像加速只用在「更新检查/更新下载」上，插件广场下载没走镜像。
本模块在解析 302 后，把 github.com 链接改写为镜像链接（多个候选并发测速取最快），
再按 Range 分块多线程下载；任何一步失败都会清理临时文件并回退到 CW2 原生下载，
行为与原来一致。暂停/取消语义沿用下载器自己的事件对象，``.part`` 断点续传状态
存在同目录的 ``.<名字>.part.state`` 里。
"""

from __future__ import annotations

import importlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests

from .base import ModuleSpec, ToolkitModule

MODULE_ID = "plaza_accel"

# 需要走镜像的 GitHub 主机（release 资源页）
GITHUB_HOSTS = frozenset({"github.com", "www.github.com"})

UA_FALLBACK = "ClassWidgets/2.0.0 (+https://cw.rinlit.cn)"

PROBE_BYTES = 64 * 1024
BLOCK_SIZE = 512 * 1024
PARALLEL_MIN_BYTES = 256 * 1024
CHUNK_SIZE = 64 * 1024
MAX_CONNECTIONS = 8
MIN_CONNECTIONS = 1
DEFAULT_CONNECTIONS = 4
MAX_CANDIDATES = 10
MAX_CUSTOM_MIRRORS = 8

RESOLVE_TIMEOUT = (5.0, 12.0)
PROBE_TIMEOUT = (4.0, 8.0)
READ_TIMEOUT = (5.0, 15.0)

PROBE_WINDOW_S = 6.0      # 所有候选测速的最长等待
PROBE_GRACE_S = 0.8       # 有候选成功后，再多等一会收集更快的候选
PROBE_POLL_S = 0.1

# 内置公共镜像（前缀型）。仅在插件开关「使用镜像」开启时才会使用；
# 可用性会随时间变化，所以每个候选都先测速，失败/超时会自动忽略。
BUILTIN_MIRRORS: tuple[str, ...] = (
    "https://hk.gh-proxy.com/",
    "https://ghproxy.net/",
    "https://gh-proxy.com/",
    "https://gitfast.top/",
)

# ════════════════════════════════════════════════════════════════════
#  URL / 镜像工具（纯函数，方便离屏测试直接断言）
# ════════════════════════════════════════════════════════════════════

def host_of(url: str) -> str:
    try:
        return (urlsplit(str(url or "")).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""

def needs_mirror(url: str) -> bool:
    return host_of(url) in GITHUB_HOSTS

def apply_mirror(mirror: str, url: str) -> str:
    """把 ``url`` 改写为镜像地址。

    - 域名替换型镜像（镜像主机名里含 github，如 ``https://kkgithub.com/``）：
      替换原 URL 的主机名，保留路径与查询；
    - 前缀型镜像（如 ``https://gh-proxy.com/``）：直接拼在完整原 URL 前面。
    返回空串表示镜像无效。
    """
    m = str(mirror or "").strip()
    if not m:
        return ""
    if "://" not in m:
        m = "https://" + m
    try:
        mp = urlsplit(m)
        src = urlsplit(url)
    except Exception:  # noqa: BLE001
        return ""
    if not mp.netloc:
        return ""
    if "github" in mp.netloc.lower():
        prefix_path = mp.path.rstrip("/")
        return urlunsplit((mp.scheme or "https", mp.netloc, prefix_path + (src.path or "/"), src.query, ""))
    prefix = m if m.endswith("/") else m + "/"
    return prefix + url

def parse_custom_mirrors(text: str) -> list[str]:
    """把面板里填的自定义镜像（每行一个，或用逗号/分号分隔）解析成列表。"""
    out: list[str] = []
    for part in str(text or "").replace(",", "\n").replace("，", "\n").replace(";", "\n").splitlines():
        line = part.strip()
        if not line or line.startswith("#"):
            continue
        if line not in out:
            out.append(line)
        if len(out) >= MAX_CUSTOM_MIRRORS:
            break
    return out

@dataclass(frozen=True)
class Candidate:
    url: str
    label: str

def build_candidates(
    url: str,
    *,
    use_mirrors: bool,
    custom_mirrors: list[str],
    cw2_mirrors: list[tuple[str, str]],
) -> list[Candidate]:
    """根据最终 URL 生成候选下载地址（按优先级，去重）。"""
    url = str(url or "")
    if not needs_mirror(url) or not use_mirrors:
        return [Candidate(url, "直连")] if url else []

    out: list[Candidate] = []
    seen: set[str] = set()

    def add(target: str, label: str) -> None:
        target = str(target or "").strip()
        if not target or target in seen:
            return
        seen.add(target)
        out.append(Candidate(target, label))

    for m in custom_mirrors:
        add(apply_mirror(m, url), "自定义镜像")
    for name, m in cw2_mirrors:
        add(apply_mirror(m, url), f"CW2 镜像 · {name}")
    for m in BUILTIN_MIRRORS:
        add(apply_mirror(m, url), "内置镜像")
    # 直连永远放最后兜底（被截断时也要保留它）
    direct = Candidate(url, "直连")
    if len(out) >= MAX_CANDIDATES:
        out = out[:MAX_CANDIDATES - 1]
    if url not in seen:
        out.append(direct)
    if not out:
        out.append(direct)
    return out

# ════════════════════════════════════════════════════════════════════
#  下载实现
# ════════════════════════════════════════════════════════════════════

def _client_user_agent() -> str:
    try:
        mod = importlib.import_module("src.core.plaza.client")
        ua = str(getattr(mod, "CLIENT_USER_AGENT", "") or "")
        if ua:
            return ua
    except Exception:  # noqa: BLE001
        pass
    return UA_FALLBACK

def _parse_total_from_headers(headers: Any, status: int) -> int:
    content_range = str(headers.get("content-range", "") or "")
    if "/" in content_range:
        tail = content_range.rsplit("/", 1)[-1].strip()
        if tail.isdigit():
            return int(tail)
    try:
        length = int(headers.get("content-length", "0") or 0)
    except (TypeError, ValueError):
        length = 0
    if status == 206:
        return 0
    return max(length, 0)

def resolve_redirects(url: str, ua: str, *, max_hops: int = 5) -> str:
    """手动跟随重定向，遇到 github.com URL 立刻返回（不去真的连 GitHub）。"""
    current = str(url or "")
    for _ in range(max_hops):
        if not current or needs_mirror(current):
            return current
        try:
            response = requests.get(
                current,
                headers={"User-Agent": ua},
                stream=True,
                allow_redirects=False,
                timeout=RESOLVE_TIMEOUT,
            )
        except requests.RequestException:
            # 解析失败就按原 URL 处理，交给后续探测/回退
            return current
        try:
            status = response.status_code
            location = response.headers.get("Location") or response.headers.get("location")
        finally:
            response.close()
        if status in (301, 302, 303, 307, 308) and location:
            current = urljoin(current, str(location))
            continue
        return current
    return current

@dataclass
class ProbeResult:
    ok: bool
    url: str
    label: str
    status: int = 0
    total: int = 0
    range_ok: bool = False
    speed: float = 0.0
    error: str = ""

def probe_candidate(candidate: Candidate, ua: str) -> ProbeResult:
    """用 Range 取一小段测速，同时判断是否支持分段（206）。"""
    started = time.monotonic()
    try:
        with requests.get(
            candidate.url,
            headers={
                "User-Agent": ua,
                "Range": f"bytes=0-{PROBE_BYTES - 1}",
            },
            stream=True,
            timeout=PROBE_TIMEOUT,
            allow_redirects=True,
        ) as response:
            status = response.status_code
            if status not in (200, 206):
                return ProbeResult(False, candidate.url, candidate.label, status=status, error=f"HTTP {status}")
            total = _parse_total_from_headers(response.headers, status)
            got = 0
            for chunk in response.iter_content(chunk_size=32 * 1024):
                if not chunk:
                    continue
                got += len(chunk)
                if got >= PROBE_BYTES:
                    break
            elapsed = max(time.monotonic() - started, 0.001)
            if got <= 0:
                return ProbeResult(False, candidate.url, candidate.label, status=status, error="空响应")
            return ProbeResult(
                True,
                candidate.url,
                candidate.label,
                status=status,
                total=total,
                range_ok=(status == 206 and total > 0),
                speed=got / elapsed,
            )
    except Exception as exc:  # noqa: BLE001  —— 单个候选失败不影响其它候选
        return ProbeResult(False, candidate.url, candidate.label, error=f"{type(exc).__name__}: {exc}")

class _CancelledDuringProbe(Exception):
    pass

def race_probes(
    candidates: list[Candidate],
    ua: str,
    *,
    interrupt_check: Callable[[], None] | None = None,
) -> ProbeResult:
    """并发探测所有候选，取「最划算」的一个。

    评分优先保证能分段（并行会再乘连接数），否则按测速结果。
    """
    if not candidates:
        raise RuntimeError("没有可用的下载地址")
    results: list[ProbeResult] = []
    executor = ThreadPoolExecutor(max_workers=min(len(candidates), MAX_CANDIDATES), thread_name_prefix="cw-plaza-probe")
    futures = [executor.submit(probe_candidate, candidate, ua) for candidate in candidates]
    pending = set(futures)
    deadline = time.monotonic() + PROBE_WINDOW_S
    first_ok_at: float | None = None
    interrupted: BaseException | None = None
    try:
        while pending:
            if interrupt_check is not None:
                try:
                    interrupt_check()
                except BaseException as exc:  # noqa: BLE001 —— 取消/暂停异常原样抛出
                    interrupted = exc
                    break
            now = time.monotonic()
            if now >= deadline:
                break
            done, pending = wait(pending, timeout=min(PROBE_POLL_S, max(0.01, deadline - now)))
            for future in done:
                try:
                    result = future.result()
                except Exception:  # noqa: BLE001
                    continue
                results.append(result)
                if result.ok and first_ok_at is None:
                    first_ok_at = time.monotonic()
            if first_ok_at is not None and time.monotonic() - first_ok_at >= PROBE_GRACE_S:
                break
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    if interrupted is not None:
        raise interrupted
    ok_results = [item for item in results if item.ok]
    if not ok_results:
        errors = "; ".join(f"{item.label}: {item.error}" for item in results[:4])
        raise RuntimeError(f"所有下载源均探测失败（{errors or '超时'}）")
    # 能分段且速度不慢太多时优先选它（分段能并行）；否则纯按速度
    def score(item: ProbeResult) -> float:
        return item.speed * (1.0 if not item.range_ok else 1.5)
    return max(ok_results, key=score)

def block_range(index: int, total: int, block_size: int) -> tuple[int, int]:
    start = index * block_size
    end = min(start + block_size, total) - 1
    return start, end

class PlazaAccelModule(ToolkitModule):
    """插件广场下载加速模块（详见模块顶部 docstring）。"""

    def __init__(self, plugin: Any, spec: ModuleSpec) -> None:
        super().__init__(plugin, spec)
        self._dl_module: Any = None
        self._downloader_cls: Any = None
        self._original_download: Any = None
        self._cancel_cls: Any = None
        self._paused_cls: Any = None
        self._hooked = False

        self._stats_lock = threading.Lock()
        self._stats: dict[str, Any] = {
            "count": 0,
            "lastAt": "",
            "host": "",
            "source": "",
            "mode": "",
            "bytes": 0,
            "durationMs": 0,
            "speed": 0.0,
            "connections": 0,
        }
        self._last_error = ""

    # ── 生命周期 ────────────────────────────────────────────
    def load(self) -> None:
        try:
            dl_module = importlib.import_module("src.core.plugin.download")
        except Exception as exc:  # noqa: BLE001
            self.log.warning("找不到 CW2 下载模块，下载加速暂不可用: {}", exc)
            return
        cls = getattr(dl_module, "PluginDownloader", None)
        cancel_cls = getattr(dl_module, "PluginDownloadCancelled", None)
        paused_cls = getattr(dl_module, "PluginDownloadPaused", None)
        if cls is None or cancel_cls is None or paused_cls is None:
            self.log.warning("CW2 下载模块结构不符合预期，下载加速暂不可用")
            return
        current = getattr(cls, "download", None)
        if current is None:
            self.log.warning("PluginDownloader 没有 download 方法，下载加速暂不可用")
            return
        if getattr(current, "_plaza_accel_ours", False):
            # 已经是我们挂的钩（例如模块重载但还没还原）
            self._dl_module = dl_module
            self._downloader_cls = cls
            self._cancel_cls = cancel_cls
            self._paused_cls = paused_cls
            self._hooked = True
            return
        self._dl_module = dl_module
        self._downloader_cls = cls
        self._cancel_cls = cancel_cls
        self._paused_cls = paused_cls
        self._original_download = current

        def patched_download(downloader_self: Any, progress_callback: Any = None) -> Any:
            return self._run_download(downloader_self, progress_callback)

        patched_download._plaza_accel_ours = True  # type: ignore[attr-defined]
        patched_download.__name__ = getattr(current, "__name__", "download")
        patched_download.__doc__ = getattr(current, "__doc__", None)
        cls.download = patched_download
        self._hooked = True
        self.log.info("已挂钩 PluginDownloader.download（插件广场下载加速生效）")

    def unload(self) -> None:
        cls = self._downloader_cls
        if cls is not None and self._hooked:
            current = getattr(cls, "download", None)
            if getattr(current, "_plaza_accel_ours", False) and self._original_download is not None:
                cls.download = self._original_download
                self.log.info("已还原 PluginDownloader.download")
        self._hooked = False
        self._downloader_cls = None
        self._original_download = None
        self._cancel_cls = None
        self._paused_cls = None
        self._dl_module = None

    # ── 配置读取 ────────────────────────────────────────────
    def _cfg(self) -> Any:
        return self.plugin.toolkit_config

    def _connections(self) -> int:
        try:
            value = int(getattr(self._cfg(), "plaza_connections", DEFAULT_CONNECTIONS))
        except (TypeError, ValueError):
            value = DEFAULT_CONNECTIONS
        return max(MIN_CONNECTIONS, min(MAX_CONNECTIONS, value))

    def _use_mirrors(self) -> bool:
        return bool(getattr(self._cfg(), "plaza_use_mirrors", True))

    def _custom_mirrors(self) -> list[str]:
        return parse_custom_mirrors(str(getattr(self._cfg(), "plaza_custom_mirrors", "") or ""))

    def _cw2_mirrors(self) -> list[tuple[str, str]]:
        """读取 CW2 自带网络镜像配置（current_mirror 优先，其次其它）。"""
        try:
            network = self.api.globalconfig.configs.network
        except Exception:  # noqa: BLE001
            return []
        try:
            if not bool(getattr(network, "mirror_enabled", False)):
                return []
            mirrors = getattr(network, "mirrors", None) or {}
            current = str(getattr(network, "current_mirror", "") or "")
        except Exception:  # noqa: BLE001
            return []
        out: list[tuple[str, str]] = []
        if current in mirrors and mirrors.get(current):
            out.append((current, str(mirrors[current])))
        for name, mirror in dict(mirrors).items():
            if str(name) == current or not mirror:
                continue
            out.append((str(name), str(mirror)))
        return out

    # ── 统计 ────────────────────────────────────────────────
    def _set_error(self, message: str) -> None:
        with self._stats_lock:
            self._last_error = message[:300]

    def _record(
        self,
        *,
        url: str,
        source: str,
        mode: str,
        size: int,
        duration: float,
        connections: int,
    ) -> None:
        duration = max(duration, 0.001)
        with self._stats_lock:
            self._stats.update({
                "count": int(self._stats.get("count", 0)) + 1,
                "lastAt": time.strftime("%H:%M:%S"),
                "host": host_of(url) or url[:60],
                "source": source,
                "mode": mode,
                "bytes": int(size),
                "durationMs": int(duration * 1000),
                "speed": float(size) / duration,
                "connections": int(connections),
            })
            self._last_error = ""
        self.log.info(
            "下载完成：{} 字节 / {:.2f}s（{:.0f} KB/s，{}，{} 连接，来源：{}）",
            size, duration, size / duration / 1024, mode, connections, source,
        )

    # ── 挂钩入口 ────────────────────────────────────────────
    def _run_download(self, downloader: Any, progress_callback: Any = None) -> Any:
        cancel_cls = self._cancel_cls
        paused_cls = self._paused_cls
        try:
            return self._accelerated(downloader, progress_callback)
        except Exception as exc:  # noqa: BLE001
            if cancel_cls is not None and isinstance(exc, cancel_cls):
                raise
            if paused_cls is not None and isinstance(exc, paused_cls):
                raise
            if getattr(exc, "_plaza_accel_no_fallback", False):
                raise
            self._set_error(f"{type(exc).__name__}: {exc}")
            self.log.warning("加速下载不可用，回退原生下载: {}", exc)
            self._cleanup_partial(downloader)
            original = self._original_download
            if original is None:
                raise
            return original(downloader, progress_callback)

    def _accelerated(self, downloader: Any, progress_callback: Any = None) -> Any:
        downloader._raise_if_interrupted()
        original_url = str(downloader.url)
        ua = _client_user_agent()
        started = time.monotonic()

        final_url = resolve_redirects(original_url, ua)
        candidates = build_candidates(
            final_url,
            use_mirrors=self._use_mirrors(),
            custom_mirrors=self._custom_mirrors(),
            cw2_mirrors=self._cw2_mirrors(),
        )
        picked = race_probes(candidates, ua, interrupt_check=downloader._raise_if_interrupted)
        downloader._raise_if_interrupted()

        connections = self._connections()
        blocks = max(1, (int(picked.total) + BLOCK_SIZE - 1) // BLOCK_SIZE) if picked.total else 1
        eff_connections = max(1, min(connections, blocks))

        if not picked.range_ok or eff_connections <= 1 or picked.total < PARALLEL_MIN_BYTES:
            # 单连接：交给原生实现，只把 URL 换成选中的源（保持断点续传/进度语义不变）。
            downloader.url = picked.url
            try:
                result = self._original_download(downloader, progress_callback)
            except Exception as exc:  # noqa: BLE001
                if not isinstance(exc, self._cancel_cls) and not isinstance(exc, self._paused_cls):
                    exc._plaza_accel_no_fallback = True  # type: ignore[attr-defined]
                raise
            finally:
                downloader.url = original_url
            try:
                size = Path(downloader.destination).stat().st_size
            except OSError:
                size = int(picked.total or 0)
            self._record(
                url=picked.url,
                source=picked.label,
                mode="镜像直连" if picked.label != "直连" else "原生直连",
                size=size,
                duration=time.monotonic() - started,
                connections=1,
            )
            return result

        return self._parallel_download(downloader, picked, progress_callback, started, eff_connections)

    # ── 并行分块下载 ────────────────────────────────────────
    def _parallel_download(
        self,
        downloader: Any,
        picked: ProbeResult,
        progress_callback: Any,
        started: float,
        connections: int,
    ) -> Path:
        destination = Path(downloader.destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.part")
        state_path = destination.with_name(f".{destination.name}.part.state")
        max_size = int(getattr(downloader, "max_size", 100 * 1024 * 1024))
        total = int(picked.total)
        if total <= 0 or total > max_size:
            raise ValueError("Plugin download is too large.")

        block = BLOCK_SIZE
        nblocks = (total + block - 1) // block
        connections = max(1, min(connections, MAX_CONNECTIONS, nblocks))
        ua = _client_user_agent()

        # ── 断点续传：读 sidecar 状态 ──
        done: set[int] = set()
        restored = False
        if temporary.exists() and state_path.exists() and temporary.stat().st_size == total:
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if int(state.get("total", -1)) == total and int(state.get("block", -1)) == block:
                    done = {
                        int(idx) for idx in state.get("done", [])
                        if isinstance(idx, (int, float, str)) and 0 <= int(idx) < nblocks
                    }
                    restored = True
            except Exception:  # noqa: BLE001
                restored = False
        if not restored:
            done = set()
            with open(temporary, "wb") as handle:
                handle.truncate(total)
            try:
                state_path.unlink()
            except OSError:
                pass
        else:
            try:
                with open(temporary, "r+b") as handle:
                    handle.truncate(total)
            except OSError:
                pass

        lock = threading.Lock()
        stop = threading.Event()
        active: set[Any] = set()
        active_lock = threading.Lock()
        failures: list[BaseException] = []

        def completed_bytes() -> int:
            total_done = 0
            for idx in done:
                start, end = block_range(idx, total, block)
                total_done += end - start + 1
            return total_done

        def save_state() -> None:
            try:
                state_path.write_text(
                    json.dumps({"total": total, "block": block, "done": sorted(done)}),
                    encoding="utf-8",
                )
            except Exception:  # noqa: BLE001
                pass

        progress = {
            "bytes": completed_bytes(),
            "last_cb": 0.0,
            "start": time.monotonic(),
            "base_speed_bytes": completed_bytes(),
        }

        def emit(force: bool = False) -> None:
            callback = progress_callback
            if callback is None:
                return
            now = time.monotonic()
            with lock:
                if not force and now - progress["last_cb"] < 0.1:
                    return
                progress["last_cb"] = now
                downloaded = progress["bytes"]
            elapsed = max(now - progress["start"], 0.001)
            speed = max(0, downloaded - progress["base_speed_bytes"]) / elapsed
            percent = min(100.0, downloaded * 100.0 / total) if total else 0.0
            try:
                callback(percent, speed, downloaded, total)
            except Exception:  # noqa: BLE001
                pass

        def close_active() -> None:
            with active_lock:
                current = list(active)
            for response in current:
                try:
                    response.close()
                except Exception:  # noqa: BLE001
                    pass

        def fetch_block(index: int) -> bool:
            start, end = block_range(index, total, block)
            expected = end - start + 1
            for attempt in range(2):
                if stop.is_set():
                    return False
                response = None
                try:
                    response = requests.get(
                        picked.url,
                        headers={
                            "User-Agent": ua,
                            "Range": f"bytes={start}-{end}",
                        },
                        stream=True,
                        timeout=READ_TIMEOUT,
                        allow_redirects=True,
                    )
                    with active_lock:
                        active.add(response)
                    if response.status_code != 206:
                        raise RuntimeError(f"分块请求返回 HTTP {response.status_code}")
                    got = 0
                    with open(temporary, "r+b") as handle:
                        handle.seek(start)
                        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                            if stop.is_set():
                                return False
                            if not chunk:
                                continue
                            remaining = expected - got
                            if remaining <= 0:
                                break
                            if len(chunk) > remaining:
                                chunk = chunk[:remaining]
                            handle.write(chunk)
                            got += len(chunk)
                            with lock:
                                progress["bytes"] += len(chunk)
                            emit()
                            if got >= expected:
                                break
                    if got != expected:
                        raise RuntimeError(f"分块 {index} 未完整（{got}/{expected}）")
                    with lock:
                        done.add(index)
                        save_state()
                    return True
                except Exception as exc:  # noqa: BLE001
                    if stop.is_set():
                        return False
                    if attempt == 1:
                        failures.append(exc)
                        return False
                finally:
                    if response is not None:
                        with active_lock:
                            active.discard(response)
                        try:
                            response.close()
                        except Exception:  # noqa: BLE001
                            pass
            return False

        pending_blocks = [idx for idx in range(nblocks) if idx not in done]
        interrupted: BaseException | None = None
        executor = ThreadPoolExecutor(max_workers=connections, thread_name_prefix="cw-plaza-dl")
        futures = {executor.submit(fetch_block, idx) for idx in pending_blocks}
        pending_futures = set(futures)
        try:
            while pending_futures:
                finished, pending_futures = wait(pending_futures, timeout=0.1)
                if downloader._cancel_event.is_set():
                    interrupted = self._cancel_cls()
                    break
                if downloader._pause_event.is_set():
                    interrupted = self._paused_cls()
                    break
                if failures:
                    break
        finally:
            stop.set()
            if interrupted is not None or failures:
                close_active()
            try:
                executor.shutdown(wait=True, cancel_futures=True)
            except Exception:  # noqa: BLE001
                pass

        if interrupted is not None:
            with lock:
                save_state()
            self.log.info("下载被中断（{}），已保留 {} 个分块", type(interrupted).__name__, len(done))
            raise interrupted
        if failures:
            raise failures[0]
        if len(done) != nblocks:
            raise RuntimeError(f"分块未全部完成（{len(done)}/{nblocks}）")
        if temporary.stat().st_size != total:
            raise RuntimeError("临时文件大小与预期不符")

        try:
            state_path.unlink()
        except OSError:
            pass
        temporary.replace(destination)
        if progress_callback is not None:
            try:
                progress_callback(100.0, 0.0, total, total)
            except Exception:  # noqa: BLE001
                pass
        self._record(
            url=picked.url,
            source=picked.label,
            mode="并行分块",
            size=total,
            duration=time.monotonic() - started,
            connections=connections,
        )
        return destination

    @staticmethod
    def _cleanup_partial(downloader: Any) -> None:
        try:
            destination = Path(downloader.destination)
        except Exception:  # noqa: BLE001
            return
        for path in (
            destination.with_name(f".{destination.name}.part"),
            destination.with_name(f".{destination.name}.part.state"),
        ):
            try:
                path.unlink()
            except OSError:
                pass

    # ── 面板契约 ────────────────────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        cfg = self._cfg()
        with self._stats_lock:
            stats = dict(self._stats)
            last_error = self._last_error
        return {
            "hooked": bool(self._hooked),
            "connections": self._connections(),
            "useMirrors": self._use_mirrors(),
            "customMirrors": str(getattr(cfg, "plaza_custom_mirrors", "") or ""),
            "mirrorsPreview": self._mirrors_preview(),
            "stats": stats,
            "lastError": last_error,
        }

    def _mirrors_preview(self) -> list[str]:
        """当前会尝试的镜像（不含直连），供面板展示。"""
        custom = self._custom_mirrors() if self._use_mirrors() else []
        cw2 = self._cw2_mirrors() if self._use_mirrors() else []
        out: list[str] = []
        for item in custom:
            out.append(f"自定义：{item}")
        for name, mirror in cw2:
            out.append(f"CW2({name})：{mirror}")
        if self._use_mirrors():
            for item in BUILTIN_MIRRORS:
                out.append(f"内置：{item}")
        return out

    def call(self, method: str, args: dict[str, Any]) -> Any:
        method = str(method or "").strip()
        if method == "refresh":
            return self.snapshot()
        if method == "setOptions":
            cfg = self._cfg()
            changed = False
            if "connections" in args:
                try:
                    value = int(args["connections"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("连接数必须是整数") from exc
                value = max(MIN_CONNECTIONS, min(MAX_CONNECTIONS, value))
                if getattr(cfg, "plaza_connections", None) != value:
                    cfg.plaza_connections = value
                    changed = True
            if "useMirrors" in args:
                value = bool(args["useMirrors"])
                if bool(getattr(cfg, "plaza_use_mirrors", True)) != value:
                    cfg.plaza_use_mirrors = value
                    changed = True
            if "customMirrors" in args:
                text = str(args["customMirrors"] or "").strip()[:2000]
                if str(getattr(cfg, "plaza_custom_mirrors", "") or "") != text:
                    cfg.plaza_custom_mirrors = text
                    changed = True
            if changed:
                self.plugin.save_toolkit_config()
            return self.snapshot()
        if method == "clearStats":
            with self._stats_lock:
                self._stats.update({
                    "count": 0, "lastAt": "", "host": "", "source": "", "mode": "",
                    "bytes": 0, "durationMs": 0, "speed": 0.0, "connections": 0,
                })
                self._last_error = ""
            return self.snapshot()
        raise NotImplementedError(f"模块 {self.spec.id} 未实现方法: {method}")
