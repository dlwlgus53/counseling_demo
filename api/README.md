# MOVE Counseling Chatbot API

이 문서는 `../api/run_model_server.sh`와 `../api/run_chatbot.sh`가 각각 실행 중이라는 가정하에, 상담 챗봇 API를 기능별로 어떻게 호출하는지 설명합니다.

기본 주소:

```text
Chat API: http://127.0.0.1:8000
Model API: http://127.0.0.1:8001
```

일반 개발자는 `Chat API`를 사용하면 됩니다. `Model API`는 vLLM의 OpenAI 호환 API를 직접 호출하고 싶을 때만 사용합니다.

## 1. 서버가 준비됐는지 확인하기

모델 서버가 정상적으로 떠 있는지 확인합니다.

```bash
curl -s http://127.0.0.1:8000/status | jq
```

응답 예시:

```json
{
  "ready": true
}
```

`ready`가 `true`이면 `/chat` 요청을 보낼 수 있습니다.

## 2. 사용 가능한 상담 모드 확인하기

상담 모드 목록과 이미지 입력 가능 여부를 확인합니다.

```bash
curl -s http://127.0.0.1:8000/modes | jq
```

응답 예시:

```json
{
  "default_mode": "general",
  "modes": {
    "general": {
      "label": "일반상담",
      "description": "우울감과 일상 고민을 다루는 일반 상담 모델",
      "allow_image": true
    },
    "panic": {
      "label": "공황장애 상담",
      "description": "공황 발작과 급성 불안을 위한 응급상담 지원 모델",
      "allow_image": false
    },
    "ptsd": {
      "label": "PTSD 상담",
      "description": "트라우마 인지 CBT 기반으로 회피, 두려움, 대안적 사고를 다루는 상담 모델",
      "allow_image": false
    }
  }
}
```

현재 지원 모드:

| mode | 기능 | 이미지 |
| --- | --- | --- |
| `general` | 일반 상담 | 가능 |
| `panic` | 공황장애/급성 불안 상담 | 불가능 |
| `ptsd` | PTSD/트라우마 CBT 상담 | 불가능 |

## 3. 상담 세션 시작하기

대화는 먼저 세션을 생성한 뒤 진행합니다.

### 일반상담 세션 생성

```bash
curl -s -X POST http://127.0.0.1:8000/init-session \
  -H "Content-Type: application/json" \
  -d '{"mode":"general"}' | jq
```

### 공황장애 상담 세션 생성

```bash
curl -s -X POST http://127.0.0.1:8000/init-session \
  -H "Content-Type: application/json" \
  -d '{"mode":"panic"}' | jq
```

### PTSD 상담 세션 생성

```bash
curl -s -X POST http://127.0.0.1:8000/init-session \
  -H "Content-Type: application/json" \
  -d '{"mode":"ptsd"}' | jq
```

응답 예시:

```json
{
  "session_id": "20260518_121530_a1b2c3d4",
  "mode": "panic",
  "system_utterance": "안녕하세요. 지금 많이 불안하거나 몸이 힘드신가요? 제가 차분히 함께 확인해볼게요.",
  "end_signal": false
}
```

여기서 받은 `session_id`를 이후 `/chat` 요청에 계속 넣어야 대화 맥락이 유지됩니다.

## 4. 공황장애 상담 메시지 보내기

급성 불안, 공황 발작, 호흡곤란, 심박 증가 등을 말하는 사용자를 상담하는 기능입니다.

```bash
SESSION_ID=$(
  curl -s -X POST http://127.0.0.1:8000/init-session \
    -H "Content-Type: application/json" \
    -d '{"mode":"panic"}' | jq -r '.session_id'
)

curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"panic\",
    \"user_utterance\": \"지금 카페인데 갑자기 숨이 가쁘고 심장이 너무 빨리 뛰어요.\"
  }" | jq
```

응답 예시:

```json
{
  "mode": "panic",
  "system_utterance": "많이 놀라고 불안하셨겠어요. 우선 지금 앉아 있거나 기대어 있을 수 있는 안전한 곳이 있을까요?...",
  "visual_observation": null,
  "end_signal": false
}
```

## 5. PTSD 상담 메시지 보내기

