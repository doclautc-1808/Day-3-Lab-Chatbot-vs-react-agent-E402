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

from prompts import CHATBOT_BASELINE_PROMPT, REACT_SYSTEM_PROMPT  # noqa: E402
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


def _extract_listing_id(query: str) -> str | None:
    match = re.search(r"\b(?:NT|CH|CC)\d{3}\b", query, flags=re.IGNORECASE)
    return match.group(0).upper() if match else None


def _extract_date(query: str) -> str | None:
    match = re.search(r"\b20\d{2}-\d{2}-\d{2}\b", query)
    return match.group(0) if match else None


def _extract_time(query: str) -> str | None:
    match = re.search(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b", query)
    return match.group(0) if match else None


def _extract_phone(query: str) -> str | None:
    match = re.search(r"\b0\d{8,10}\b", query)
    return match.group(0) if match else None


def _extract_customer_name(query: str) -> str | None:
    match = re.search(
        r"(?:họ tên|tên)\s*(?:là|:)?\s*([^,\n]+?)(?=\s*(?:,|sđt|số điện thoại|0\d{8,10}|$))",
        query,
        flags=re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def _extract_location(query: str) -> str | None:
    known_locations = ["Gia Lâm", "Cầu Giấy", "Đa Tốn", "Kiêu Kỵ", "Hà Nội"]
    folded_query = query.casefold()
    return next(
        (location for location in known_locations if location.casefold() in folded_query),
        None,
    )


def _extract_max_price(query: str) -> int | None:
    million_match = re.search(
        r"(?:dưới|tối đa|không quá|khoảng)?\s*(\d+(?:[.,]\d+)?)\s*(?:triệu|tr)\b",
        query,
        flags=re.IGNORECASE,
    )
    if million_match:
        value = float(million_match.group(1).replace(",", "."))
        return int(value * 1_000_000)

    raw_match = re.search(
        r"(?:dưới|tối đa|không quá)\s*(\d{6,9})\s*(?:đ|vnđ)?",
        query,
        flags=re.IGNORECASE,
    )
    return int(raw_match.group(1)) if raw_match else None


def _extract_property_type(query: str) -> str:
    folded_query = query.casefold()
    for property_type in ["căn hộ studio", "căn hộ mini", "phòng trọ"]:
        if property_type in folded_query:
            return property_type
    return ""


def _parse_tool_output(raw_output: str) -> dict:
    try:
        return json.loads(raw_output)
    except (TypeError, json.JSONDecodeError):
        return {
            "status": "error",
            "error_code": "INVALID_TOOL_OUTPUT",
            "message": "Tool trả về dữ liệu không hợp lệ.",
        }


def _format_money(value: int) -> str:
    return f"{value:,}".replace(",", ".") + " VNĐ/tháng"


def _format_search_answer(payload: dict) -> str:
    results = payload.get("results", [])
    if not results:
        return payload.get("message", "Không tìm thấy nhà phù hợp.")

    lines = [f"Tìm thấy {len(results)} lựa chọn phù hợp:"]
    for listing in results:
        verification = "đã xác minh" if listing["verified"] else "chưa xác minh"
        lines.append(
            f"• {listing['id']} — {listing['title']}, "
            f"{listing['area_m2']} m², {_format_money(listing['price'])}, {verification}."
        )
    lines.append("Bạn có thể nhập mã tin để xem chi tiết hoặc kiểm tra lịch xem nhà.")
    return "\n".join(lines)


def _format_detail_answer(payload: dict) -> str:
    if payload.get("status") != "success":
        return payload.get("message", "Không thể lấy chi tiết tin đăng.")
    listing = payload["listing"]
    amenities = ", ".join(listing["amenities"])
    verification = "Đã xác minh" if listing["verified"] else "Chưa xác minh"
    return (
        f"{listing['id']} — {listing['title']}\n"
        f"Địa chỉ: {listing['ward']}, {listing['district']}, {listing['city']}.\n"
        f"Giá: {_format_money(listing['price'])}; diện tích: {listing['area_m2']} m²; "
        f"nội thất: {listing['furnished']}.\n"
        f"Tiện nghi: {amenities}. Trạng thái: {verification}."
    )


def _run_tool(tool_name: str, arguments: dict, events: list[dict]) -> dict:
    """Gọi tool đã đăng ký và ghi Action/Observation vào trace."""
    safe_arguments = dict(arguments)
    if "phone" in safe_arguments and safe_arguments["phone"]:
        phone = safe_arguments["phone"]
        safe_arguments["phone"] = f"{phone[:3]}***{phone[-3:]}"

    events.append(
        _event(
            "action",
            f"Action · {tool_name}",
            json.dumps(safe_arguments, ensure_ascii=False),
        )
    )
    # Các tool booking dùng dữ liệu in-memory dùng chung giữa các HTTP thread.
    with TOOL_LOCK:
        raw_output = AVAILABLE_TOOLS[tool_name](**arguments)
    payload = _parse_tool_output(raw_output)
    events.append(
        _event(
            "observation",
            "Observation",
            json.dumps(payload, ensure_ascii=False, indent=2),
        )
    )
    return payload


def run_react_agent(user_query: str, provider, verbose: bool = True) -> dict:
    """Chạy ReAct Agent cho đề tài tìm và đặt lịch xem nhà."""
    started_at = time.perf_counter()
    events: list[dict] = []
    query_lower = user_query.casefold()
    listing_id = _extract_listing_id(user_query)
    viewing_date = _extract_date(user_query)

    is_booking = "đặt lịch" in query_lower or "xác nhận lịch" in query_lower
    wants_slots = any(word in query_lower for word in ["lịch trống", "khung giờ", "giờ xem"])
    wants_details = any(
        word in query_lower for word in ["chi tiết", "tiện nghi", "nội thất", "diện tích"]
    )
    wants_search = any(
        word in query_lower
        for word in ["tìm phòng", "tìm nhà", "tìm căn hộ", "phòng trọ", "căn hộ"]
    )

    if is_booking:
        viewing_time = _extract_time(user_query)
        phone = _extract_phone(user_query)
        customer_name = _extract_customer_name(user_query)
        confirmed = any(
            phrase in query_lower
            for phrase in ["xác nhận", "tôi đồng ý", "đồng ý đặt", "chốt lịch"]
        )
        missing = [
            label
            for value, label in [
                (listing_id, "mã tin"),
                (viewing_date, "ngày YYYY-MM-DD"),
                (viewing_time, "giờ HH:MM"),
                (customer_name, "họ tên"),
                (phone, "số điện thoại"),
            ]
            if not value
        ]
        if not confirmed:
            missing.append("lời xác nhận rõ ràng")

        events.append(
            _event(
                "thought",
                "Decision",
                "Kiểm tra đủ thông tin và sự xác nhận trước thao tác có side effect.",
            )
        )
        if missing:
            answer = "Chưa thể đặt lịch. Vui lòng bổ sung: " + ", ".join(missing) + "."
        else:
            payload = _run_tool(
                "book_viewing",
                {
                    "listing_id": listing_id,
                    "viewing_date": viewing_date,
                    "viewing_time": viewing_time,
                    "customer_name": customer_name,
                    "phone": phone,
                    "confirmed": True,
                },
                events,
            )
            answer = payload.get("message", "Không thể hoàn tất đặt lịch.")
            if payload.get("status") == "success":
                booking = payload["booking"]
                answer += (
                    f" Mã lịch: {booking['booking_id']}; căn {booking['listing_id']}; "
                    f"{booking['viewing_date']} lúc {booking['viewing_time']}."
                )

    elif wants_slots or (listing_id and viewing_date):
        events.append(
            _event(
                "thought",
                "Decision",
                "Cần kiểm tra lịch của đúng tin đăng và ngày người dùng yêu cầu.",
            )
        )
        if not listing_id or not viewing_date:
            answer = "Vui lòng cung cấp mã tin và ngày xem theo định dạng YYYY-MM-DD."
        else:
            payload = _run_tool(
                "get_available_slots",
                {"listing_id": listing_id, "viewing_date": viewing_date},
                events,
            )
            slots = payload.get("available_slots", [])
            answer = (
                f"Các giờ còn trống của {listing_id} ngày {viewing_date}: "
                + ", ".join(slots)
                + "."
                if slots
                else payload.get("message", "Không có lịch trống.")
            )

    elif listing_id and wants_details:
        events.append(
            _event(
                "thought",
                "Decision",
                "Người dùng đã chọn một mã tin và cần dữ liệu chi tiết.",
            )
        )
        payload = _run_tool(
            "get_listing_details",
            {"listing_id": listing_id},
            events,
        )
        answer = _format_detail_answer(payload)

    elif wants_search:
        location = _extract_location(user_query)
        max_price = _extract_max_price(user_query)
        property_type = _extract_property_type(user_query)
        events.append(
            _event(
                "thought",
                "Decision",
                "Cần lấy khu vực và ngân sách trước khi tìm dữ liệu nhà đang khả dụng.",
            )
        )
        missing = []
        if not location:
            missing.append("khu vực")
        if not max_price:
            missing.append("ngân sách tối đa")

        if missing:
            answer = "Để tìm chính xác, vui lòng cung cấp: " + " và ".join(missing) + "."
        else:
            payload = _run_tool(
                "search_rentals",
                {
                    "location": location,
                    "max_price": max_price,
                    "property_type": property_type,
                },
                events,
            )
            answer = _format_search_answer(payload)

    else:
        events.append(
            _event(
                "thought",
                "Decision",
                "Yêu cầu không cần dữ liệu nhà hoặc lịch hẹn; trả lời trực tiếp bằng LLM.",
            )
        )
        answer = provider.generate(user_query, system_prompt=REACT_SYSTEM_PROMPT)
        answer = str(answer).strip() or "Agent không tạo được phản hồi."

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
