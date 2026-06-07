let currentMode = sessionStorage.getItem("mirror_mode");
let sessionId = currentMode ? sessionStorage.getItem(`mirror_session_id_${currentMode}`) : null;
let isWaiting = false;
let sessionGeneration = 0;
let modes = {};
let defaultMode = "general";

const modeScreen = document.getElementById("mode-screen");
const modeOptions = document.getElementById("mode-options");
const activeModeLabel = document.getElementById("active-mode-label");
const modeButton = document.getElementById("mode-button");
const chatBox = document.getElementById("chat-box");
const form = document.getElementById("chat-form");
const input = document.getElementById("user-input");
const sendButton = document.getElementById("send-button");
const resetButton = document.getElementById("reset-button");
const statusLabel = document.getElementById("server-status");
const cameraPanel = document.querySelector(".camera-panel");
const cameraStage = document.querySelector(".camera-stage");
const faceVideo = document.getElementById("face-video");
const faceOverlay = document.getElementById("face-overlay");
const faceCrop = document.getElementById("face-crop");
const faceStatus = document.getElementById("face-status");
const faceDebug = document.getElementById("face-debug");

const overlayContext = faceOverlay.getContext("2d");
const cropContext = faceCrop.getContext("2d");
let lastFaceDataUrl = null;
let faceLoopId = null;
let latestVisualObservation = null;
let isObservationPending = false;
let cameraStarted = false;
let cameraAvailable = false;

function currentModeConfig() {
  return modes[currentMode] || {};
}

function currentModeAllowsImage() {
  return currentModeConfig().allow_image !== false;
}

function resetComposerState(clearValue = false) {
  if (clearValue) {
    input.value = "";
  }
  input.placeholder = "메시지를 입력하세요";
  input.disabled = false;
  sendButton.disabled = false;
  isWaiting = false;
}

function appendMessage(role, message) {
  const row = document.createElement("div");
  row.className = `message ${role}`;
  row.textContent = message;
  chatBox.appendChild(row);
  chatBox.scrollTop = chatBox.scrollHeight;
  return row;
}

async function refreshStatus() {
  const response = await fetch("/status");
  const data = await response.json();
  statusLabel.textContent = data.ready ? "모델 서버 연결됨" : "모델 서버 대기 중";
  statusLabel.className = data.ready ? "ready" : "waiting";
}

function setFaceStatus(message, className = "") {
  faceStatus.textContent = message;
  faceStatus.className = className;
}

function setCameraReady(isReady) {
  cameraStage.classList.toggle("ready", isReady);
}

function setFaceDebug(message, className = "") {
  faceDebug.textContent = message;
  faceDebug.className = className;
}

function renderModeOptions() {
  modeOptions.innerHTML = "";
  Object.entries(modes).forEach(([mode, config]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mode-card";

    const label = document.createElement("strong");
    label.textContent = config.label || mode;
    const description = document.createElement("span");
    description.textContent = config.description || "";

    button.append(label, description);
    button.addEventListener("click", () => selectMode(mode));
    modeOptions.appendChild(button);
  });
}

function updateModeUi() {
  const config = currentModeConfig();
  activeModeLabel.textContent = config.label || "상담 모드 미선택";
  if (currentMode) {
    modeScreen.classList.add("hidden");
  } else {
    modeScreen.classList.remove("hidden");
  }

  if (!currentMode) {
    cameraPanel.classList.add("hidden");
  } else if (currentModeAllowsImage()) {
    cameraPanel.classList.remove("hidden");
    if (!cameraStarted) {
      initFaceCamera();
    }
  } else {
    cameraPanel.classList.add("hidden");
    setCameraReady(false);
    lastFaceDataUrl = null;
    latestVisualObservation = null;
  }
}

async function selectMode(mode) {
  sessionGeneration += 1;
  resetComposerState(true);
  currentMode = mode;
  sessionStorage.setItem("mirror_mode", currentMode);
  sessionId = sessionStorage.getItem(`mirror_session_id_${currentMode}`);
  chatBox.innerHTML = "";
  latestVisualObservation = null;
  isObservationPending = false;
  setFaceDebug("모델 생성 행동 묘사 대기 중", "waiting");
  updateModeUi();
  await initSession(false);
}

function showModeScreen() {
  sessionGeneration += 1;
  resetComposerState(true);
  currentMode = null;
  sessionId = null;
  sessionStorage.removeItem("mirror_mode");
  chatBox.innerHTML = "";
  input.value = "";
  modeScreen.classList.remove("hidden");
  updateModeUi();
}