트라우마 기억, 회피, 과각성, 두려움, 대안적 사고를 다루는 CBT 기반 상담 기능입니다.

```bash
SESSION_ID=$(
  curl -s -X POST http://127.0.0.1:8000/init-session \
    -H "Content-Type: application/json" \
    -d '{"mode":"ptsd"}' | jq -r '.session_id'
)

curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"ptsd\",
    \"user_utterance\": \"요즘 큰 소리만 들으면 그때 일이 떠오르고 밖에 나가는 것도 피하게 돼요.\"
  }" | jq
```

## 6. 일반상담 메시지 보내기

일상 고민, 우울감, 정서적 어려움에 대한 일반 상담 기능입니다.

```bash
SESSION_ID=$(
  curl -s -X POST http://127.0.0.1:8000/init-session \
    -H "Content-Type: application/json" \
    -d '{"mode":"general"}' | jq -r '.session_id'
)

curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"general\",
    \"user_utterance\": \"요즘 마음이 복잡해서 상담을 받아보고 싶어요.\"
  }" | jq
```

## 7. 이미지와 함께 일반상담 요청하기

`general` 모드에서는 이미지 Data URL을 함께 보낼 수 있습니다. `panic`, `ptsd` 모드는 이미지를 사용하지 않습니다.

```bash
SESSION_ID=$(
  curl -s -X POST http://127.0.0.1:8000/init-session \
    -H "Content-Type: application/json" \
    -d '{"mode":"general"}' | jq -r '.session_id'
)

IMAGE_DATA_URL="data:image/jpeg;base64,$(base64 -w 0 ./sample.jpg)"

curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"general\",
    \"user_utterance\": \"제 표정이나 자세를 보고 상담을 이어가 주세요.\",
    \"image_data_url\": \"${IMAGE_DATA_URL}\"
  }" | jq
```

응답에 `visual_observation`이 포함될 수 있습니다.

```json
{
  "mode": "general",
  "system_utterance": "지금 많이 지쳐 보이는 순간을 함께 살펴볼 수 있을 것 같아요...",
  "visual_observation": "[내담자 행동: 고개를 약간 숙이고 화면을 바라보고 있음]",
  "end_signal": false
}
```

## 8. 대화 이어가기

같은 `session_id`로 `/chat`을 반복 호출하면 이전 대화 맥락이 유지됩니다.

```bash
curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"panic\",
    \"user_utterance\": \"조금 나아졌는데 아직 가슴이 답답해요.\"
  }" | jq
```

세션의 모드는 처음 생성된 모드가 우선합니다. 예를 들어 `panic`으로 만든 세션에 `mode: "ptsd"`를 보내도 기존 세션의 `panic` 모드가 사용됩니다.

## 9. 상담 종료 요청하기

사용자가 대화를 마무리하려는 발화를 보내면 `end_signal`이 `true`가 될 수 있습니다.

```bash
curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"panic\",
    \"user_utterance\": \"이제 좀 괜찮아졌어요. 오늘은 여기까지 해도 될 것 같아요. 감사합니다.\"
  }" | jq
```

응답 예시:

```json
{
  "mode": "panic",
  "system_utterance": "오늘 정말 잘 하셨어요. 증상이 다시 심해지거나 위험하다고 느껴지면 언제든 주변 도움이나 응급 도움을 받아 주세요.",
  "visual_observation": null,
  "end_signal": true
}
```

`end_signal`이 `true`이면 클라이언트는 해당 상담을 종료하고, 새 상담을 시작할 때 `/init-session`을 다시 호출하는 것이 좋습니다.

## 10. 모드별 기본 예시 문장 가져오기

테스트 UI나 데모에서 사용할 기본 사용자 문장을 가져옵니다.

```bash
curl -s "http://127.0.0.1:8000/default-message?mode=panic" | jq
```

응답 예시:

```json
{
  "default_message": "지금 카페인데, 갑자기 숨이 가쁘고 심장이 너무 빨리 뛰어요."
}
```

## 11. 요청/응답 필드 정리

### `POST /init-session`

요청:

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `mode` | string | 선택 | `general`, `panic`, `ptsd` |

