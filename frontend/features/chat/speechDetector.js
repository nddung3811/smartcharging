/**
 * Nhận biết bắt đầu và kết thúc một lượt nói, thích ứng theo mức ồn xung quanh.
 *
 * Tách khỏi hook để kiểm thử được: logic này chỉ nhận vào cường độ âm thanh và
 * mốc thời gian, không đụng tới micro, WebRTC hay React.
 *
 * Vì sao không dùng một ngưỡng cố định. Người dùng của ứng dụng này ngồi trong
 * xe đang chạy — tiếng động cơ, điều hoà và còi xe làm mức ồn nền cao hơn hẳn
 * phòng yên tĩnh. Ngưỡng tuyệt đối đặt thấp thì xe ồn bị coi là "đang nói" liên
 * tục nên lượt nói không bao giờ được chốt và câu không gửi đi được; đặt cao thì
 * nói nhỏ lại không nhận ra. Cách đúng là đo nền thật rồi lấy ngưỡng tương đối.
 */

// Đo nền trong ít trăm mili giây đầu, đủ để có số ổn định mà người dùng không
// kịp thấy độ trễ.
export const NOISE_CALIBRATION_MS = 400;
// Tiếng nói thường cao hơn nền vài lần; 2,2 là mức bắt được cả giọng nói vừa
// phải mà không kích hoạt vì một tiếng động lẻ.
export const NOISE_FLOOR_MULTIPLIER = 2.2;
// Chặn trên/dưới để một lần đo nền bất thường không làm hỏng cả phiên.
export const MIN_SPEECH_RMS = 0.012;
export const MAX_SPEECH_RMS = 0.12;
// Ngưỡng thoát thấp hơn ngưỡng vào. Dùng chung một mốc thì âm lượng dao động
// quanh đúng mốc đó sẽ bật/tắt liên tục và cắt vụn câu nói.
export const RELEASE_RATIO = 0.65;
// Tài xế hay ngập ngừng giữa câu ("tìm trạm sạc… ừm… gần Vinhomes"). Một giây
// là cắt lời ngay giữa ý, nên nới rộng hơn.
export const SILENCE_DURATION_MS = 1500;
// Nền thay đổi giữa chừng khi xe dừng đèn đỏ hoặc tắt điều hoà; lúc im lặng thì
// kéo nền bám theo môi trường thật, chậm thôi để một câu nói dài không tự nâng
// ngưỡng lên rồi tự cắt chính mình.
const NOISE_TRACKING_RATE = 0.02;

/**
 * Tạo một bộ nhận biết cho một phiên nghe.
 *
 * ``observe`` trả về ``"commit"`` đúng một lần tại thời điểm nên chốt lượt nói,
 * ``"speech"`` khi đang có tiếng nói, và ``null`` khi chưa có gì đáng làm.
 */
export function createSpeechDetector({
  now = 0,
  silenceDurationMs = SILENCE_DURATION_MS,
  calibrationMs = NOISE_CALIBRATION_MS,
} = {}) {
  let noiseFloor = 0;
  let calibrationSamples = 0;
  let speechActive = false;
  let lastSpeechAt = 0;
  const calibrationUntil = now + calibrationMs;

  function thresholds() {
    const enter = Math.min(
      MAX_SPEECH_RMS,
      Math.max(MIN_SPEECH_RMS, noiseFloor * NOISE_FLOOR_MULTIPLIER),
    );
    return { enter, exit: enter * RELEASE_RATIO };
  }

  return {
    observe(rms, at, listening = true) {
      if (at < calibrationUntil) {
        // Trung bình động của nền; giai đoạn này chưa quyết định gì.
        calibrationSamples += 1;
        noiseFloor += (rms - noiseFloor) / calibrationSamples;
        return null;
      }

      const { enter, exit } = thresholds();
      if (listening && rms >= (speechActive ? exit : enter)) {
        speechActive = true;
        lastSpeechAt = at;
        return "speech";
      }

      if (!speechActive) noiseFloor += (rms - noiseFloor) * NOISE_TRACKING_RATE;

      if (speechActive && at - lastSpeechAt >= silenceDurationMs) {
        speechActive = false;
        return "commit";
      }
      return null;
    },

    // Chỉ để kiểm thử và gỡ lỗi quan sát được trạng thái bên trong.
    snapshot() {
      return { noiseFloor, speechActive, ...thresholds() };
    },
  };
}

export default createSpeechDetector;
