"""Local Cline ACP client. Permission requests are presented to the dashboard."""
import itertools
import json
import queue
import shutil
import subprocess
import threading


class Agent:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = None
        self.pending = {}
        self.sequence = itertools.count(1)
        self.sessions = {}

    def send(self, payload):
        with self.lock:
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **payload}, ensure_ascii=False) + "\n")
            self.process.stdin.flush()

    def request(self, method, params, timeout):
        result = queue.Queue(maxsize=1)
        request_id = next(self.sequence)
        with self.lock:
            self.pending[request_id] = result
        try:
            self.send({"id": request_id, "method": method, "params": params})
            response = result.get(timeout=timeout)
            if "error" in response:
                raise RuntimeError(response["error"].get("message", "Ошибка Cline"))
            return response.get("result", {})
        except queue.Empty as error:
            raise TimeoutError("Cline не ответил вовремя") from error
        finally:
            with self.lock:
                self.pending.pop(request_id, None)

    def start(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                return
            command = shutil.which("cline")
            if not command:
                raise RuntimeError("Установи Cline CLI и выполни cline auth")
            self.process = subprocess.Popen(
                [command, "--acp", "--auto-approve", "false"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", bufsize=1,
            )
            threading.Thread(target=self.read, args=(self.process,), daemon=True).start()
        try:
            response = self.request("initialize", {
                "protocolVersion": 1, "clientCapabilities": {},
                "clientInfo": {"name": "arch-dashboard", "version": "0.1.0"}
            }, 15)
            if response.get("protocolVersion") != 1:
                raise RuntimeError("Cline не поддерживает ACP v1")
        except Exception:
            self.close()
            raise

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()

    def read(self, process):
        for line in process.stdout:
            try:
                self.receive(json.loads(line))
            except (ValueError, KeyError, TypeError, OSError):
                continue
        with self.lock:
            if process is not self.process:
                return
            for waiter in self.pending.values():
                if waiter.empty():
                    waiter.put_nowait({"error": {"message": "Процесс Cline завершился"}})
            for session in self.sessions.values():
                session["permission"] = None

    def receive(self, message):
        method = message.get("method")
        if not method:
            with self.lock:
                waiter = self.pending.get(message.get("id"))
                if waiter and waiter.empty():
                    waiter.put_nowait(message)
            return
        params = message.get("params", {})
        with self.lock:
            session = next((item for item in self.sessions.values() if item["remote"] == params.get("sessionId")), None)
            if method == "session/update" and session:
                change = params["update"]
                event = change.get("sessionUpdate")
                if event == "agent_message_chunk" and change.get("content", {}).get("type") == "text":
                    session["answer"] = (session["answer"] + change["content"].get("text", ""))[-100000:]
                if event in {"tool_call", "tool_call_update"}:
                    tool_id = change.get("toolCallId")
                    old = session["tools"].get(tool_id, {})
                    session["tools"][tool_id] = {**old, **change}
                    while len(session["tools"]) > 60:
                        session["tools"].pop(next(iter(session["tools"])))
            elif method == "session/request_permission" and session and session["busy"]:
                if session["permission"]:
                    self.send({"id": message["id"], "result": {"outcome": {"outcome": "cancelled"}}})
                else:
                    session["permission"] = {
                        "id": message["id"], "tool": params["toolCall"],
                        "options": [option for option in params["options"] if option["kind"] in {"allow_once", "reject_once"}],
                    }
            elif "id" in message:
                self.send({"id": message["id"], "error": {"code": -32601, "message": "Операция клиента недоступна"}})

    def submit(self, chat, cwd, text):
        with self.lock:
            if chat not in self.sessions:
                if len(self.sessions) >= 20:
                    raise ValueError("Открыто слишком много сессий Cline")
                self.sessions[chat] = {"remote": None, "answer": "", "tools": {}, "permission": None, "busy": False, "error": ""}
            session = self.sessions[chat]
            if session["busy"] or any(item["busy"] for item in self.sessions.values()):
                raise ValueError("Дождись завершения текущего запроса Cline")
            session.update(answer="", tools={}, permission=None, busy=True, error="")
        threading.Thread(target=self.run, args=(session, cwd, text), daemon=True).start()

    def run(self, session, cwd, text):
        try:
            had_process = self.process and self.process.poll() is None
            self.start()
            if not had_process:
                with self.lock:
                    for item in self.sessions.values():
                        item["remote"] = None
            if not session["remote"]:
                response = self.request("session/new", {"cwd": str(cwd), "mcpServers": []}, 45)
                with self.lock:
                    session["remote"] = response["sessionId"]
            self.request("session/prompt", {
                "sessionId": session["remote"], "prompt": [{"type": "text", "text": text}]
            }, 1800)
        except Exception as error:
            with self.lock:
                session["error"] = str(error)[:2000]
        finally:
            with self.lock:
                session["busy"] = False
                session["permission"] = None

    def status(self, chat):
        with self.lock:
            session = self.sessions.get(chat)
            if not session:
                return {"busy": False, "answer": "", "tools": [], "permission": None, "error": ""}
            return json.loads(json.dumps({
                **{key: session[key] for key in ("busy", "answer", "permission", "error")},
                "tools": list(session["tools"].values()),
            }))

    def permission(self, chat, request_id, decision):
        with self.lock:
            request = self.sessions.get(chat, {}).get("permission")
            if not request or request["id"] != request_id:
                raise ValueError("Запрос подтверждения уже закрыт")
            option = next((item for item in request["options"] if item["kind"] == decision), None)
            if not option and decision == "allow_once":
                raise ValueError("Cline не предложил разрешение на одну операцию")
            outcome = {"outcome": "selected", "optionId": option["optionId"]} if option else {"outcome": "cancelled"}
            self.send({"id": request_id, "result": {"outcome": outcome}})
            self.sessions[chat]["permission"] = None

    def cancel(self, chat):
        with self.lock:
            session = self.sessions.get(chat)
            if not session or not session["busy"]:
                return
            if session["permission"]:
                self.permission(chat, session["permission"]["id"], "reject_once")
            if session["remote"]:
                self.send({"method": "session/cancel", "params": {"sessionId": session["remote"]}})
