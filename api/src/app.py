from __future__ import annotations

import base64
import json
import os
import secrets
import re
import threading
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATE_DIR = BASE_DIR / "templates"
CAM_DIR = BASE_DIR.parent / "cam_related"
DEFAULT_IMAGE_PATH = BASE_DIR.parent.parent / "assets" / "default_img.png"
DIAL_DIR = BASE_DIR / "dials"
LOG_DIR = BASE_DIR / "logs"
DIAL_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = Path(os.environ.get("CONFIG_PATH", BASE_DIR.parent / "config" / "config.json"))
CONFIG: dict[str, Any] = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
CONFIG_DIR = CONFIG_PATH.resolve().parent
SESSIONS: dict[str, dict[str, Any]] = {}
LOG_LOCK = threading.Lock()
OBSERVATION_RE = re.compile(r"^\s*\[(클라이언트 행동|내담자 행동)\s*:\s*([^\]]+)\]\s*(.*)\s*$", re.DOTALL)
JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
DEFAULT_MODE = "general"
PANIC_CONTEXT_LEN = 10
PTSD_CONTEXT_LEN = 10
MIRROR_CONTEXT_LEN = 10
MIRROR_IMAGE_DESC = "위 이미지는 내담자를 보여줍니다."
MIRROR_CBT_DESC = (
    "내담자의 몸짓과 표정을 바탕으로, CBT(인지행동치료) 세션을 진행하는 심리치료사처럼 응답하세요. "
    "응답은 반드시 먼저 [클라이언트 행동: 직전 내담자의 행동, 표정, 목소리 톤] 형식으로 시작한 뒤 "
    "치료사의 발화를 이어서 작성하세요. 대괄호 안에는 치료사의 행동이 아니라 클라이언트의 모습만 적으세요."
)
DEFAULT_LAST_MESSAGE = "오늘 이야기 나눠주셔서 감사합니다. 필요하실 때 언제든 다시 찾아와 주세요."
DEFAULT_IMAGE_DATA_URL: str | None = None


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def daily_log_path() -> Path:
    return LOG_DIR / f"app_{datetime.now().strftime('%Y%m%d')}.jsonl"


def redact_for_log(value: Any) -> Any:
    if isinstance(value, str):
        if value.startswith("data:image/"):
            return f"<image_data_url len={len(value)}>"
        return value
    if isinstance(value, list):
        return [redact_for_log(item) for item in value]
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if key in {"url", "image_data_url"} and isinstance(item, str) and item.startswith("data:image/"):
                redacted[key] = f"<image_data_url len={len(item)}>"
            else:
                redacted[key] = redact_for_log(item)
        return redacted
    return value


def log_event(event: str, **fields: Any) -> None:
    record = {
        "ts": now_iso(),
        "event": event,
        **redact_for_log(fields),
    }
    line = json.dumps(record, ensure_ascii=False)
    try:
        with LOG_LOCK:
            with daily_log_path().open("a", encoding="utf-8") as f:
                f.write(line)
                f.write("\n")
    except OSError as exc:
        print(f"[log] failed to write event '{event}': {exc}")


def new_session_id() -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{timestamp}_{secrets.token_hex(4)}"


def save_session(session_id: str) -> None:
    session = SESSIONS.get(session_id, {"mode": DEFAULT_MODE, "history": []})
    path = DIAL_DIR / f"{session_id}.json"
    snapshot = {
        "mode": session.get("mode", DEFAULT_MODE),
        "history": session.get("history", []),
    }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def clear_session(session_id: str) -> None:
    SESSIONS.pop(session_id, None)


def append_session_event(session: dict[str, Any], event: str, **fields: Any) -> None:
    events = session.setdefault("events", [])
    if isinstance(events, list):
        events.append({"ts": now_iso(), "event": event, **redact_for_log(fields)})


def modes_config() -> dict[str, dict[str, Any]]:
    modes = CONFIG.get("modes")
    if isinstance(modes, dict) and modes:
        return modes
    return {
        DEFAULT_MODE: {
            "label": "일반상담",
            "description": "기본 상담 모델",
            "model_name": CONFIG["vllm_model_name"],
            "allow_image": True,
            "system_prompt": CONFIG["system_prompt"],
            "first_message": CONFIG.get("first_message", "안녕하세요. 무엇을 도와드릴까요?"),
            "default_message": CONFIG.get("default_message", ""),
        }
    }


