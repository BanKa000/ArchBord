#!/usr/bin/env python3
"""Linux metrics, persistent dashboard data and local VPN operations."""
import collections
import concurrent.futures
import datetime
import ipaddress
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from agent import Agent


HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "arch-dashboard"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "arch-dashboard"
LOCK = threading.RLock()
HISTORY = collections.deque(maxlen=8640)
AGENT = Agent()
CPU_PREVIOUS = None
NET_PREVIOUS = None
HEALTH = []


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def atomic_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        scratch = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)


def config():
    result = load_json(CONFIG / "config.json", {})
    return result if isinstance(result, dict) else {}


def text(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("Недопустимое или пустое значение")
    return value.strip()


def config_list(key):
    value = config().get(key)
    return value if isinstance(value, list) else []


def percent(used, total):
    return round(100 * used / total) if total else None


def read_io():
    counters = [line.split(":")[1].split() for line in Path("/proc/net/dev").read_text().splitlines()[2:]
                if ":" in line and line.split(":")[0].strip() != "lo"]
    return sum(int(row[0]) for row in counters), sum(int(row[8]) for row in counters)


def sample():
    global CPU_PREVIOUS, NET_PREVIOUS
    now = time.time()
    fields = [int(value) for value in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    cpu_total = sum(fields)
    cpu_idle = fields[3] + fields[4]
    cpu = None
    if CPU_PREVIOUS:
        delta = cpu_total - CPU_PREVIOUS[0]
        if delta > 0:
            cpu = percent(delta - (cpu_idle - CPU_PREVIOUS[1]), delta)
    CPU_PREVIOUS = (cpu_total, cpu_idle)
    memory = {line.split(":")[0]: int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line}
    total = memory["MemTotal"]
    available = memory.get("MemAvailable", memory.get("MemFree", 0))
    rx, tx = read_io()
    speed = None
    if NET_PREVIOUS and now > NET_PREVIOUS[0]:
        speed = [round(max(0, value - old) * 8 / (now - NET_PREVIOUS[0]) / 1e6, 2)
                 for value, old in zip((rx, tx), NET_PREVIOUS[1:])]
    NET_PREVIOUS = (now, rx, tx)
    gpu = None
    for busy in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent"):
        try:
            gpu = int(busy.read_text().strip())
            break
        except (OSError, ValueError):
            continue
    configured_disk = config().get("disk_path")
    disk_path = Path(configured_disk if isinstance(configured_disk, str) else HOME).expanduser()
    try:
        disk = shutil.disk_usage(disk_path)
        usage = {"path": str(disk_path), "total": disk.total, "used": disk.used, "free": disk.free,
                 "reserved": max(0, disk.total - disk.used - disk.free)}
    except OSError:
        usage = None
    return {"at": now, "cpu": cpu, "ram": percent(total - available, total),
            "ram_total": total, "ram_used": total - available, "gpu": gpu, "network": speed, "disk": usage}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check_service(entry):
    name = str(entry.get("name", "Сервис"))[:100]
    url = entry.get("url")
    if not isinstance(url, str) or urlsplit(url).scheme not in {"http", "https"}:
        return {"name": name, "status": "Не настроено", "tone": "wait", "note": "URL проверки не задан"}
    if urlsplit(url).username or urlsplit(url).password:
        return {"name": name, "status": "Не настроено", "tone": "wait", "note": "URL не должен содержать пароль"}
    start = time.monotonic()
    try:
        with build_opener(NoRedirect).open(Request(url, method="GET"), timeout=3) as response:
            note = f"HTTP {response.status} · {round((time.monotonic() - start) * 1000)} мс"
        return {"name": name, "status": "Доступен", "tone": "good", "note": note}
    except (OSError, ValueError) as error:
        code = getattr(error, "code", None)
        return {"name": name, "status": "Ошибка", "tone": "bad", "note": f"HTTP {code}" if code else "Нет ответа"}


def sample_loop():
    while True:
        try:
            value = sample()
            with LOCK:
                HISTORY.append(value)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        time.sleep(10)


def health_loop():
    global HEALTH
    while True:
        entries = [item for item in config_list("services") if isinstance(item, dict)][:20]
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            data = list(executor.map(check_service, entries))
        with LOCK:
            HEALTH = data
        time.sleep(30)


def chart_history(minutes):
    cutoff = time.time() - minutes * 60
    with LOCK:
        points = [{key: value[key] for key in ("at", "cpu", "ram")} for value in HISTORY if value["at"] >= cutoff]
    limit = 120
    if len(points) > limit:
        points = [points[round(i * (len(points) - 1) / (limit - 1))] for i in range(limit)]
    return points


def projects():
    result = []
    for item in config_list("projects")[:40]:
        if not isinstance(item, dict):
            continue
        try:
            item_path = Path(text(item.get("path"), 4096)).expanduser().resolve()
            name = text(item.get("name"), 100)
            if not item_path.is_dir():
                continue
            result.append({"id": "project-" + hashlib.sha256(os.fsencode(item_path)).hexdigest()[:16], "name": name, "path": str(item_path),
                           "note": str(item.get("stage", ""))[:170], "total": max(0, int(item.get("total", 0))),
                           "done": max(0, int(item.get("done", 0)))})
        except (ValueError, TypeError, OSError):
            continue
    return result


def launch(mode, timeout=15):
    name, *arguments = mode
    executable = shutil.which(name)
    if not executable:
        raise ValueError(f"{name} не найден")
    try:
        return subprocess.run([executable, *arguments], capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C"}, check=False)
    except subprocess.TimeoutExpired as error:
        raise ValueError("Истекло время ожидания операции") from error


def vpn_profiles():
    command = ["nmcli", "--terse", "--escape", "yes", "--fields", "UUID,TYPE,NAME", "connection", "show"]
    try:
        profiles = launch(command).stdout
        active = set(launch(["nmcli", "-g", "UUID", "connection", "show", "--active"]).stdout.splitlines())
    except ValueError as error:
        return {"profiles": [], "error": str(error)}
    result = []
    for line in profiles.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        profile_id, kind, name = parts
        if kind in {"vpn", "wireguard"} and re.fullmatch(r"[a-fA-F0-9-]{36}", profile_id):
            result.append({"id": profile_id, "type": kind, "name": name.replace(r"\:", ":").replace(r"\\", "\\"),
                           "active": profile_id in active})
    return {"profiles": result, "error": ""}


def ping_target(value):
    target = text(value, 253).strip("[]")
    try:
        ipaddress.ip_address(target)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", target):
            raise ValueError("Укажи адрес или имя сервера") from None
    return target


def vpn_action(action, body):
    if action == "import":
        raw = text(body.get("config"), 24000)
        if not re.search(r"(?m)^\s*\[Interface\]\s*$", raw) or not re.search(r"(?m)^\s*\[Peer\]\s*$", raw):
            raise ValueError("Нужен корректный файл WireGuard с секциями Interface и Peer")
        if re.search(r"(?im)^\s*(PreUp|PostUp|PreDown|PostDown|SaveConfig)\s*=", raw):
            raise ValueError("Удали команды запуска из файла WireGuard")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / ("wg" + secrets.token_hex(4) + ".conf")
            fd = os.open(target, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(raw)
            command = launch(["nmcli", "connection", "import", "type", "wireguard", "file", str(target)])
        if command.returncode:
            raise ValueError("NetworkManager не импортировал конфигурацию. Проверь файл и права.")
        return {"message": "Профиль WireGuard добавлен в NetworkManager."}
    listed = vpn_profiles()
    profile = next((item for item in listed["profiles"] if item["id"] == body.get("id")), None)
    if not profile:
        raise ValueError(listed["error"] or "Профиль VPN не найден")
    if action == "ping":
        if not profile["active"]:
            raise ValueError("Сначала подключи выбранный профиль")
        target = ping_target(body.get("target"))
        result = launch(["ping", "-n", "-c", "3", "-W", "2", "--", target], 10)
        value = re.search(r"= [\d.]+/([\d.]+)/", result.stdout)
        loss = re.search(r"([\d.]+)% packet loss", result.stdout)
        if not value:
            raise ValueError("ICMP-ответа нет. Проверь адрес и доступность ICMP.")
        return {"average": float(value[1]), "loss": float(loss[1]) if loss else None}
    if action not in {"up", "down"}:
        raise ValueError("Неизвестная операция VPN")
    command = launch(["nmcli", "--wait", "20", "connection", action, "uuid", profile["id"]], 23)
    if command.returncode:
        raise ValueError("NetworkManager не выполнил операцию. Проверь профиль и права пользователя.")
    return {"message": "Подключение установлено." if action == "up" else "Подключение отключено."}


def clean_entries(kind, entries):
    if not isinstance(entries, list) or len(entries) > 400:
        raise ValueError("Недопустимый список")
    cleaned = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Недопустимая запись")
        if kind == "apps":
            url = entry.get("url", "")
            parsed = urlsplit(url) if isinstance(url, str) and len(url) <= 500 else None
            if url and (not parsed or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password):
                raise ValueError("Ссылка должна начинаться с http:// или https://")
            cleaned.append({"id": text(entry.get("id"), 120), "name": text(entry.get("name"), 72),
                            "url": url or "", "inProgress": entry.get("inProgress") is True})
        else:
            day = text(entry.get("date"), 10)
            datetime.date.fromisoformat(day)
            task_time = entry.get("time", "")
            if not isinstance(task_time, str) or (task_time and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", task_time)):
                raise ValueError("Неверное время задачи")
            cleaned.append({"id": text(entry.get("id"), 120), "name": text(entry.get("name"), 100), "date": day,
                            "time": task_time, "note": text(entry.get("note"), 100)})
    return cleaned



def start():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    for target in (sample_loop, health_loop):
        threading.Thread(target=target, daemon=True).start()


def snapshot():
    with LOCK:
        return (HISTORY[-1] if HISTORY else None), list(HEALTH)


def load_entries(kind):
    value = load_json(DATA / (kind + ".json"), [])
    try:
        return clean_entries(kind, value)
    except (ValueError, TypeError):
        return []


def save_entries(kind, value):
    cleaned = clean_entries(kind, value)
    with LOCK:
        atomic_json(DATA / (kind + ".json"), cleaned)
    return cleaned
