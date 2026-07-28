"""
Core app cho bài Lab 3.

File này cung cấp hai cách chạy:
1. ``python src/app.py``: mở web server phục vụ giao diện HTML/CSS/JS thuần.
2. ``python src/app.py --demo``: chạy so sánh Baseline/ReAct trong terminal.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

# Cho phép import các module nằm cùng thư mục src/ khi chạy trực tiếp.
SRC_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SRC_DIR.parent
WEB_DIR = PROJECT_ROOT / "web"
TRACE_DIR = PROJECT_ROOT / "data"
TRACE_FILE = TRACE_DIR / "traces.jsonl"
sys.path.insert(0, str(SRC_DIR))

from prompts import (  # noqa: E402
    CHATBOT_BASELINE_PROMPT,
    MAX_ITERATIONS,
    NO_RENTAL_INFORMATION_MESSAGE,
    REACT_SYSTEM_PROMPT,
)
from providers import get_llm_provider  # noqa: E402
from tools import AVAILABLE_TOOLS  # noqa: E402

load_dotenv()

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


TRACE_LOCK = threading.Lock()
TOOL_LOCK = threading.Lock()
MAX_REQUEST_BYTES = 1_000_000


def load_test_cases() -> list[dict]:
    """Đọc bộ test case của nhóm."""
    config_path = PROJECT_ROOT / "config" / "test_cases.json"
    with config_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _event(event_type: str, title: str, content: str) -> dict:
    """Tạo một sự kiện trace có cấu trúc ổn định cho UI."""
    return {
        "sequence": 0,
        "type": event_type,
        "title": title,
        "content": content,
    }


def _finish_result(mode: str, answer: str, events: list[dict], started_at: float) -> dict:
    for index, event in enumerate(events, start=1):
        event["sequence"] = index
    return {
        "mode": mode,
        "answer": answer,
        "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
        "events": events,
    }


def _print_result(label: str, query: str, result: dict) -> None:
    """In kết quả có cấu trúc ra terminal để giữ trải nghiệm demo cũ."""
    print(f"\n{label} Câu hỏi: {query}")
    for event in result["events"]:
        print(f"{event['title']}: {event['content']}")


def run_baseline_chatbot(user_query: str, provider, verbose: bool = True) -> dict:
    """Chạy chatbot thuần LLM, không cho phép gọi tool, và trả trace có cấu trúc."""
    started_at = time.perf_counter()
    events = [
        _event(
            "input",
            "Input",
            "Nhận câu hỏi và chuyển thẳng tới LLM ở chế độ không có công cụ.",
        )
    ]

    response = provider.generate(user_query, system_prompt=CHATBOT_BASELINE_PROMPT)
    response = str(response).strip() or "Chatbot không tạo được phản hồi."
    events.append(_event("final", "Final Answer", response))
    result = _finish_result("baseline", response, events, started_at)

    if verbose:
        _print_result("💬 [CHATBOT BASELINE]", user_query, result)
    return result


def _parse_tool_output(raw_output: str) -> dict:
    try:
        return json.loads(raw_output)
    except (TypeError, json.JSONDecodeError):
        return {
            "status": "error",
            "error_code": "INVALID_TOOL_OUTPUT",
            "message": "Tool trả về dữ liệu không hợp lệ.",
        }


def _redact_arguments(arguments: dict) -> dict:
    """Che dữ liệu nhạy cảm trước khi đưa Action vào trace công khai."""
    safe_arguments = dict(arguments)
    if "phone" in safe_arguments and safe_arguments["phone"]:
        phone = str(safe_arguments["phone"])
        safe_arguments["phone"] = f"{phone[:3]}***{phone[-3:]}"
    return safe_arguments


def _tool_error(error_code: str, message: str) -> dict:
    return {
        "status": "error",
        "error_code": error_code,
        "message": message,
    }


def _run_tool(tool_name: str, arguments: dict, events: list[dict]) -> dict:
    """Xác thực, gọi tool và ghi cặp Action/Observation vào trace."""
    safe_arguments = (
        _redact_arguments(arguments)
        if isinstance(arguments, dict)
        else {"raw_arguments": str(arguments)}
    )
    events.append(
        _event(
            "action",
            f"Action · {tool_name}",
            json.dumps(safe_arguments, ensure_ascii=False),
        )
    )

    if tool_name not in AVAILABLE_TOOLS:
        payload = _tool_error(
            "UNKNOWN_TOOL",
            f"Tool '{tool_name}' không tồn tại. Chỉ được dùng: "
            + ", ".join(AVAILABLE_TOOLS),
        )
    elif not isinstance(arguments, dict):
        payload = _tool_error(
            "INVALID_ARGUMENTS",
            "Tham số Action phải là một JSON object.",
        )
    else:
        try:
            # Tool booking dùng dữ liệu in-memory chung giữa các HTTP thread.
            with TOOL_LOCK:
                raw_output = AVAILABLE_TOOLS[tool_name](**arguments)
            payload = _parse_tool_output(raw_output)
        except TypeError as error:
            payload = _tool_error(
                "INVALID_ARGUMENTS",
                f"Tham số không đúng tool contract: {error}",
            )
        except Exception:
            payload = _tool_error(
                "TOOL_EXECUTION_ERROR",
                "Tool gặp lỗi khi thực thi. Agent cần thử phương án an toàn khác.",
            )

    events.append(
        _event(
            "observation",
            "Observation",
            json.dumps(payload, ensure_ascii=False, indent=2),
        )
    )
    return payload


def _parse_react_response(response: str) -> dict:
    """Tách Thought, Action hoặc Final Answer từ một phản hồi của LLM."""
    cleaned = str(response).strip().strip("`").strip()
    thought_match = re.search(
        r"(?ims)^\s*Thought\s*:\s*(.+?)(?=^\s*(?:Action|Final Answer)\s*:|\Z)",
        cleaned,
    )
    action_match = re.search(
        r"(?ims)^\s*Action\s*:\s*([A-Za-z_]\w*)\s*\[(.*)\]\s*$",
        cleaned,
    )
    final_match = re.search(
        r"(?ims)^\s*Final Answer\s*:\s*(.+)\Z",
        cleaned,
    )

    parsed = {
        "thought": thought_match.group(1).strip() if thought_match else "",
        "action": None,
        "final_answer": final_match.group(1).strip() if final_match else "",
        "raw": cleaned,
    }
    if not action_match:
        return parsed

    tool_name = action_match.group(1)
    raw_arguments = action_match.group(2).strip()
    try:
        arguments = json.loads(raw_arguments)
        argument_error = "" if isinstance(arguments, dict) else "Tham số phải là JSON object."
    except json.JSONDecodeError as error:
        arguments = {}
        argument_error = f"JSON không hợp lệ: {error.msg}."

    parsed["action"] = {
        "tool_name": tool_name,
        "arguments": arguments,
        "argument_error": argument_error,
        "raw_arguments": raw_arguments,
    }
    return parsed


def _build_react_prompt(user_query: str, scratchpad: list[str], iteration: int) -> str:
    history = "\n\n".join(scratchpad) if scratchpad else "(chưa có bước nào)"
    return (
        f"USER QUESTION:\n{user_query}\n\n"
        f"SCRATCHPAD:\n{history}\n\n"
        f"ITERATION: {iteration}/{MAX_ITERATIONS}\n"
        "Hãy tạo đúng MỘT bước tiếp theo. Nếu cần dữ liệu, trả Thought và Action "
        "rồi dừng. Nếu đã đủ dữ liệu, trả Thought và Final Answer."
    )


def _search_request_lacks_required_information(user_query: str) -> bool:
    """Nhận diện yêu cầu tìm phòng thiếu khu vực hoặc ngân sách."""
    query = user_query.casefold()
    is_search_request = "tìm" in query and any(
        keyword in query
        for keyword in ["phòng", "trọ", "nhà", "căn hộ"]
    )
    if not is_search_request:
        return False
    if re.search(r"\b(?:NT|CH|CC)\d{3}\b", user_query, flags=re.IGNORECASE):
        return False

    has_location = re.search(
        r"\b(?:ở|tại|gần)\s+[\wÀ-ỹ]",
        user_query,
        flags=re.IGNORECASE,
    ) is not None
    has_budget = re.search(
        r"(?:\d+(?:[.,]\d+)?\s*(?:triệu|tr)\b|\d{6,9}\s*(?:đ|vnđ)\b)",
        user_query,
        flags=re.IGNORECASE,
    ) is not None
    return not (has_location and has_budget)


def run_react_agent(user_query: str, provider, verbose: bool = True) -> dict:
    """Chạy vòng lặp ReAct: LLM → Action → Observation → LLM."""
    started_at = time.perf_counter()
    events: list[dict] = []
    scratchpad: list[str] = []
    answer = ""
    missing_search_information = _search_request_lacks_required_information(user_query)
    empty_search_observed = False

    for iteration in range(1, MAX_ITERATIONS + 1):
        model_prompt = _build_react_prompt(user_query, scratchpad, iteration)
        response = provider.generate(model_prompt, system_prompt=REACT_SYSTEM_PROMPT)
        parsed = _parse_react_response(response)

        thought = parsed["thought"] or "LLM không cung cấp Thought đúng định dạng."
        events.append(_event("thought", f"Thought · Step {iteration}", thought))

        if missing_search_information:
            answer = NO_RENTAL_INFORMATION_MESSAGE
            break

        action = parsed["action"]
        if action:
            if action["argument_error"]:
                payload = _tool_error(
                    "ACTION_PARSE_ERROR",
                    action["argument_error"],
                )
                events.append(
                    _event(
                        "action",
                        f"Action · {action['tool_name']}",
                        action["raw_arguments"],
                    )
                )
                events.append(
                    _event(
                        "observation",
                        "Observation",
                        json.dumps(payload, ensure_ascii=False, indent=2),
                    )
                )
            else:
                payload = _run_tool(
                    action["tool_name"],
                    action["arguments"],
                    events,
                )

            if action["tool_name"] == "search_rentals":
                empty_search_observed = (
                    payload.get("status") != "success"
                    or not payload.get("results")
                )

            scratchpad.append(
                f"Thought: {thought}\n"
                f"Action: {action['tool_name']}["
                f"{json.dumps(action['arguments'], ensure_ascii=False)}]\n"
                f"Observation: {json.dumps(payload, ensure_ascii=False)}"
            )
            continue

        if parsed["final_answer"]:
            answer = (
                NO_RENTAL_INFORMATION_MESSAGE
                if empty_search_observed
                else parsed["final_answer"]
            )
            break

        payload = _tool_error(
            "INVALID_REACT_FORMAT",
            "Phản hồi phải chứa Action hoặc Final Answer đúng định dạng.",
        )
        events.append(
            _event(
                "observation",
                "Observation · Format Guardrail",
                json.dumps(payload, ensure_ascii=False, indent=2),
            )
        )
        scratchpad.append(
            f"Thought: {thought}\n"
            f"Observation: {json.dumps(payload, ensure_ascii=False)}"
        )

    if not answer:
        answer = (
            NO_RENTAL_INFORMATION_MESSAGE
            if missing_search_information or empty_search_observed
            else (
                f"Agent đã dừng an toàn sau {MAX_ITERATIONS} vòng mà chưa tạo được "
                "câu trả lời hoàn chỉnh. Vui lòng bổ sung thông tin hoặc thử lại."
            )
        )
        events.append(
            _event(
                "guardrail",
                "Guardrail",
                f"Đã đạt MAX_ITERATIONS={MAX_ITERATIONS}; vòng lặp bị ngắt an toàn.",
            )
        )

    events.append(_event("final", "Final Answer", answer))
    result = _finish_result("react", answer, events, started_at)
    if verbose:
        _print_result("🤖 [REACT AGENT]", user_query, result)
    return result


def _save_trace(trace: dict) -> None:
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(trace, ensure_ascii=False)
    with TRACE_LOCK:
        with TRACE_FILE.open("a", encoding="utf-8") as file:
            file.write(serialized + "\n")


def load_traces(limit: int = 50) -> list[dict]:
    """Đọc các trace mới nhất; bỏ qua dòng lỗi thay vì làm hỏng API."""
    if not TRACE_FILE.exists():
        return []

    traces = []
    with TRACE_LOCK:
        with TRACE_FILE.open("r", encoding="utf-8") as file:
            for line in file:
                try:
                    traces.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return list(reversed(traces[-limit:]))


def execute_query(user_query: str, mode: str, provider=None) -> dict:
    """Điểm nối dùng chung cho terminal và HTTP API."""
    query = str(user_query).strip()
    if not query:
        raise ValueError("Câu hỏi không được để trống.")
    if mode not in {"baseline", "react", "compare"}:
        raise ValueError("Mode phải là baseline, react hoặc compare.")

    active_provider = provider or get_llm_provider()
    created_at = datetime.now(timezone.utc).isoformat()
    results = []
    if mode in {"baseline", "compare"}:
        results.append(run_baseline_chatbot(query, active_provider, verbose=False))
    if mode in {"react", "compare"}:
        results.append(run_react_agent(query, active_provider, verbose=False))

    trace = {
        "id": uuid.uuid4().hex,
        "created_at": created_at,
        "query": query,
        "mode": mode,
        "provider": active_provider.__class__.__name__,
        "model": getattr(active_provider, "model_name", "Offline Mock Mode"),
        "results": results,
    }
    _save_trace(trace)
    return trace


class AppRequestHandler(BaseHTTPRequestHandler):
    """HTTP API và static-file server tối giản, không phụ thuộc framework."""

    server_version = "AgentTraceLab/1.0"

    def log_message(self, format_string: str, *args) -> None:
        print(f"[web] {self.address_string()} - {format_string % args}")

    def _send_json(self, payload: dict | list, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, file_name: str) -> None:
        file_path = WEB_DIR / file_name
        if not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy tài nguyên.")
            return
        body = file_path.read_bytes()
        content_type, _ = mimetypes.guess_type(file_path.name)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        static_routes = {
            "/": "index.html",
            "/index.html": "index.html",
            "/styles.css": "styles.css",
            "/app.js": "app.js",
            "/design-decisions.html": "design-decisions.html",
        }
        if parsed.path in static_routes:
            self._send_static(static_routes[parsed.path])
            return
        if parsed.path == "/api/health":
            self._send_json({"status": "ok"})
            return
        if parsed.path == "/api/test-cases":
            self._send_json(load_test_cases())
            return
        if parsed.path == "/api/traces":
            query = parse_qs(parsed.query)
            try:
                limit = max(1, min(int(query.get("limit", ["50"])[0]), 100))
            except ValueError:
                limit = 50
            self._send_json(load_traces(limit))
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy đường dẫn.")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/run":
            self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy đường dẫn.")
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
                raise ValueError("Kích thước request không hợp lệ.")
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
            trace = execute_query(
                user_query=payload.get("query", ""),
                mode=payload.get("mode", "compare"),
            )
            self._send_json(trace, HTTPStatus.CREATED)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(
                {"error": "Request body phải là JSON UTF-8 hợp lệ."},
                HTTPStatus.BAD_REQUEST,
            )
        except ValueError as error:
            self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            print(f"[web] Lỗi xử lý request: {error}")
            self._send_json(
                {"error": "Không thể xử lý yêu cầu. Vui lòng thử lại."},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )


def run_web_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Khởi động web app; Ctrl+C để dừng."""
    if not WEB_DIR.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục giao diện: {WEB_DIR}")
    server = ThreadingHTTPServer((host, port), AppRequestHandler)
    print("==================================================")
    print("🏫 VINUNI LAB 3 · AGENT TRACE EXPLORER")
    print("==================================================")
    print(f"🌐 Mở trình duyệt tại: http://{host}:{port}")
    print("🛑 Nhấn Ctrl+C để dừng server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang dừng server...")
    finally:
        server.server_close()


def run_terminal_demo() -> None:
    provider = get_llm_provider()
    sample_query = "Tìm phòng trọ ở Gia Lâm dưới 5 triệu mỗi tháng."
    print("==================================================")
    print("🏫 VINUNI LAB 3 · CHATBOT VS REACT AGENT")
    print("==================================================")
    _print_result(
        "💬 [CHATBOT BASELINE]",
        sample_query,
        run_baseline_chatbot(sample_query, provider, verbose=False),
    )
    _print_result(
        "🤖 [REACT AGENT]",
        sample_query,
        run_react_agent(sample_query, provider, verbose=False),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chatbot vs ReAct Agent")
    parser.add_argument("--demo", action="store_true", help="Chạy demo trong terminal.")
    parser.add_argument("--host", default="127.0.0.1", help="Địa chỉ web server.")
    parser.add_argument("--port", default=8000, type=int, help="Cổng web server.")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    if arguments.demo:
        run_terminal_demo()
    else:
        run_web_server(arguments.host, arguments.port)
