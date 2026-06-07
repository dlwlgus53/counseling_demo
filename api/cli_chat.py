#!/usr/bin/env python3
"""Terminal chat client for the MIRROR counseling API."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import requests


DEFAULT_BASE_URL = "http://127.0.0.1:8000"
END_UTTERANCE = "오늘은 여기까지 이야기해도 될 것 같아요. 감사합니다."


def request_json(method: str, url: str, **kwargs: Any) -> dict[str, Any]:
    try:
        response = requests.request(method, url, timeout=kwargs.pop("timeout", 180), **kwargs)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise SystemExit(f"API 요청 실패: {exc}") from exc

    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise SystemExit(f"API 응답이 JSON이 아닙니다: {response.text[:500]}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"API 응답 형식이 예상과 다릅니다: {data!r}")
    return data


def get_modes(base_url: str) -> dict[str, dict[str, Any]]:
    data = request_json("GET", f"{base_url}/modes", timeout=10)
    modes = data.get("modes")
    if not isinstance(modes, dict) or not modes:
        raise SystemExit("상담 모드 목록을 가져오지 못했습니다.")
    return modes


def choose_mode(modes: dict[str, dict[str, Any]], requested_mode: str | None) -> str:
    if requested_mode:
        if requested_mode not in modes:
            available = ", ".join(sorted(modes))
            raise SystemExit(f"알 수 없는 모드입니다: {requested_mode}. 사용 가능: {available}")
        return requested_mode

    print("상담 모드를 선택하세요.")
    mode_keys = list(modes)
    for index, mode_key in enumerate(mode_keys, start=1):
        mode = modes[mode_key]
        label = mode.get("label", mode_key)
        description = mode.get("description", "")
        print(f"  {index}. {label} ({mode_key})")
        if description:
            print(f"     {description}")

    while True:
        raw = input("번호 또는 모드 이름 입력: ").strip()
        if not raw:
            continue
        if raw in modes:
            return raw
        if raw.isdigit():
            index = int(raw)
            if 1 <= index <= len(mode_keys):
                return mode_keys[index - 1]
        print("다시 입력해 주세요.")


def init_session(base_url: str, mode: str) -> tuple[str, str]:
    data = request_json(
        "POST",
        f"{base_url}/init-session",
        json={"mode": mode},
        timeout=30,
    )
    session_id = str(data.get("session_id") or "")
    if not session_id:
        raise SystemExit(f"세션 생성 응답에 session_id가 없습니다: {data}")
    first_message = str(data.get("system_utterance") or "").strip()
    return session_id, first_message


def send_chat(base_url: str, session_id: str, mode: str, utterance: str) -> dict[str, Any]:
    return request_json(
        "POST",
        f"{base_url}/chat",
        json={
            "session_id": session_id,
            "mode": mode,
            "user_utterance": utterance,
        },
        timeout=180,
    )


def print_reply(data: dict[str, Any]) -> None:
    reply = str(data.get("system_utterance") or "").strip()
    visual_observation = data.get("visual_observation")
    if visual_observation:
        print(f"\n[관찰] {visual_observation}")
    print(f"\n상담자: {reply}\n")


def chat_loop(base_url: str, mode: str, first_user_message: str | None = None) -> None:
    session_id, first_message = init_session(base_url, mode)
    print(f"\n세션: {session_id}")
    if first_message:
        print(f"상담자: {first_message}\n")

    print("명령어: /end 마무리 발화 전송, /quit 즉시 종료, /help 도움말\n")

    if first_user_message:
        data = send_chat(base_url, session_id, mode, first_user_message)
        print_reply(data)
        return

    while True:
        try:
            utterance = input("내담자: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            return

        if not utterance:
            continue
        if utterance == "/help":
            print("명령어: /end 마무리 발화 전송, /quit 즉시 종료, /help 도움말")
            continue
        if utterance == "/quit":
            print("종료합니다.")
            return
        force_end = utterance == "/end"
        if force_end:
            utterance = END_UTTERANCE

        data = send_chat(base_url, session_id, mode, utterance)
        print_reply(data)

        if force_end or data.get("end_signal"):
            print("상담 세션이 종료되었습니다.")
            return


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MIRROR API terminal chat client")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API server URL. Default: {DEFAULT_BASE_URL}")
    parser.add_argument("--mode", help="Mode key, e.g. general, panic, ptsd")
    parser.add_argument("--message", help="Send one user message and exit")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    base_url = str(args.base_url).rstrip("/")
    modes = get_modes(base_url)
    mode = choose_mode(modes, args.mode)
    try:
        chat_loop(base_url, mode, args.message)
    except KeyboardInterrupt:
        print("\n종료합니다.")
        sys.exit(130)


if __name__ == "__main__":
    main()