function drawFaceCrop(box) {
  const scaleX = faceVideo.videoWidth / faceVideo.clientWidth;
  const scaleY = faceVideo.videoHeight / faceVideo.clientHeight;
  const margin = 0.22;
  const sourceX = Math.max(0, (box.x - box.width * margin) * scaleX);
  const sourceY = Math.max(0, (box.y - box.height * margin) * scaleY);
  const sourceW = Math.min(faceVideo.videoWidth - sourceX, box.width * (1 + margin * 2) * scaleX);
  const sourceH = Math.min(faceVideo.videoHeight - sourceY, box.height * (1 + margin * 2) * scaleY);

  cropContext.clearRect(0, 0, faceCrop.width, faceCrop.height);
  cropContext.drawImage(faceVideo, sourceX, sourceY, sourceW, sourceH, 0, 0, faceCrop.width, faceCrop.height);
  lastFaceDataUrl = faceCrop.toDataURL("image/jpeg", 0.88);
}

function captureCameraFrame() {
  if (!cameraAvailable || faceVideo.readyState < 2 || !faceVideo.videoWidth || !faceVideo.videoHeight) {
    return null;
  }
  faceCrop.width = 224;
  faceCrop.height = 224;
  const videoRatio = faceVideo.videoWidth / faceVideo.videoHeight;
  const cropRatio = faceCrop.width / faceCrop.height;
  let sourceW = faceVideo.videoWidth;
  let sourceH = faceVideo.videoHeight;
  let sourceX = 0;
  let sourceY = 0;
  if (videoRatio > cropRatio) {
    sourceW = faceVideo.videoHeight * cropRatio;
    sourceX = (faceVideo.videoWidth - sourceW) / 2;
  } else {
    sourceH = faceVideo.videoWidth / cropRatio;
    sourceY = (faceVideo.videoHeight - sourceH) / 2;
  }
  cropContext.drawImage(faceVideo, sourceX, sourceY, sourceW, sourceH, 0, 0, faceCrop.width, faceCrop.height);
  return faceCrop.toDataURL("image/jpeg", 0.88);
}

async function detectFaceFrame() {
  if (faceVideo.readyState >= 2 && window.faceapi && currentModeAllowsImage()) {
    const displaySize = {
      width: faceVideo.clientWidth,
      height: faceVideo.clientHeight,
    };
    faceOverlay.width = displaySize.width;
    faceOverlay.height = displaySize.height;
    overlayContext.clearRect(0, 0, faceOverlay.width, faceOverlay.height);

    try {
      const detection = await faceapi.detectSingleFace(
        faceVideo,
        new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.45 }),
      );
      if (detection) {
        const resized = faceapi.resizeResults(detection, displaySize);
        const box = resized.box;
        overlayContext.strokeStyle = "#2bb673";
        overlayContext.lineWidth = 2;
        overlayContext.strokeRect(box.x, box.y, box.width, box.height);
        drawFaceCrop(box);
        setFaceStatus("얼굴 인식됨", "ready");
        if (!latestVisualObservation && !isObservationPending) {
          setFaceDebug("모델 생성 행동 묘사 대기 중", "waiting");
        }
      } else {
        lastFaceDataUrl = captureCameraFrame();
        setFaceStatus("얼굴을 찾는 중", "waiting");
        if (!latestVisualObservation && !isObservationPending) {
          setFaceDebug("모델 생성 행동 묘사 대기 중", "waiting");
        }
      }
    } catch (error) {
      setFaceStatus("얼굴 인식 오류", "waiting");
      console.error(error);
    }
  }
  faceLoopId = requestAnimationFrame(detectFaceFrame);
}

async function initFaceCamera() {
  if (cameraStarted) return;
  cameraStarted = true;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.faceapi) {
    setFaceStatus("카메라를 사용할 수 없음", "waiting");
    return;
  }
  try {
    await faceapi.nets.tinyFaceDetector.loadFromUri("/cam_related/models");
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: "user",
        width: { ideal: 640 },
        height: { ideal: 480 },
      },
    });
    faceVideo.srcObject = stream;
    await new Promise((resolve) => {
      faceVideo.onloadedmetadata = resolve;
    });
    await faceVideo.play();
    cameraAvailable = true;
    setCameraReady(true);
    setFaceStatus("얼굴을 찾는 중", "waiting");
    if (!faceLoopId) {
      detectFaceFrame();
    }
  } catch (error) {
    cameraAvailable = false;
    setCameraReady(false);
    if (!window.isSecureContext) {
      setFaceStatus("HTTPS 또는 localhost에서만 카메라 사용 가능", "waiting");
    } else if (error && error.name === "NotAllowedError") {
      setFaceStatus("카메라 권한이 거부됨", "waiting");
    } else if (error && error.name === "NotFoundError") {
      setFaceStatus("카메라 장치를 찾을 수 없음", "waiting");
    } else {
      setFaceStatus("카메라 권한 또는 모델 로드 실패", "waiting");
    }
    console.error(error);
  }
}

