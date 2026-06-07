# MOVE runtime bundle

이 폴더만 새 서버로 옮긴 뒤 실행합니다.

```bash
./install_env.sh          # 최초 1회, 환경 생성/업데이트
./start_all.sh            # vLLM + 웹서버 함께 실행
```

따로 실행하려면:

```bash
./api/run_model_server.sh
./api/run_chatbot.sh
```

기본 base model은 `Qwen/Qwen3-VL-8B-Instruct`를 Hugging Face 이름으로 참조합니다.
새 서버에 인터넷이 없으면 Hugging Face cache 또는 로컬 base model 경로를 준비한 뒤
`api/config/config.json`의 `vllm_model_path`를 수정하세요.