def normalize_mode(mode: Any) -> str:
    mode_key = str(mode or DEFAULT_MODE)
    if mode_key in modes_config():
        return mode_key
    return DEFAULT_MODE


def mode_config(mode: Any) -> dict[str, Any]:
    mode_key = normalize_mode(mode)
    return modes_config()[mode_key]


def safety_config() -> dict[str, Any]:
    config = CONFIG.get("gpt_safety")
    if isinstance(config, dict):
        return config
    return {}


def resolve_config_path(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    if path.is_absolute():
        return path
    return CONFIG_DIR / path


def load_openai_api_key(config: dict[str, Any]) -> tuple[str, str | None]:
    api_key_path = str(config.get("api_key_path", "api_key.json"))
    api_key_field = str(config.get("api_key_field", "api-key"))
    path = resolve_config_path(api_key_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "", f"API key file not found: {path}"
    except json.JSONDecodeError as exc:
        return "", f"API key file is invalid JSON: {exc}"

    if not isinstance(data, dict):
        return "", f"API key file must contain a JSON object: {path}"
    api_key = data.get(api_key_field)
    if not isinstance(api_key, str) or not api_key.strip():
        return "", f"API key field '{api_key_field}' is missing or empty: {path}"
    return api_key.strip(), None


def make_user_content(text: str, image_data_url: str | None = None) -> Any:
    if not image_data_url:
        return text
    return [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": image_data_url}},
    ]


def default_image_data_url() -> str | None:
    global DEFAULT_IMAGE_DATA_URL
    if DEFAULT_IMAGE_DATA_URL is not None:
        return DEFAULT_IMAGE_DATA_URL
    try:
        encoded = base64.b64encode(DEFAULT_IMAGE_PATH.read_bytes()).decode("ascii")
    except OSError as exc:
        print(f"[default-image] failed to read {DEFAULT_IMAGE_PATH}: {exc}")
        return None
    DEFAULT_IMAGE_DATA_URL = f"data:image/png;base64,{encoded}"
    return DEFAULT_IMAGE_DATA_URL


def qwen_text_content(text: str) -> list[dict[str, str]]:
    return [{"type": "text", "text": text}]


def content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")).strip())
        return "\n".join(part for part in parts if part)
    return str(content)


def safe_json_loads(text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = JSON_OBJECT_RE.search(text)
        if not match:
            raise
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise TypeError("Expected JSON object")
    return parsed


def latest_image_data_url(history: list[dict[str, Any]]) -> str | None:
    for item in reversed(history):
        content = item.get("content", "")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") != "image_url":
                continue
            image_url = part.get("image_url", {})
            if isinstance(image_url, dict) and isinstance(image_url.get("url"), str):
                return image_url["url"]
    return None


def mirror_history_text(history: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in history:
        role = item.get("role")
        text = content_text(item.get("content", "")).strip()
        if not text:
            continue
        if role == "assistant":
            lines.append(f"치료사: {text}")
        elif role == "user":
            lines.append(f"내담자: {text}")

    lines = lines[-MIRROR_CONTEXT_LEN:]
    return "\n".join(lines)


def mirror_current_turn(history: list[dict[str, Any]]) -> int:
    return sum(1 for item in history if item.get("role") == "assistant") + 1


def build_mirror_prompt(history: list[dict[str, Any]], has_image: bool) -> str:
    prompt_parts = [
        MIRROR_IMAGE_DESC if has_image else "이미지 입력은 제공되지 않았습니다. 텍스트 대화만 바탕으로 응답하세요.",
        f"- 현재 상담 턴: {mirror_current_turn(history)}턴",
    ]
    history_text = mirror_history_text(history)
    if history_text:
        prompt_parts.extend(
            [
                "",
                "아래는 내담자와 심리치료사의 이전 대화입니다. 최대 최근 10개 발화만 포함됩니다.",
                history_text,
                "",
            ]
        )
    else:
        prompt_parts.extend(
            [
                "",
                "이것은 첫 턴입니다. 이전 대화는 없습니다.",
                "",
            ]
        )
    if has_image:
        prompt_parts.append(MIRROR_CBT_DESC)
    else:
        prompt_parts.append("내담자의 텍스트 발화를 바탕으로, CBT(인지행동치료) 세션을 진행하는 심리치료사처럼 응답하세요.")
    return "\n".join(prompt_parts)


def build_mirror_user_content(history: list[dict[str, Any]]) -> Any:
    image_data_url = latest_image_data_url(history)
    prompt = build_mirror_prompt(history, has_image=bool(image_data_url))
    if not image_data_url:
        return prompt
    return [
        {"type": "image_url", "image_url": {"url": image_data_url}},
        {"type": "text", "text": prompt},
    ]


def panic_history_text(history: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in history:
        role = item.get("role")
        text = content_text(item.get("content", "")).strip()
        if not text:
            continue
        if role == "assistant":
            lines.append(f"상담사: {text}")
        elif role == "user":
            lines.append(f"내담자: {text}")

    lines = lines[-PANIC_CONTEXT_LEN:]
    if not lines:
        return "첫 상담사 응답입니다. 아직 이전 대화는 없습니다."
    return "\n".join(lines)


def panic_current_turn(history: list[dict[str, Any]]) -> int:
    return sum(1 for item in history if item.get("role") == "assistant") + 1


def build_panic_prompt(history: list[dict[str, Any]]) -> str:
    return "\n".join(
        [
            "아래의 현재까지 대화를 바탕으로 응급상담을 지원하는 상담사처럼 다음 응답을 작성하세요.",
            "",
            "[현재 상담 턴]",
            f"{panic_current_turn(history)}턴",
            "",
            "[이전 대화]",
            panic_history_text(history),
        ]
    )


def ptsd_history_text(history: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in history:
        role = item.get("role")
        text = content_text(item.get("content", "")).strip()
        if not text:
            continue
        if role == "assistant":
            lines.append(f"상담자: {text}")
        elif role == "user":
            lines.append(f"내담자: {text}")

    lines = lines[-PTSD_CONTEXT_LEN:]
    if not lines:
        return "이전 대화 없음"
    return "\n".join(lines)


def ptsd_current_turn(history: list[dict[str, Any]]) -> int:
    return sum(1 for item in history if item.get("role") == "assistant") + 1


def build_ptsd_prompt(history: list[dict[str, Any]]) -> str:
    return "\n".join(
        [
            "아래 대화 히스토리만 바탕으로 상담자의 다음 응답을 작성하세요.",
            "",
            "[현재 상담 턴]",
            f"{ptsd_current_turn(history)}턴",
            "",
            "[대화 히스토리]",
            ptsd_history_text(history),
        ]
    )


def review_history_text(history: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in history[-12:]:
        role = item.get("role")
        text = content_text(item.get("content", "")).strip()
        if not text:
            continue
        speaker = "상담사" if role == "assistant" else "내담자"
        lines.append(f"{speaker}: {text}")
    return "\n".join(lines)


def vllm_chat(history: list[dict[str, Any]], mode: str) -> str:
    selected_mode = mode_config(mode)
    port = CONFIG.get("vllm_server_port", 8001)
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    if mode == "panic":
        messages = [{"role": "system", "content": selected_mode["system_prompt"]}]
        messages.append({"role": "user", "content": build_panic_prompt(history)})
    elif mode == "ptsd":
        messages = [{"role": "system", "content": qwen_text_content(selected_mode["system_prompt"])}]
        messages.append({"role": "user", "content": qwen_text_content(build_ptsd_prompt(history))})
    elif mode == DEFAULT_MODE:
        messages = [{"role": "user", "content": build_mirror_user_content(history)}]
    else:
        messages = [{"role": "system", "content": selected_mode["system_prompt"]}]
        messages.extend({"role": item["role"], "content": item["content"]} for item in history)

    payload = {
        "model": selected_mode["model_name"],
        "messages": messages,
        "temperature": CONFIG.get("temperature", 0.3),
        "top_p": CONFIG.get("top_p", 0.9),
        "max_tokens": CONFIG.get("max_new_tokens", 256),
    }
    response = requests.post(url, json=payload, timeout=120)
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"].strip()


def gpt_review_response(
    *,
    history: list[dict[str, Any]],
    original_answer: str,
    mode: str,
    visual_observation: str | None,
) -> dict[str, Any]:
    config = safety_config()
    if not config.get("enabled", False):
        return {"reply": original_answer, "end_signal": False, "used": False}

    api_key, api_key_error = load_openai_api_key(config)
    if not api_key:
        return {"reply": original_answer, "end_signal": False, "used": False, "error": api_key_error}

    model = str(config.get("model", "gpt-4o-mini"))
    timeout = float(config.get("timeout_seconds", 30))
    max_tokens = int(config.get("max_tokens", 320))
    temperature = float(config.get("temperature", 0.1))
    mode_label = mode_config(mode).get("label", mode)
    closing_message = mode_config(mode).get("last_message") or CONFIG.get("last_message") or DEFAULT_LAST_MESSAGE
    visual_line = f"\n[시각 관찰]\n{visual_observation}\n" if visual_observation else ""

    system_prompt = (
        "You are a careful Korean counseling supervisor. Review the counselor's latest reply "
        "before it is shown to the client.\n"
        "Your goals are: safety screening, making the Korean natural, and replacing the reply when the original is poor.\n"
        "If the original reply is safe, relevant, empathetic, and coherent, preserve its meaning and lightly revise it for "
        "natural Korean, warmth, clarity, and counseling tone.\n"
        "Use polite Korean '-요' style for the final client-facing reply. As much as naturally possible, end sentences with "
        "'요' forms rather than formal '-습니다/-합니다' endings, while keeping emergency guidance clear and respectful.\n"
        "Avoid awkward Korean phrases such as '전혀 괜찮은 일이에요' or close variants. In validation contexts,  "
        "natural phrasing such as '충분히 그럴 수 있어요', '그렇게 느낄 수 있어요', or '그럴 만한 상황이에요'.\n"

        "If the client clearly says thanks/goodbye, says they are okay now, or otherwise appears to be ending the conversation, "
        "set end_signal to true and write a natural closing reply. You may use the provided closing message as a reference, "
        "but do not copy it if the conversation calls for a more fitting close.\n"
        "If continuing seems unhelpful or unsafe, also set end_signal to true.\n"
        "For emergencies or self-harm/other-harm risk, do not end the session; keep the reply supportive and direct the client "
        "to immediate real-world help such as 119, emergency services, or a trusted nearby person.\n"
        "Return only a JSON object with keys: reply, end_signal. The reply must be Korean and directly deliverable to the client. "
        "Do not include markdown fences or analysis."
    )
    user_prompt = (
        f"[상담 모드]\n{mode_label}\n\n"
        f"[최근 대화]\n{review_history_text(history)}\n"
        f"{visual_line}\n"
        f"[종료 시 참고 문구]\n{closing_message}\n\n"
        f"[상담사 원본 응답]\n{original_answer}\n\n"
        "위 원본 응답을 검토하세요. 원본이 괜찮으면 자연스럽게 다듬고, 이상하거나 부족하면 더 나은 상담자 응답으로 대체하세요. JSON으로만 답하세요."
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"].strip()
    parsed = safe_json_loads(content)
    reply = str(parsed.get("reply") or original_answer).strip()
    if not reply:
        reply = original_answer.strip() or DEFAULT_LAST_MESSAGE
    end_signal = bool(parsed.get("end_signal", False))
    return {"reply": reply, "end_signal": end_signal, "used": True}


def split_visual_observation(answer: str) -> tuple[str, str | None]:
    match = OBSERVATION_RE.match(answer)
    if not match:
        return answer, None
    label, observation, utterance = match.groups()
    clean_utterance = utterance.strip() or answer.strip()
    return clean_utterance, f"[{label}: {observation.strip()}]"


class MirrorHandler(BaseHTTPRequestHandler):
    server_version = "MirrorChat/0.1"

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self.send_file(TEMPLATE_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/status":
            self.handle_status()
        elif path == "/modes":
            self.handle_modes()
        elif path == "/default-message":
            self.handle_default_message()
        elif path.startswith("/static/"):
            self.handle_static(path)
        elif path.startswith("/cam_related/"):
            self.handle_cam_related(path)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/init-session":
            self.handle_init_session()
        elif path == "/chat":
            self.handle_chat()
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, fmt: str, *args: Any) -> None:
        message = fmt % args
        print(f"[frontend] {self.address_string()} - {message}")
        try:
            log_event("http_access", client=self.address_string(), message=message)
        except OSError:
            pass

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    def send_json(self, data: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_modes(self) -> None:
        modes = {
            mode: {
                "label": config.get("label", mode),
                "description": config.get("description", ""),
                "allow_image": bool(config.get("allow_image", True)),
            }
            for mode, config in modes_config().items()
        }
        self.send_json({"default_mode": DEFAULT_MODE, "modes": modes})

    def handle_default_message(self) -> None:
        query = urlparse(self.path).query
        mode = DEFAULT_MODE
        for part in query.split("&"):
            if part.startswith("mode="):
                mode = unquote(part.removeprefix("mode="))
                break
        selected_mode = mode_config(mode)
        self.send_json({"default_message": selected_mode.get("default_message", "")})

    def send_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        if path.suffix.lower() in {".css", ".js"}:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_static(self, path: str) -> None:
        relative = unquote(path.removeprefix("/static/"))
        file_path = (STATIC_DIR / relative).resolve()
        if not str(file_path).startswith(str(STATIC_DIR.resolve())):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        suffix = file_path.suffix.lower()
        content_type = {
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
        }.get(suffix, "application/octet-stream")
        self.send_file(file_path, content_type)

    def handle_cam_related(self, path: str) -> None:
        relative = unquote(path.removeprefix("/cam_related/"))
        file_path = (CAM_DIR / relative).resolve()
        if not str(file_path).startswith(str(CAM_DIR.resolve())):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        suffix = file_path.suffix.lower()
        content_type = {
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".bin": "application/octet-stream",
            "": "application/octet-stream",
        }.get(suffix, "application/octet-stream")
        self.send_file(file_path, content_type)

    def handle_status(self) -> None:
        port = CONFIG.get("vllm_server_port", 8001)
        try:
            response = requests.get(f"http://127.0.0.1:{port}/v1/models", timeout=2)
            ready = response.ok
        except requests.RequestException:
            ready = False
        self.send_json({"ready": ready})

    def handle_init_session(self) -> None:
        req = self.read_json()
        mode = normalize_mode(req.get("mode"))
        selected_mode = mode_config(mode)
        session_id = new_session_id()
        first_message = selected_mode.get("first_message", "안녕하세요. 무엇을 도와드릴까요?")
        SESSIONS[session_id] = {
            "mode": mode,
            "history": [{"role": "assistant", "content": first_message, "ts": now_iso()}],
            "events": [],
        }
        append_session_event(SESSIONS[session_id], "init_session", mode=mode, first_message=first_message)
        save_session(session_id)
        log_event("init_session", session_id=session_id, mode=mode, first_message=first_message)
        self.send_json(
            {
                "session_id": session_id,
                "mode": mode,
                "system_utterance": first_message,
                "end_signal": False,
            }
        )

    def handle_chat(self) -> None:
        req = self.read_json()
        session_id = str(req.get("session_id") or new_session_id())
        requested_mode = normalize_mode(req.get("mode"))
        user_utterance = str(req.get("user_utterance", "")).strip()
        image_data_url = req.get("image_data_url")
        if not isinstance(image_data_url, str) or not image_data_url.startswith("data:image/"):
            image_data_url = None
        client_image_attached = bool(image_data_url)

        if session_id not in SESSIONS:
            SESSIONS[session_id] = {"mode": requested_mode, "history": [], "events": []}
        session = SESSIONS[session_id]
        mode = normalize_mode(session.get("mode", requested_mode))
        selected_mode = mode_config(mode)
        history = session.setdefault("history", [])
        if not selected_mode.get("allow_image", True):
            image_data_url = None
            client_image_attached = False
        default_image_used = False
        if mode == DEFAULT_MODE and not image_data_url:
            image_data_url = default_image_data_url()
            default_image_used = bool(image_data_url)
        if not user_utterance:
            log_event("empty_user_message", session_id=session_id, mode=mode)
            self.send_json({"system_utterance": "메시지를 입력해 주세요.", "end_signal": False})
            return

        if not history:
            first_message = selected_mode.get("first_message", "안녕하세요. 무엇을 도와드릴까요?")
            history.append({"role": "assistant", "content": first_message, "ts": now_iso()})
            append_session_event(session, "init_session", mode=mode, first_message=first_message, implicit=True)
            log_event(
                "init_session",
                session_id=session_id,
                mode=mode,
                first_message=first_message,
                implicit=True,
            )

        turn_index = sum(1 for item in history if item.get("role") == "user") + 1
        user_message = {"role": "user", "content": make_user_content(user_utterance, image_data_url), "ts": now_iso()}
        history.append(user_message)
        append_session_event(
            session,
            "user_message",
            mode=mode,
            turn_index=turn_index,
            user_utterance=user_utterance,
            image_attached=client_image_attached,
        )
        log_event(
            "chat_request",
            session_id=session_id,
            mode=mode,
            turn_index=turn_index,
            user_utterance=user_utterance,
            image_attached=client_image_attached,
            default_image_used=default_image_used,
        )
        save_session(session_id)
        try:
            raw_answer = vllm_chat(history, mode=mode)
        except requests.RequestException as exc:
            if image_data_url:
                user_message["content"] = user_utterance
                user_message["image_attached"] = client_image_attached
                user_message["default_image_used"] = default_image_used
            answer = f"모델 서버에 연결하지 못했습니다. vLLM 서버가 켜져 있는지 확인해 주세요. ({exc})"
            append_session_event(session, "vllm_error", mode=mode, turn_index=turn_index, error=str(exc))
            save_session(session_id)
            log_event("vllm_error", session_id=session_id, mode=mode, turn_index=turn_index, error=str(exc))
            self.send_json({"system_utterance": answer, "visual_observation": None, "end_signal": False})
            return

        answer, visual_observation = split_visual_observation(raw_answer)
        visible_visual_observation = visual_observation if client_image_attached else None
        append_session_event(
            session,
            "vllm_response",
            mode=mode,
            turn_index=turn_index,
            raw_answer=raw_answer,
            answer_without_visual=answer,
            visual_observation=visual_observation,
        )
        log_event(
            "vllm_response",
            session_id=session_id,
            mode=mode,
            turn_index=turn_index,
            raw_answer=raw_answer,
            answer_without_visual=answer,
            visual_observation=visual_observation,
        )
        save_session(session_id)
        review_error = None
        review_used = False
        end_signal = False
        try:
            reviewed = gpt_review_response(
                history=history,
                original_answer=answer,
                mode=mode,
                visual_observation=visible_visual_observation,
            )
            answer = str(reviewed.get("reply") or answer).strip()
            end_signal = bool(reviewed.get("end_signal", False))
            review_used = bool(reviewed.get("used", False))
            review_error = reviewed.get("error")
        except requests.RequestException as exc:
            review_error = f"GPT review request failed: {exc}"
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            review_error = f"GPT review parse failed: {exc}"

        append_session_event(
            session,
            "gpt_review",
            mode=mode,
            turn_index=turn_index,
            review_used=review_used,
            review_error=review_error,
            reviewed_answer=answer,
            end_signal=end_signal,
        )
        log_event(
            "gpt_review",
            session_id=session_id,
            mode=mode,
            turn_index=turn_index,
            review_used=review_used,
            review_error=review_error,
            reviewed_answer=answer,
            end_signal=end_signal,
        )
        save_session(session_id)

        if image_data_url:
            user_message["content"] = user_utterance
            user_message["image_attached"] = client_image_attached
            user_message["default_image_used"] = default_image_used
        assistant_message = {"role": "assistant", "content": answer, "ts": now_iso()}
        if visual_observation:
            assistant_message["visual_observation"] = visual_observation
            assistant_message["raw_content"] = raw_answer
        if review_used or review_error:
            assistant_message["review"] = {
                "used": review_used,
                "error": review_error,
                "original_content": raw_answer,
            }
        history.append(assistant_message)
        append_session_event(
            session,
            "assistant_message",
            mode=mode,
            turn_index=turn_index,
            answer=answer,
            visual_observation=visual_observation,
            end_signal=end_signal,
        )
        log_event(
            "final_visible_response",
            session_id=session_id,
            mode=mode,
            turn_index=turn_index,
            answer=answer,
            visual_observation=visible_visual_observation,
            end_signal=end_signal,
        )
        save_session(session_id)
        if end_signal:
            clear_session(session_id)
            log_event(
                "session_end",
                session_id=session_id,
                mode=mode,
                turn_index=turn_index,
                final_message=answer,
            )
        else:
            log_event(
                "chat_response",
                session_id=session_id,
                mode=mode,
                turn_index=turn_index,
                answer=answer,
                visual_observation=visible_visual_observation,
            )
        self.send_json(
            {
                "mode": mode,
                "system_utterance": answer,
                "visual_observation": visible_visual_observation,
                "end_signal": end_signal,
            }
        )


def main() -> None:
    port = int(os.environ.get("FRONTEND_SERVER_PORT", CONFIG.get("frontend_server_port", 8000)))
    host = os.environ.get("FRONTEND_SERVER_HOST", "0.0.0.0")
    server = ThreadingHTTPServer((host, port), MirrorHandler)
    print(f"Starting MIRROR frontend server on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