async function initSession(force = false) {
  if (!currentMode) {
    showModeScreen();
    return;
  }

  if (force) {
    sessionGeneration += 1;
    resetComposerState(true);
    sessionStorage.removeItem(`mirror_session_id_${currentMode}`);
    sessionId = null;
    chatBox.innerHTML = "";
    latestVisualObservation = null;
    isObservationPending = false;
    setFaceDebug("모델 생성 행동 묘사 대기 중", "waiting");
  }
  const initGeneration = sessionGeneration;
  const initMode = currentMode;
  if (!sessionId) {
    const response = await fetch("/init-session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: initMode }),
    });
    const data = await response.json();
    if (initGeneration !== sessionGeneration || initMode !== currentMode) return;
    sessionId = data.session_id;
    sessionStorage.setItem(`mirror_session_id_${initMode}`, sessionId);
    appendMessage("assistant", data.system_utterance);
  }

  const defaultResponse = await fetch(`/default-message?mode=${encodeURIComponent(initMode)}`);
  const defaultData = await defaultResponse.json();
  if (initGeneration !== sessionGeneration || initMode !== currentMode) return;
  input.value = defaultData.default_message || "";
  input.placeholder = "메시지를 입력하세요";
  input.disabled = false;
  sendButton.disabled = false;
  input.focus();
}

async function startNewSession() {
  if (!currentMode) {
    currentMode = modes[defaultMode] ? defaultMode : Object.keys(modes)[0];
    if (!currentMode) {
      showModeScreen();
      return;
    }
    sessionStorage.setItem("mirror_mode", currentMode);
    updateModeUi();
  }
  await initSession(true);
}

async function sendMessage() {
  const message = input.value.trim();
  if (!message || isWaiting || !currentMode) return;

  const requestGeneration = sessionGeneration;
  isWaiting = true;
  input.value = "";
  input.disabled = true;
  sendButton.disabled = true;
  appendMessage("user", message);
  const pending = appendMessage("assistant", "답변 생성 중...");
  const imageDataUrl = currentModeAllowsImage() ? (lastFaceDataUrl || captureCameraFrame()) : null;
  latestVisualObservation = null;
  isObservationPending = Boolean(imageDataUrl);
  if (imageDataUrl) {
    setFaceDebug("모델 생성 행동 묘사 생성 중", "waiting");
  } else {
    setFaceDebug(currentModeAllowsImage() ? "카메라 미사용" : "텍스트 전용 상담 모드", "waiting");
  }

  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: currentMode,
        session_id: sessionId,
        user_utterance: message,
        image_data_url: imageDataUrl,
      }),
    });
    const data = await response.json();
    if (requestGeneration !== sessionGeneration) return;
    pending.textContent = data.system_utterance;
    if (imageDataUrl && data.visual_observation) {
      latestVisualObservation = data.visual_observation;
      setFaceDebug(data.visual_observation, "ready");
    } else {
      latestVisualObservation = null;
      setFaceDebug(currentModeAllowsImage() ? "카메라 미사용" : "텍스트 전용 상담 모드", "waiting");
    }
    if (data.end_signal) {
      sessionStorage.removeItem(`mirror_session_id_${currentMode}`);
      sessionId = null;
      input.placeholder = "상담이 종료되었습니다. 새 대화를 시작하려면 새 대화를 눌러 주세요.";
      input.disabled = true;
      sendButton.disabled = true;
      return;
    }
  } catch (error) {
    if (requestGeneration !== sessionGeneration) return;
    pending.textContent = "요청 중 오류가 발생했습니다.";
    latestVisualObservation = null;
    setFaceDebug("모델 생성 행동 묘사 생성 실패", "waiting");
  } finally {
    if (requestGeneration !== sessionGeneration) return;
    isObservationPending = false;
    if (sessionId) {
      input.disabled = false;
      sendButton.disabled = false;
      input.focus();
    }
    isWaiting = false;
  }
}

async function loadModes() {
  try {
    const response = await fetch("/modes");
    const data = await response.json();
    defaultMode = data.default_mode || defaultMode;
    modes = data.modes || {};
    if (!currentMode || !modes[currentMode]) {
      currentMode = null;
      sessionId = null;
      sessionStorage.removeItem("mirror_mode");
    }
    renderModeOptions();
    updateModeUi();
    if (currentMode) {
      await initSession(false);
    }
  } catch (error) {
    input.placeholder = "서버 연결을 확인해 주세요.";
    statusLabel.textContent = "프론트 서버 연결 오류";
    statusLabel.className = "waiting";
    console.error(error);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage();
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});

resetButton.addEventListener("click", startNewSession);
modeButton.addEventListener("click", showModeScreen);

resetComposerState(false);
loadModes();
refreshStatus();
setInterval(refreshStatus, 5000);
