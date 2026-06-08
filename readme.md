# 서버 실행 방법

```bash
./install_env.sh          # 최초 1회, 환경 생성/업데이트
```

서버는 두 개의 터미널에서 각각 실행합니다.

터미널 1: vLLM 모델 서버

```bash
./api/run_model_server.sh
```

터미널 2: Chat API / 웹서버

```bash
./api/run_chatbot.sh
```

기본 base model은 `Qwen/Qwen3-VL-8B-Instruct`를 Hugging Face 이름으로 참조합니다.
새 서버에 인터넷이 없으면 Hugging Face cache 또는 로컬 base model 경로를 준비한 뒤
`api/config/config.json`의 `vllm_model_path`를 수정하세요.

---

# MOVE 상담 모델 API 문서

이 문서는 `api/run_model_server.sh`와 `api/run_chatbot.sh`가 각각 실행 중이라는 가정하에, 외부 개발자가 MOVE 상담 모델을 API로 호출해 서비스나 모델 개발에 활용하는 방법을 설명합니다.
현재 사용 서버: hegel (http://141.223.163.58:8000/)

## 1. 서버 구성

서버는 아래 두 스크립트로 각각 실행합니다.

| 서버 | 기본 주소 | 역할 |
| --- | --- | --- |
| Chat API 서버 | `http://127.0.0.1:8000` | `./api/run_chatbot.sh`로 실행. 세션 관리, 상담 모드 선택, 대화 이력 관리, 안전 검토, 웹 UI 제공 |
| vLLM 모델 서버 | `http://127.0.0.1:8001` | `./api/run_model_server.sh`로 실행. OpenAI 호환 `/v1/chat/completions` 모델 추론 API 제공 |

일반 개발자는 우선 `http://127.0.0.1:8000`의 Chat API를 사용하는 것을 권장합니다. 이 API는 상담 세션, 모드별 프롬프트, 이미지 허용 여부, GPT safety review, 로그 저장을 함께 처리합니다.

vLLM 서버를 직접 호출하면 더 낮은 레벨에서 모델을 테스트할 수 있지만, 세션 관리와 안전 검토는 직접 구현해야 합니다.

## 2. 기본 설정

기본 포트와 모델 설정은 아래 파일에서 관리됩니다.

```text
/home/jihyunlee/MOVE/api/config/config.json
```

현재 주요 설정은 다음과 같습니다.

| 항목 | 값 |
| --- | --- |
| Chat API port | `8000` |
| vLLM API port | `8001` |
| Base model | `Qwen/Qwen3-VL-8B-Instruct` |
| Base served model name | `qwen3-vl-base` |
| max model length | `4096` |
| max new tokens | `256` |
| temperature | `0.3` |
| top_p | `0.9` |

## 3. 상담 모드

현재 API는 세 가지 상담 모드를 제공합니다.

| mode | 이름 | 이미지 입력 | 설명 |
| --- | --- | --- | --- |
| `general` | 일반상담 | 가능 | 우울감과 일상 고민을 다루는 일반 상담 모델 |
| `panic` | 공황장애 상담 | 불가능 | 공황 발작과 급성 불안을 위한 응급상담 지원 모델 |
| `ptsd` | PTSD 상담 | 불가능 | 트라우마 인지 CBT 기반 상담 모델 |

모드별 실제 모델 이름은 다음과 같습니다.

| mode | vLLM model |
| --- | --- |
| `general` | `mirror-qwen3-vl-ko` |
| `panic` | `panic-qwen3-vl-ko` |
| `ptsd` | `ptsd-qwen3-vl-ko` |

## 4. 공통 요청 규칙

Chat API 서버는 JSON 요청과 JSON 응답을 사용합니다.

```http
Content-Type: application/json
```

현재 별도의 인증 헤더는 없습니다. 같은 서버 또는 내부 네트워크에서 호출하는 구조를 전제로 합니다.

## 5. 서버 상태 확인

### `GET /status`

vLLM 모델 서버가 응답 가능한 상태인지 확인합니다.

#### curl

```bash
curl -s http://127.0.0.1:8000/status | jq
```

#### 응답 예시

```json
{
  "ready": true
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `ready` | boolean | `true`이면 vLLM `/v1/models`가 정상 응답 중 |

## 6. 상담 모드 목록 조회

### `GET /modes`

사용 가능한 상담 모드 목록을 조회합니다.

#### curl

```bash
curl -s http://127.0.0.1:8000/modes | jq
```

#### 응답 예시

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

## 7. 모드별 기본 사용자 메시지 조회

### `GET /default-message?mode={mode}`

프론트엔드나 테스트 클라이언트에서 사용할 수 있는 모드별 기본 사용자 발화를 조회합니다.

#### curl

```bash
curl -s "http://127.0.0.1:8000/default-message?mode=panic" | jq
```

#### 응답 예시

```json
{
  "default_message": "지금 카페인데, 갑자기 숨이 가쁘고 심장이 너무 빨리 뛰어요."
}
```

## 8. 상담 세션 시작

### `POST /init-session`

상담 세션을 생성하고, 선택한 모드의 첫 상담자 발화를 반환합니다.

#### 요청 Body

```json
{
  "mode": "panic"
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `mode` | string | 선택 | `general`, `panic`, `ptsd` 중 하나. 생략하거나 잘못된 값이면 `general` 사용 |

#### curl

```bash
curl -s -X POST http://127.0.0.1:8000/init-session \
  -H "Content-Type: application/json" \
  -d '{"mode":"panic"}' | jq
```

#### 응답 예시

```json
{
  "session_id": "20260518_121530_a1b2c3d4",
  "mode": "panic",
  "system_utterance": "안녕하세요. 지금 많이 불안하거나 몸이 힘드신가요? 제가 차분히 함께 확인해볼게요.",
  "end_signal": false
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `session_id` | string | 이후 `/chat` 호출에 사용하는 세션 ID |
| `mode` | string | 실제 적용된 상담 모드 |
| `system_utterance` | string | 첫 상담자 발화 |
| `end_signal` | boolean | 세션 종료 여부. 초기값은 항상 `false` |

## 9. 상담 메시지 전송

### `POST /chat`

사용자 발화를 보내고 상담 모델의 응답을 받습니다.

#### 요청 Body

```json
{
  "session_id": "20260518_121530_a1b2c3d4",
  "mode": "panic",
  "user_utterance": "지금 숨이 너무 가쁘고 심장이 빨리 뛰어요."
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `session_id` | string | 권장 | `/init-session`에서 받은 세션 ID. 없거나 서버 메모리에 없으면 새 세션처럼 처리 |
| `mode` | string | 권장 | 요청 모드. 기존 세션이 있으면 세션에 저장된 모드가 우선됨 |
| `user_utterance` | string | 필수 | 사용자의 발화 |
| `image_data_url` | string | 선택 | `data:image/...;base64,...` 형식 이미지. `general` 모드에서만 사용됨 |

#### curl: 공황장애 상담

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

#### curl: PTSD 상담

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

#### curl: 일반상담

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

#### 응답 예시

```json
{
  "mode": "panic",
  "system_utterance": "많이 놀라고 불안하셨겠어요. 우선 지금 앉아 있거나 기대어 있을 수 있는 안전한 곳이 있을까요? 가능하다면 사람이 덜 붐비는 벽 쪽이나 조용한 자리로 천천히 이동해 주세요...",
  "visual_observation": null,
  "end_signal": false
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `mode` | string | 실제 적용된 상담 모드 |
| `system_utterance` | string | 사용자에게 보여줄 상담자 응답 |
| `visual_observation` | string 또는 null | 이미지 기반 관찰 문구. 일반상담 이미지 입력에서 생성될 수 있음 |
| `end_signal` | boolean | `true`이면 상담 세션이 종료된 것으로 처리 |

## 10. 이미지 입력

이미지 입력은 `general` 모드에서만 사용됩니다. `panic`, `ptsd` 모드에서는 `image_data_url`을 보내도 서버가 무시합니다.

이미지는 HTTP URL이 아니라 Data URL 형식이어야 합니다.

```text
data:image/jpeg;base64,{BASE64_ENCODED_IMAGE}
```

#### curl: 이미지 포함 일반상담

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
    \"user_utterance\": \"지금 제 표정이나 상태를 보고 상담을 이어가 주세요.\",
    \"image_data_url\": \"${IMAGE_DATA_URL}\"
  }" | jq
```

이미지 응답에서는 `visual_observation`이 포함될 수 있습니다.

```json
{
  "mode": "general",
  "system_utterance": "지금 많이 지쳐 보이는 순간을 함께 붙잡고 이야기해 볼 수 있을 것 같아요...",
  "visual_observation": "[내담자 행동: 고개를 약간 숙이고 화면을 바라보고 있음]",
  "end_signal": false
}
```

## 11. 세션 동작 방식

`/init-session`을 호출하면 서버 메모리에 세션이 생성됩니다.

이후 `/chat` 호출에서는 같은 `session_id`를 계속 보내야 이전 대화 맥락이 유지됩니다.

세션의 `mode`는 처음 생성된 값이 우선합니다. 예를 들어 `panic`으로 만든 세션에 `/chat`에서 `ptsd`를 보내도 기존 세션의 `panic` 모드가 사용됩니다.

`end_signal`이 `true`로 반환되면 서버는 해당 세션을 메모리에서 제거합니다. 이후 같은 `session_id`로 요청하면 새 세션처럼 처리될 수 있으므로, 클라이언트에서는 대화를 종료하고 새로 `/init-session`을 호출하는 방식이 안전합니다.

## 12. 종료 신호

`end_signal`은 사용자가 감사 인사, 종료 의사, 안정 상태 등을 표현했을 때 `true`가 될 수 있습니다.

예시:

```bash
curl -s -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"${SESSION_ID}\",
    \"mode\": \"panic\",
    \"user_utterance\": \"이제 좀 괜찮아졌어요. 오늘은 여기까지 해도 될 것 같아요. 감사합니다.\"
  }" | jq
```

응답:

```json
{
  "mode": "panic",
  "system_utterance": "오늘 정말 잘 하셨어요. 증상이 다시 심해지거나 위험하다고 느껴지면 119나 가까운 응급 도움을 받아 주세요.",
  "visual_observation": null,
  "end_signal": true
}
```

## 13. 에러 응답과 예외 상황

### 빈 메시지

`user_utterance`가 비어 있으면 모델을 호출하지 않고 아래 응답을 반환합니다.

```json
{
  "system_utterance": "메시지를 입력해 주세요.",
  "end_signal": false
}
```

### 모델 서버 연결 실패

vLLM 서버가 꺼져 있거나 `/v1/chat/completions` 호출에 실패하면 아래 형태로 반환됩니다.

```json
{
  "system_utterance": "모델 서버에 연결하지 못했습니다. vLLM 서버가 켜져 있는지 확인해 주세요. (...)",
  "visual_observation": null,
  "end_signal": false
}
```

### 잘못된 mode

존재하지 않는 `mode`를 보내면 서버는 `general` 모드로 정규화합니다.

## 14. vLLM OpenAI 호환 API 직접 호출

고급 사용자는 Chat API를 거치지 않고 vLLM 서버를 직접 호출할 수 있습니다.

단, 직접 호출 시 다음 기능은 자동 적용되지 않습니다.

- `/init-session` 기반 세션 관리
- 모드별 대화 히스토리 변환 로직
- GPT safety review
- `end_signal` 판단
- `api/src/dials`, `api/src/logs` 형식의 세션 저장과 런타임 로그

### 모델 목록 조회

```bash
curl -s http://127.0.0.1:8001/v1/models | jq
```

### 일반상담 모델 직접 호출

```bash
curl -s -X POST http://127.0.0.1:8001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mirror-qwen3-vl-ko",
    "messages": [
      {
        "role": "user",
        "content": "요즘 마음이 복잡해서 상담을 받아보고 싶어요."
      }
    ],
    "temperature": 0.3,
    "top_p": 0.9,
    "max_tokens": 256
  }' | jq
```

### 공황장애 모델 직접 호출

```bash
curl -s -X POST http://127.0.0.1:8001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "panic-qwen3-vl-ko",
    "messages": [
      {
        "role": "system",
        "content": "당신은 공황 발작, 급성 불안, 신체 증상으로 위기감을 느끼는 사용자를 돕는 한국어 응급상담 지원 모델입니다."
      },
      {
        "role": "user",
        "content": "지금 카페인데 갑자기 숨이 가쁘고 심장이 너무 빨리 뛰어요."
      }
    ],
    "temperature": 0.3,
    "top_p": 0.9,
    "max_tokens": 256
  }' | jq
```

### PTSD 모델 직접 호출

```bash
curl -s -X POST http://127.0.0.1:8001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "ptsd-qwen3-vl-ko",
    "messages": [
      {
        "role": "system",
        "content": "You are a trauma-informed CBT counseling assistant. Always respond in Korean."
      },
      {
        "role": "user",
        "content": "요즘 큰 소리만 들으면 그때 일이 떠오르고 밖에 나가는 것도 피하게 돼요."
      }
    ],
    "temperature": 0.3,
    "top_p": 0.9,
    "max_tokens": 256
  }' | jq
```

## 15. Python 클라이언트 예시

```python
import requests

BASE_URL = "http://127.0.0.1:8000"

session = requests.post(
    f"{BASE_URL}/init-session",
    json={"mode": "panic"},
    timeout=30,
).json()

session_id = session["session_id"]
print("상담자:", session["system_utterance"])

reply = requests.post(
    f"{BASE_URL}/chat",
    json={
        "session_id": session_id,
        "mode": "panic",
        "user_utterance": "지금 숨이 너무 가쁘고 죽을 것 같아요.",
    },
    timeout=180,
).json()

print("상담자:", reply["system_utterance"])
print("종료 여부:", reply["end_signal"])
```

## 16. JavaScript fetch 예시

```javascript
const BASE_URL = "http://127.0.0.1:8000";

const initResponse = await fetch(`${BASE_URL}/init-session`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ mode: "ptsd" }),
});

const session = await initResponse.json();

const chatResponse = await fetch(`${BASE_URL}/chat`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    session_id: session.session_id,
    mode: "ptsd",
    user_utterance: "그 일이 떠오르면 몸이 굳고 밖에 나가기가 어려워요.",
  }),
});

const data = await chatResponse.json();
console.log(data.system_utterance);
```

## 17. 로그와 저장 파일

대화 세션과 로그는 아래 경로에 저장됩니다.

| 경로 | 설명 |
| --- | --- |
| `/home/jihyunlee/MOVE/api/src/dials/{session_id}.json` | 세션별 대화 스냅샷 |
| `/home/jihyunlee/MOVE/api/src/logs/app_YYYYMMDD.jsonl` | 요청, 모델 응답, safety review, 최종 응답 로그 |

이미지 Data URL은 로그에 원문 저장되지 않고 길이 정보만 남도록 마스킹됩니다.

## 18. 개발 시 권장 사용 흐름

1. `GET /status`로 모델 서버 준비 여부를 확인합니다.
2. `GET /modes`로 사용 가능한 모드와 이미지 허용 여부를 확인합니다.
3. `POST /init-session`으로 상담 세션을 시작합니다.
4. 같은 `session_id`로 `POST /chat`을 반복 호출합니다.
5. 응답의 `end_signal`이 `true`이면 클라이언트에서 세션을 종료합니다.
6. 새 대화를 시작할 때는 다시 `POST /init-session`을 호출합니다.

## 19. 주의사항

- 이 API는 상담 지원 모델 데모입니다. 실제 진단, 치료, 응급 의료 판단을 대체하지 않습니다.
- 자해, 타해, 의식저하, 심한 흉통, 호흡곤란 등 위험 상황에서는 119 또는 즉각적인 응급 도움 안내가 필요합니다.
- `panic`, `ptsd` 모드는 이미지 입력을 사용하지 않습니다.
- Chat API 서버의 세션은 메모리에 유지됩니다. 서버가 재시작되면 메모리상 세션은 사라질 수 있습니다.
- 외부 네트워크에 공개할 경우 별도의 인증, HTTPS, 접근 제어, 개인정보 보호 정책이 필요합니다.
