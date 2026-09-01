"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createRealtimeTranscriptionCall } from "@/lib/api/domain";
import { createSpeechDetector } from "@/features/chat/speechDetector";

// Không dùng requestAnimationFrame: trình duyệt dừng hẳn nó khi tab chạy nền
// hoặc màn hình tắt, và lượt nói sẽ không bao giờ được chốt.
const MONITOR_INTERVAL_MS = 50;

function permissionMessage(error) {
  const name = error?.name || "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Bạn chưa cho phép dùng micro. Hãy bật quyền micro trong trình duyệt rồi thử lại.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "Không tìm thấy micro nào. Hãy kiểm tra thiết bị thu âm.";
  }
  return error?.message || "Không mở được micro. Hãy kiểm tra lại thiết bị và quyền truy cập.";
}

export function useSpeechToText({ onPartial, onResult, paused = false } = {}) {
  const [supported, setSupported] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [partialTranscript, setPartialTranscript] = useState("");
  const [error, setError] = useState("");
  const peerRef = useRef(null);
  const streamRef = useRef(null);
  const trackRef = useRef(null);
  const audioContextRef = useRef(null);
  const silenceTimerRef = useRef(null);
  const enabledRef = useRef(false);
  const submittingRef = useRef(false);
  const generationRef = useRef(0);
  const completedItemsRef = useRef(new Set());
  const onPartialRef = useRef(onPartial);
  const onResultRef = useRef(onResult);

  useEffect(() => { onPartialRef.current = onPartial; }, [onPartial]);
  useEffect(() => { onResultRef.current = onResult; }, [onResult]);
  useEffect(() => {
    setSupported(
      typeof window !== "undefined"
        && typeof RTCPeerConnection !== "undefined"
        && Boolean(navigator.mediaDevices?.getUserMedia),
    );
  }, []);

  const setTrackActive = useCallback((active) => {
    if (trackRef.current) trackRef.current.enabled = active;
  }, []);

  const cleanup = useCallback(() => {
    if (silenceTimerRef.current) clearInterval(silenceTimerRef.current);
    audioContextRef.current?.close?.();
    peerRef.current?.close();
    streamRef.current?.getTracks?.().forEach((track) => track.stop());
    peerRef.current = null;
    streamRef.current = null;
    trackRef.current = null;
    audioContextRef.current = null;
    silenceTimerRef.current = null;
    completedItemsRef.current.clear();
    setPartialTranscript("");
  }, []);

  const stop = useCallback(() => {
    generationRef.current += 1;
    enabledRef.current = false;
    setEnabled(false);
    setConnecting(false);
    setSubmitting(false);
    submittingRef.current = false;
    cleanup();
  }, [cleanup]);

  useEffect(() => stop, [stop]);

  const handleEvent = useCallback(async (event) => {
    if (event.type === "conversation.item.input_audio_transcription.delta") {
      setPartialTranscript((current) => {
        const next = `${current}${event.delta || ""}`;
        onPartialRef.current?.(next);
        return next;
      });
      return;
    }
    if (event.type === "conversation.item.input_audio_transcription.completed") {
      if (completedItemsRef.current.has(event.item_id) || submittingRef.current) return;
      completedItemsRef.current.add(event.item_id);
      const transcript = String(event.transcript || "").trim();
      setPartialTranscript("");
      onPartialRef.current?.("");
      if (!transcript || !enabledRef.current) return;

      submittingRef.current = true;
      setSubmitting(true);
      setTrackActive(false);
      try {
        await onResultRef.current?.(transcript);
      } finally {
        submittingRef.current = false;
        setSubmitting(false);
        if (enabledRef.current && !paused) setTrackActive(true);
      }
      return;
    }
    if (event.type === "error") {
      setError(event.error?.message || "Nhận dạng giọng nói realtime gặp lỗi.");
    }
  }, [paused, setTrackActive]);

  const start = useCallback(async () => {
    if (enabledRef.current || connecting) return;
    setError("");
    setConnecting(true);
    enabledRef.current = true;
    setEnabled(true);
    const generation = generationRef.current;
    try {
      // Bật sẵn ba bộ lọc của trình duyệt: trong xe đang chạy chúng cải thiện
      // rõ rệt tỉ lệ nhận đúng, và không bật thì mặc định tuỳ từng trình duyệt.
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          noiseSuppression: true,
          echoCancellation: true,
          autoGainControl: true,
        },
      });
      if (!enabledRef.current || generation !== generationRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const peer = new RTCPeerConnection();
      const track = stream.getAudioTracks()[0];
      if (!track) throw new Error("Không tìm thấy luồng âm thanh từ micro.");
      track.enabled = !paused;
      streamRef.current = stream;
      trackRef.current = track;
      peerRef.current = peer;
      peer.addTrack(track, stream);

      const events = peer.createDataChannel("oai-events");
      events.addEventListener("message", (message) => {
        try {
          handleEvent(JSON.parse(message.data));
        } catch {
          setError("Không đọc được sự kiện nhận dạng giọng nói realtime.");
        }
      });

      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) throw new Error("Trình duyệt không hỗ trợ phân tích âm thanh.");
      const audioContext = new AudioContextClass();
      // Nhiều trình duyệt tạo AudioContext ở trạng thái "suspended". Bỏ qua
      // bước này thì getFloatTimeDomainData trả về toàn số 0, rms luôn bằng 0,
      // và không lượt nói nào được nhận ra.
      if (audioContext.state === "suspended") {
        await audioContext.resume().catch(() => {});
      }
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 2048;
      audioContext.createMediaStreamSource(stream).connect(analyser);
      audioContextRef.current = audioContext;
      const samples = new Float32Array(analyser.fftSize);
      const detector = createSpeechDetector({ now: performance.now() });

      const readRms = () => {
        analyser.getFloatTimeDomainData(samples);
        let total = 0;
        for (let index = 0; index < samples.length; index += 1) {
          total += samples[index] * samples[index];
        }
        return Math.sqrt(total / samples.length);
      };

      const monitorSilence = () => {
        const outcome = detector.observe(readRms(), performance.now(), track.enabled);
        if (outcome === "commit" && events.readyState === "open") {
          events.send(JSON.stringify({ type: "input_audio_buffer.commit" }));
        }
      };
      silenceTimerRef.current = setInterval(monitorSilence, MONITOR_INTERVAL_MS);

      // Rút tai nghe hoặc micro bị thiết bị khác chiếm: không bắt sự kiện này
      // thì giao diện vẫn báo đang nghe trong khi không còn tiếng nào vào.
      track.addEventListener("ended", () => {
        if (!enabledRef.current) return;
        setError("Micro đã bị ngắt. Hãy kiểm tra thiết bị rồi bật lại.");
        stop();
      });
      peer.addEventListener("connectionstatechange", () => {
        if (["failed", "disconnected"].includes(peer.connectionState) && enabledRef.current) {
          setError("Kết nối nhận dạng giọng nói đã bị gián đoạn. Hãy bật lại micro.");
          stop();
        }
      });

      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      const answerSdp = await createRealtimeTranscriptionCall(offer.sdp);
      if (!enabledRef.current || generation !== generationRef.current) return;
      await peer.setRemoteDescription({ type: "answer", sdp: answerSdp });
      if (enabledRef.current && generation === generationRef.current) {
        setTrackActive(!paused);
      }
    } catch (startError) {
      const message = permissionMessage(startError);
      stop();
      setError(message);
    } finally {
      setConnecting(false);
    }
  }, [connecting, handleEvent, paused, setTrackActive, stop]);

  useEffect(() => {
    setTrackActive(enabled && !paused && !submitting);
  }, [enabled, paused, setTrackActive, submitting]);

  const toggle = useCallback(() => {
    if (enabledRef.current) stop();
    else start();
  }, [start, stop]);

  return {
    supported,
    enabled,
    listening: enabled && !connecting && !paused && !submitting,
    connecting,
    submitting,
    partialTranscript,
    error,
    start,
    stop,
    toggle,
  };
}

export default useSpeechToText;