응답:

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `session_id` | string | 세션 ID |
| `mode` | string | 적용된 상담 모드 |
| `system_utterance` | string | 첫 상담자 발화 |
| `end_signal` | boolean | 종료 여부 |

### `POST /chat`

요청:

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `session_id` | string | 권장 | 대화 맥락 유지를 위한 세션 ID |
| `mode` | string | 권장 | 상담 모드 |
| `user_utterance` | string | 필수 | 사용자 발화 |
| `image_data_url` | string | 선택 | `general` 모드에서 사용할 이미지 Data URL |

응답:

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `mode` | string | 적용된 상담 모드 |
| `system_utterance` | string | 사용자에게 보여줄 상담자 응답 |
| `visual_observation` | string 또는 null | 이미지 관찰 결과 |
| `end_signal` | boolean | 상담 종료 여부 |

## 12. 에러 상황 확인하기

### 빈 메시지

```bash
curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"panic\",
    \"user_utterance\": \"\"
  }" | jq
```

응답:

```json
{
  "system_utterance": "메시지를 입력해 주세요.",
  "end_signal": false
}
```

### 모델 서버 연결 실패

vLLM 서버가 꺼져 있으면 다음 형태의 응답이 반환됩니다.

```json
{
  "system_utterance": "모델 서버에 연결하지 못했습니다. vLLM 서버가 켜져 있는지 확인해 주세요. (...)",
  "visual_observation": null,
  "end_signal": false
}
```

## 13. vLLM 모델 API 직접 호출하기

Chat API를 거치지 않고 모델 서버에 직접 요청할 수도 있습니다.

모델 목록:

```bash
curl -s http://127.0.0.1:8001/v1/models | jq
```

공황장애 모델 직접 호출:

```bash
curl -s -X POST http://127.0.0.1:8001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "panic-qwen3-vl-ko",
    "messages": [
      {
        "role": "user",
        "content": "지금 숨이 너무 가쁘고 심장이 빨리 뛰어요."
      }
    ],
    "temperature": 0.3,
    "top_p": 0.9,
    "max_tokens": 256
  }' | jq
```

직접 호출 시 세션 관리, 모드별 프롬프트 구성, GPT safety review, `end_signal` 처리는 자동으로 적용되지 않습니다. 서비스 개발에는 보통 `http://127.0.0.1:8000/chat` 사용을 권장합니다.

## 14. Python 예시

```python
import requests

BASE_URL = "http://127.0.0.1:8000"

session = requests.post(
    f"{BASE_URL}/init-session",
    json={"mode": "panic"},
    timeout=30,
).json()

reply = requests.post(
    f"{BASE_URL}/chat",
    json={
        "session_id": session["session_id"],
        "mode": "panic",
        "user_utterance": "지금 숨이 너무 가쁘고 죽을 것 같아요.",
    },
    timeout=180,
).json()

print(reply["system_utterance"])
print(reply["end_signal"])
```

## 15. JavaScript 예시

```javascript
const baseUrl = "http://127.0.0.1:8000";

const sessionRes = await fetch(`${baseUrl}/init-session`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ mode: "panic" }),
});

const session = await sessionRes.json();

const chatRes = await fetch(`${baseUrl}/chat`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    session_id: session.session_id,
    mode: "panic",
    user_utterance: "심장이 너무 빨리 뛰고 불안해요.",
  }),
});

const data = await chatRes.json();
console.log(data.system_utterance);
```

## 16. 로그

대화와 런타임 로그는 아래에 저장됩니다.

```text
api/src/dials/{session_id}.json
api/src/logs/app_YYYYMMDD.jsonl
```

이미지 Data URL은 로그에 원문으로 저장되지 않고 마스킹됩니다.

## 17. 주의사항

- 이 API는 상담 지원 모델 데모이며 실제 진단, 치료, 응급 의료 판단을 대체하지 않습니다.
- 자해, 타해, 의식저하, 심한 흉통, 심한 호흡곤란 등 위험 상황에서는 119 또는 가까운 응급실 등 실제 도움을 안내해야 합니다.
- 외부 네트워크에 공개할 경우 인증, HTTPS, 접근 제어, 개인정보 보호 처리가 필요합니다.
