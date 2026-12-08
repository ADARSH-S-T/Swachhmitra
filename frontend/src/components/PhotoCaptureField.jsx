import { useEffect, useRef, useState } from "react";

const MAX_FILE_MB = 10;
const ALLOWED_MIME_TYPES = ["image/jpeg", "image/jpg", "image/png", "image/webp"];

function isLikelyMobileDevice() {
  if (typeof window === "undefined") return false;
  const coarsePointer = window.matchMedia?.("(pointer: coarse)")?.matches;
  const mobileUA = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(
    navigator.userAgent || ""
  );
  return Boolean(coarsePointer || mobileUA);
}

function validateImageFile(file) {
  if (!file) return "No image file selected.";
  if (file.type && file.type.startsWith("video/")) {
    return "Video uploads are planned for a later phase and are not supported yet. Please capture or upload a photo.";
  }
  if (file.type && !ALLOWED_MIME_TYPES.includes(file.type.toLowerCase())) {
    return `Unsupported image format (${file.type}). Please use JPG, PNG, or WEBP.`;
  }
  if (file.size > MAX_FILE_MB * 1024 * 1024) {
    return `Photo is too large. Maximum allowed file size is ${MAX_FILE_MB} MB.`;
  }
  return "";
}

export default function PhotoCaptureField({ selectedFile, onConfirmPhoto, onClearPhoto }) {
  const cameraInputRef = useRef(null);
  const uploadInputRef = useRef(null);
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const pendingUrlRef = useRef("");
  const confirmedUrlRef = useRef("");

  const [cameraActive, setCameraActive] = useState(false);
  const [startingCamera, setStartingCamera] = useState(false);
  const [pendingFile, setPendingFile] = useState(null);
  const [pendingPreviewUrl, setPendingPreviewUrl] = useState("");
  const [confirmedPreviewUrl, setConfirmedPreviewUrl] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  const stopCameraStream = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
    setStartingCamera(false);
  };

  // Release camera and object URLs only when component unmounts
  useEffect(() => {
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
      }
      if (pendingUrlRef.current) URL.revokeObjectURL(pendingUrlRef.current);
      if (confirmedUrlRef.current) URL.revokeObjectURL(confirmedUrlRef.current);
    };
  }, []);

  // Keep confirmed preview synced when parent updates/clears selectedFile
  useEffect(() => {
    if (confirmedUrlRef.current) {
      URL.revokeObjectURL(confirmedUrlRef.current);
      confirmedUrlRef.current = "";
    }
    if (!selectedFile) {
      setConfirmedPreviewUrl("");
      return;
    }
    const nextUrl = URL.createObjectURL(selectedFile);
    confirmedUrlRef.current = nextUrl;
    setConfirmedPreviewUrl(nextUrl);
  }, [selectedFile]);

  // Attach MediaStream once video element renders
  useEffect(() => {
    if (cameraActive && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
    }
  }, [cameraActive]);

  const setPendingCapture = (file) => {
    if (pendingUrlRef.current) {
      URL.revokeObjectURL(pendingUrlRef.current);
    }
    const url = URL.createObjectURL(file);
    pendingUrlRef.current = url;
    setPendingPreviewUrl(url);
    setPendingFile(file);
  };

  const clearPendingCapture = () => {
    if (pendingUrlRef.current) {
      URL.revokeObjectURL(pendingUrlRef.current);
      pendingUrlRef.current = "";
    }
    setPendingPreviewUrl("");
    setPendingFile(null);
  };

  const startLiveCamera = async () => {
    setErrorMsg("");
    setStatusMsg("");
    clearPendingCapture();
    setStartingCamera(true);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      streamRef.current = stream;
      setCameraActive(true);
      setStartingCamera(false);
    } catch (err) {
      setStartingCamera(false);
      if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
        setErrorMsg(
          "Camera permission was denied. Please allow camera access in your browser settings, or use Upload Image instead."
        );
      } else if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") {
        setErrorMsg(
          "No camera was detected on this device. Please use Upload Image to choose a photo."
        );
      } else if (err.name === "NotReadableError" || err.name === "TrackStartError") {
        setErrorMsg(
          "Your camera is currently in use by another app. Close the other app or use Upload Image."
        );
      } else {
        setErrorMsg(
          "Could not start live camera preview. You can still use Upload Image below."
        );
      }
    }
  };

  const handleTakePhotoClick = () => {
    setErrorMsg("");
    setStatusMsg("");

    const canUseLiveCamera =
      typeof navigator !== "undefined" &&
      Boolean(navigator.mediaDevices?.getUserMedia) &&
      window.isSecureContext;

    // On mobile phones, native <input capture="environment"> reliably opens the rear camera
    // even over plain HTTP LAN; on desktop secure contexts, open live webcam preview.
    if (!isLikelyMobileDevice() && canUseLiveCamera) {
      startLiveCamera();
      return;
    }

    if (!isLikelyMobileDevice() && !window.isSecureContext) {
      setStatusMsg(
        "Live webcam preview requires HTTPS or localhost. Opening file/camera picker instead—or use Upload Image."
      );
    }

    if (cameraInputRef.current) {
      cameraInputRef.current.value = "";
      cameraInputRef.current.click();
    }
  };

  const handleUploadImageClick = () => {
    setErrorMsg("");
    setStatusMsg("");
    stopCameraStream();
    clearPendingCapture();
    if (uploadInputRef.current) {
      uploadInputRef.current.value = "";
      uploadInputRef.current.click();
    }
  };

  const handleCaptureSnapshot = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth || !video.videoHeight) {
      setErrorMsg("Camera is still initializing. Please wait a moment and try again.");
      return;
    }

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setErrorMsg("Failed to capture photo from camera. Please try again.");
          return;
        }
        const capturedFile = new File([blob], `waste-camera-${Date.now()}.jpg`, {
          type: "image/jpeg",
        });
        const validationErr = validateImageFile(capturedFile);
        if (validationErr) {
          setErrorMsg(validationErr);
          return;
        }
        stopCameraStream();
        setPendingCapture(capturedFile);
        setStatusMsg("Photo captured. Review the preview and choose Use Photo, Retake, or Cancel.");
      },
      "image/jpeg",
      0.92
    );
  };

  const handleCameraFileChange = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const validationErr = validateImageFile(file);
    if (validationErr) {
      setErrorMsg(validationErr);
      event.target.value = "";
      return;
    }

    setPendingCapture(file);
    setStatusMsg("Photo captured. Choose Use Photo to attach it, Retake, or Cancel.");
  };

  const handleCameraInputCancel = () => {
    setStatusMsg("Camera capture cancelled. You can try again or use Upload Image.");
  };

  const handleUploadFileChange = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const validationErr = validateImageFile(file);
    if (validationErr) {
      setErrorMsg(validationErr);
      event.target.value = "";
      return;
    }

    clearPendingCapture();
    onConfirmPhoto(file);
    setStatusMsg("Image attached to the report form.");
  };

  const handleUsePendingPhoto = () => {
    if (!pendingFile) return;
    const fileToUse = pendingFile;
    clearPendingCapture();
    onConfirmPhoto(fileToUse);
    setStatusMsg("Captured photo attached. Confirm location and submit when ready.");
  };

  const handleRetakePendingPhoto = () => {
    clearPendingCapture();
    handleTakePhotoClick();
  };

  const handleCancelPendingPhoto = () => {
    clearPendingCapture();
    stopCameraStream();
    setStatusMsg("Captured photo discarded. You can take another photo or upload an image.");
  };

  const handleCancelLiveCamera = () => {
    stopCameraStream();
    setStatusMsg("Camera capture cancelled. You can still upload an existing image.");
  };

  return (
    <div className="field">
      <label id="photo-capture-label">
        1. Take a Photo or Upload Image (JPG, PNG, WEBP — max {MAX_FILE_MB} MB)
      </label>

      <div className="photo-action-row" role="group" aria-labelledby="photo-capture-label">
        <button
          type="button"
          className="btn btn-primary"
          onClick={handleTakePhotoClick}
          disabled={startingCamera}
        >
          {startingCamera ? "Opening Camera..." : "Take Photo"}
        </button>
        <button type="button" className="btn btn-secondary" onClick={handleUploadImageClick}>
          Upload Image
        </button>
      </div>

      {/* Native rear-camera input for mobile devices */}
      <input
        ref={cameraInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        aria-label="Take photo with device camera"
        onChange={handleCameraFileChange}
        onCancel={handleCameraInputCancel}
      />

      {/* Existing image file picker */}
      <input
        ref={uploadInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        aria-label="Upload existing image file"
        onChange={handleUploadFileChange}
      />

      <span className="muted small-text">
        Mobile devices open the rear camera directly. On plain HTTP LAN URLs, live in-page webcam
        streams may be restricted by the browser—native Take Photo or Upload Image works as fallback.
      </span>

      {statusMsg && (
        <div className="alert-info" role="status">
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <div className="alert-warning" role="alert">
          {errorMsg}
        </div>
      )}

      {/* Live in-page camera stream (desktop secure contexts) */}
      {cameraActive && (
        <div className="camera-panel">
          <video ref={videoRef} autoPlay playsInline muted className="camera-video" />
          <div className="camera-controls">
            <button type="button" className="btn btn-primary" onClick={handleCaptureSnapshot}>
              Capture Photo
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleCancelLiveCamera}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Pending confirmation preview after taking a photo */}
      {pendingPreviewUrl && (
        <div className="camera-panel" role="region" aria-label="Captured photo confirmation">
          <p className="small-text" style={{ marginTop: 0 }}>
            <strong>Preview Captured Photo</strong> — confirm before adding to your report:
          </p>
          <img src={pendingPreviewUrl} alt="Captured waste bin preview" className="preview-img" />
          <div className="camera-controls">
            <button type="button" className="btn btn-primary" onClick={handleUsePendingPhoto}>
              Use Photo
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleRetakePendingPhoto}>
              Retake
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleCancelPendingPhoto}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Confirmed photo attached to the report form */}
      {!pendingPreviewUrl && confirmedPreviewUrl && selectedFile && (
        <div className="preview-box">
          <div className="preview-header">
            <span className="small-text">
              <strong>Attached:</strong> {selectedFile.name}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              onClick={() => {
                onClearPhoto();
                setStatusMsg("Photo removed.");
              }}
            >
              Remove
            </button>
          </div>
          <img src={confirmedPreviewUrl} alt="Attached waste bin preview" className="preview-img" />
        </div>
      )}
    </div>
  );
}
