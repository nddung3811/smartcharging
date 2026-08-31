"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { transcribeSpeech } from "@/lib/api/domain";

/**
 * Nhập yêu cầu sạc bằng giọng nói, hiểu cả tiếng Việt lẫn tiếng Anh.
 *
 * Ghi âm bằng MediaRecorder rồi gửi lên backend cho Whisper nhận dạng, thay vì
 * dùng Web Speech API của trình duyệt. Lý do: Web Speech chỉ nhận đúng MỘT
 * ngôn ngữ mỗi lần nghe, nên câu trộn kiểu "tìm trạm fast charging gần đây"
 * luôn hỏng một nửa. Whisper tự nhận diện và xử lý được câu trộn.
 *
 * Bản ghi được TRẢ VỀ chứ không tự gửi đi. Nhận dạng giọng nói luôn có sai sót;
 * để tài xế đọc và sửa trước khi gửi là cách tránh việc hệ thống hành động
 * theo một câu nghe nhầm.
 */

// Trần thời gian một lần nói. Yêu cầu sạc thường chỉ vài giây; giới hạn này
// tránh việc quên tắt micro rồi tải lên một file dài vô ích.
const MAX_RECORDING_MS = 30_000;

// Thứ tự ưu tiên theo mức hỗ trợ thực tế: Chrome/Firefox tạo được webm/opus,
// Safari chỉ có mp4. Để trống thì trình duyệt tự chọn mặc định của nó.
const PREFERRED_MIME_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
  "audio/ogg;codecs=opus",
];

function pickMimeType() {
  if (typeof MediaRecorder === "undefined") return "";
  return PREFERRED_MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

function extensionFor(mimeType) {
  if (mimeType.includes("mp4")) return "m4a";
  if (mimeType.includes("ogg")) return "ogg";
  return "webm";
}

function permissionMessage(error) {
  const name = error?.name || "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Bạn chưa cho phép dùng micro. Hãy bật quyền micro trong trình duyệt rồi thử lại.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "Không tìm thấy micro nào. Hãy kiểm tra thiết bị thu âm.";
  }
  return "Không mở được micro. Hãy kiểm tra lại thiết bị và quyền truy cập.";
}

export function useSpeechToText({ onResult } = {}) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [error, setError] = useState("");
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const timeoutRef = useRef(null);
  // Giữ callback trong ref: recorder được tạo lại mỗi lần ghi, nhưng onResult
  // là hàm mới mỗi lần render. Không có ref thì handler bắt phải bản cũ.
  const onResultRef = useRef(onResult);

  useEffect(() => {
    onResultRef.current = onResult;
  }, [onResult]);

  useEffect(() => {
    // getUserMedia chỉ tồn tại ở ngữ cảnh bảo mật (https hoặc localhost).
    setSupported(
      typeof window !== "undefined" &&
        typeof MediaRecorder !== "undefined" &&
        Boolean(navigator.mediaDevices?.getUserMedia),
    );
  }, []);

  const cleanup = useCallback(() => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
    const recorder = recorderRef.current;
    // Luôn tắt track: không tắt thì đèn micro của trình duyệt vẫn sáng sau khi
    // dừng ghi, và người dùng tưởng mình còn bị nghe lén.
    recorder?.stream?.getTracks?.().forEach((track) => track.stop());
    recorderRef.current = null;
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const stop = useCallback(() => {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop(); // onstop sẽ lo phần gửi lên server
    } else {
      cleanup();
      setListening(false);
    }
  }, [cleanup]);

  const start = useCallback(async () => {
    setError("");
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (mediaError) {
      setError(permissionMessage(mediaError));
      return;
    }

    const mimeType = pickMimeType();
    let recorder;
    try {
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      setError("Trình duyệt không ghi âm được. Bạn có thể gõ yêu cầu thay thế.");
      return;
    }

    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data?.size) chunksRef.current.push(event.data);
    };

    recorder.onstop = async () => {
      const type = recorder.mimeType || mimeType || "audio/webm";
      const blob = new Blob(chunksRef.current, { type });
      chunksRef.current = [];
      cleanup();
      setListening(false);

      // Bấm nhầm rồi tắt ngay: không có gì để nhận dạng, cũng không phải lỗi.
      if (blob.size < 1024) return;

      setTranscribing(true);
      try {
        const text = await transcribeSpeech(blob, `speech.${extensionFor(type)}`);
        if (text) onResultRef.current?.(text);
        else setError("Không nghe rõ nội dung, bạn thử nói lại nhé.");
      } catch (uploadError) {
        setError(uploadError?.message || "Không nhận dạng được giọng nói, hãy thử lại.");
      } finally {
        setTranscribing(false);
      }
    };

    recorderRef.current = recorder;
    recorder.start();
    setListening(true);
    timeoutRef.current = setTimeout(stop, MAX_RECORDING_MS);
  }, [cleanup, stop]);

  const toggle = useCallback(() => {
    if (listening) stop();
    else if (!transcribing) start();
  }, [listening, transcribing, start, stop]);

  return { supported, listening, transcribing, error, start, stop, toggle };
}

export default useSpeechToText;
