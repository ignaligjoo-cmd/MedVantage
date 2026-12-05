/* Offline-first browser barcode scanning with keyboard-wedge USB support. */
(() => {
  const input = document.querySelector("[data-barcode-input]");
  const result = document.querySelector("[data-scan-result]");
  const startButton = document.querySelector("[data-camera-start]");
  const stopButton = document.querySelector("[data-camera-stop]");
  const video = document.querySelector("[data-camera-video]");
  if (!input) return;

  let reader = null;
  let controls = null;
  let mediaStream = null;
  let nativeTimer = null;
  let lastValue = "";
  let lastAt = 0;

  async function lookup(value) {
    const code = String(value || "").trim();
    if (!code) return;
    if (result) result.textContent = "Looking up " + code + "…";
    try {
      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
      const response = await fetch("/barcode/lookup", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken},
        body: JSON.stringify({code})
      });
      const data = await response.json();
      if (data.found) {
        const med = data.medicine;
        if (result) result.textContent = `${med.generic_name} ${med.strength || ""} · Eligible: ${med.available_stock} · On hand: ${med.total_stock} · ${med.symbology}`;
      } else if (result) result.textContent = data.message || "Barcode not found.";
    } catch (_error) {
      if (result) result.textContent = "Lookup failed. Check the application connection.";
    }
  }

  input.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); lookup(input.value); }
  });

  function acceptCode(value) {
    const now = Date.now();
    if (!value || (value === lastValue && now - lastAt < 1800)) return;
    lastValue = value; lastAt = now;
    input.value = value;
    lookup(value);
  }

  async function startNativeCamera() {
    const formats = ["code_128", "ean_13", "ean_8", "upc_a", "upc_e", "data_matrix", "qr_code"];
    const supported = await BarcodeDetector.getSupportedFormats();
    const usableFormats = formats.filter(format => supported.includes(format));
    if (!usableFormats.length) throw new Error("No supported barcode formats in this browser");
    const detector = new BarcodeDetector({formats: usableFormats});
    mediaStream = await navigator.mediaDevices.getUserMedia({video: {facingMode: "environment"}, audio: false});
    video.srcObject = mediaStream;
    await video.play();
    const scanFrame = async () => {
      if (!mediaStream) return;
      try {
        const codes = await detector.detect(video);
        if (codes.length) acceptCode(codes[0].rawValue);
      } catch (_error) { /* Ignore individual frame decode failures. */ }
      nativeTimer = window.setTimeout(scanFrame, 140);
    };
    scanFrame();
    if (result) result.textContent = "Camera active. Hold a barcode steady in view.";
  }

  async function loadZxingFallback() {
    if (window.ZXingBrowser) return;
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://unpkg.com/@zxing/browser@0.1.5/umd/index.min.js";
      script.onload = resolve;
      script.onerror = () => reject(new Error("ZXing fallback requires an internet connection when native BarcodeDetector is unavailable."));
      document.head.appendChild(script);
    });
  }

  async function startZxingCamera() {
    await loadZxingFallback();
    if (!window.ZXingBrowser) throw new Error("ZXing library unavailable");
    reader = new ZXingBrowser.BrowserMultiFormatReader();
    controls = await reader.decodeFromVideoDevice(undefined, video, (scanResult) => {
      if (scanResult) acceptCode(scanResult.getText());
    });
    if (result) result.textContent = "Camera active. Hold a barcode steady in view.";
  }

  async function startCamera() {
    if (!navigator.mediaDevices?.getUserMedia) {
      if (result) result.textContent = "Camera access is unavailable in this browser. Use a USB scanner.";
      return;
    }
    try {
      if ("BarcodeDetector" in window) {
        try {
          await startNativeCamera();
          return;
        } catch (nativeError) {
          // Fall back only when the native API cannot decode a supported format.
          if (!String(nativeError?.message || "").includes("No supported barcode formats")) throw nativeError;
          await startZxingCamera();
          return;
        }
      }
      await startZxingCamera();
    } catch (_error) {
      if (result) result.textContent = "Unable to start camera. This browser may need internet to load the ZXing fallback. Allow camera access, use HTTPS/localhost, or use a USB scanner.";
      stopCamera();
    }
  }

  function stopCamera() {
    if (nativeTimer) window.clearTimeout(nativeTimer);
    nativeTimer = null;
    if (controls?.stop) controls.stop();
    controls = null;
    reader = null;
    if (mediaStream) mediaStream.getTracks().forEach(track => track.stop());
    mediaStream = null;
    if (video) video.srcObject = null;
  }

  if (startButton) startButton.addEventListener("click", startCamera);
  if (stopButton) stopButton.addEventListener("click", () => { stopCamera(); if (result) result.textContent = "Camera stopped."; });
  window.addEventListener("beforeunload", stopCamera);
})();
