class Camera {
    constructor() {
        this.video = document.getElementById('video');
        this.canvas = document.getElementById('imageHolder');
        this.ctx = this.canvas.getContext('2d');

        this.face_canvas = document.getElementById('imageHolder2');
        this.face_ctx = this.face_canvas.getContext('2d');
    }

    static async setupCamera() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            alert('Browser API navigator.mediaDevices.getUserMedia not available');
            throw new Error(
                'Browser API navigator.mediaDevices.getUserMedia not available');
        }
        const $size = { width: 1080, height: 720 };
        const videoConfig = {
            'audio': false,
            'video': {
                facingMode: 'user',
                // Only setting the video to a specified size for large screen, on
                // mobile devices accept the default size.
                width: $size.width,
                height: $size.height,
            }
        };
        const stream = await navigator.mediaDevices.getUserMedia(videoConfig);
        const camera = new Camera();
        camera.video.srcObject = stream;

        await new Promise((resolve) => {
            camera.video.onloadedmetadata = () => {
                resolve();
            };
        });
        camera.video.play();
        return camera;
    }
    drawCtx() {
        this.ctx.drawImage(
            this.video, 0, 0, this.video.videoWidth, this.video.videoHeight);
    }
    clearCtx() {
        this.ctx.clearRect(0, 0, this.video.videoWidth, this.video.videoHeight);
    }
    drawResult(box, box_score) {
        if (box == null) {
            return
        }
        const font = "20px sans-serif";
        this.ctx.font = font;
        this.ctx.textBaseline = "top";
        let [x, y, w, h] = box;

        // Draw the bounding box.
        this.ctx.strokeStyle = "#f3f3f3";
        this.ctx.lineWidth = 2;
        this.ctx.strokeRect(x, y, w, h);

    }
}
function checkCanvas(ctx, canvas) {
    var imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    var pixels = imageData.data;

    let hasContent = false;
    for (let i = 0; i < pixels.length; i += 4) {
        if (pixels[i + 3] !== 0) {
            hasContent = true;
            break;
        }
    }
    return hasContent;
}

let camera;
let recordedChunks = [];
let downloadLink = document.getElementById('downloadLink');

let startInferenceTime, numInferences = 0;
let inferenceTimeSum = 0, lastPanelUpdate = 0;
let rafId;
// console.log("detect")

async function renderResult() {
    if (camera.video.readyState < 2) {
        await new Promise((resolve) => {
            camera.video.onloadeddata = () => {
                resolve(video);
            };
        });
    }

    let detections = null;
    let resizedDetections = null;
    let score = 0, box = null;
    const displaySize = { width: video.width, height: video.height }

    try {
        // console.log("try 시작")
        detections = await faceapi
            .detectAllFaces(video, new faceapi.TinyFaceDetectorOptions());
        resizedDetections = faceapi.resizeResults(detections, displaySize);

        if (resizedDetections.length > 0) {
            // console.log("cam")
            score = resizedDetections[0]['_score']
            var x = parseInt(resizedDetections[0]['box']['_x'])
            var y = parseInt(resizedDetections[0]['box']['_y'])
            var w = parseInt(resizedDetections[0]['box']['_width'])
            var h = parseInt(resizedDetections[0]['box']['_height'])

            box = [x, y, w, h]

            if (micStatusText.innerText == "mic button pressed" && !checkCanvas(camera.face_ctx, camera.face_canvas)) {
                console.log("이미지 확인 js")
                var image = camera.ctx.getImageData(x, y, w, h);
                console.log(image)
                createImageBitmap(image).then(bitmap => {
                    camera.face_ctx.clearRect(0, 0, camera.face_canvas.width, camera.face_canvas.height);
                    camera.face_ctx.drawImage(bitmap, 0, 0, camera.face_canvas.width, camera.face_canvas.height);
                });
            }
        }
    } catch (error) {
        console.error(error);
    }
    camera.drawCtx();
    camera.drawResult(box, score);
}

async function renderPrediction() {
    await renderResult();
    rafId = requestAnimationFrame(renderPrediction);
};

// async function app() {
//     camera = await Camera.setupCamera();

//     let stream = camera.video.srcObject;
//     // mediaRecorder = new MediaRecorder(stream);
//     // mediaRecorder.ondataavailable = (event) => {
//     //     if (event.data.size > 0) {
//     //         recordedChunks.push(event.data);
//     //     }
//     // };
//     // mediaRecorder.onstop = () => {
//     //     const blob = new Blob(recordedChunks, {
//     //         type: 'video/webm'
//     //     });
//     //     recordedChunks = [];

//     //     const reader = new FileReader();
//     //     reader.onloadend = function () {
//     //         videoBlobInput.value = reader.result.split(',')[1];
//     //         submitRecordingButton.disabled = false;
//     //     };
//     //     reader.readAsDataURL(blob);
//     // };

//     renderPrediction();
// };
let videoRecorder;
let recordedVideoChunks = [];

async function app() {
  camera = await Camera.setupCamera();
  const stream = camera.video.srcObject;

  // 🎥 비디오용 MediaRecorder
  videoRecorder = new MediaRecorder(stream);

  videoRecorder.ondataavailable = (event) => {
    if (event.data.size > 0) {
      recordedVideoChunks.push(event.data);
    }
  };

  videoRecorder.onstop = () => {
    const blob = new Blob(recordedVideoChunks, { type: "video/webm" });
    recordedVideoChunks = [];

    const reader = new FileReader();
    reader.onloadend = function () {
      videoBlobInput.value = reader.result.split(",")[1];
      submitRecordingButton.disabled = false;
    };
    reader.readAsDataURL(blob);
  };

  renderPrediction(); // 기존 처리 함수
}

Promise.all([
    faceapi.nets.tinyFaceDetector.loadFromUri('../../assets/models'),
]).then(app)