"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createRealtimeTranscriptionCall } from "@/lib/api/domain";

const SILENCE_DURATION_MS = 1000;
const SPEECH_RMS_THRESHOLD = 0.015;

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

export function useSpeechToText({ onPartial, onResult, paused = false, active = true } = {}) {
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
  const silenceFrameRef = useRef(null);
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
    if (silenceFrameRef.current) cancelAnimationFrame(silenceFrameRef.current);
    audioContextRef.current?.close?.();
    peerRef.current?.close();
    streamRef.current?.getTracks?.().forEach((track) => track.stop());
    peerRef.current = null;
    streamRef.current = null;
    trackRef.current = null;
    audioContextRef.current = null;
    silenceFrameRef.current = null;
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
  useEffect(() => {
    if (!active) stop();
  }, [active, stop]);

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
    if (!active || enabledRef.current || connecting) return;
    setError("");
    setConnecting(true);
    enabledRef.current = true;
    setEnabled(true);
    const generation = generationRef.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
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
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 2048;
      audioContext.createMediaStreamSource(stream).connect(analyser);
      audioContextRef.current = audioContext;
      const samples = new Float32Array(analyser.fftSize);
      let speechActive = false;
      let lastSpeechAt = 0;
      const monitorSilence = () => {
        analyser.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(
          samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length,
        );
        const now = performance.now();
        if (track.enabled && rms >= SPEECH_RMS_THRESHOLD) {
          speechActive = true;
          lastSpeechAt = now;
        } else if (
          speechActive
          && now - lastSpeechAt >= SILENCE_DURATION_MS
          && events.readyState === "open"
        ) {
          events.send(JSON.stringify({ type: "input_audio_buffer.commit" }));
          speechActive = false;
        }
        silenceFrameRef.current = requestAnimationFrame(monitorSilence);
      };
      silenceFrameRef.current = requestAnimationFrame(monitorSilence);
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
  }, [active, connecting, handleEvent, paused, setTrackActive, stop]);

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
