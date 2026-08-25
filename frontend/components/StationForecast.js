"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/domain";

/**
 * Dự báo trạm còn chỗ không tại thời điểm tài xế tới nơi.
 *
 * Khác với dòng "Cổng trống 4/5" ngay bên trên: con số đó là trạng thái LÚC
 * NÀY, còn tài xế thì mất vài chục phút mới tới nơi. Thành phần này trả lời
 * câu hỏi đúng hơn — lúc tới nơi thì thế nào.
 *
 * Chưa biết thời gian lái xe (trình duyệt chặn định vị, hoặc chưa chọn vị
 * trí) thì vẫn dự báo theo mốc mặc định 30 phút — nhưng luôn ghi rõ mốc đang
 * dùng, để người đọc biết con số ứng với thời điểm nào.
 */

// Mốc mặc định khi chưa có ETA: đủ xa để dự báo có ích, đủ gần để hợp lý với
// một chuyến đi tới trạm trong thành phố.
const DEFAULT_LEAD_MINUTES = 30;

export function StationForecast({ stationId, leadMinutes }) {
  const [state, setState] = useState({ status: "idle", data: null });

  const estimated = leadMinutes == null;
  const lead = estimated ? DEFAULT_LEAD_MINUTES : leadMinutes;

  useEffect(() => {
    if (!stationId) {
      setState({ status: "idle", data: null });
      return undefined;
    }

    // Trạm hoặc ETA đổi giữa chừng thì bỏ kết quả cũ, tránh hiện nhầm dự báo
    // của trạm trước đó.
    let active = true;
    setState({ status: "loading", data: null });

    api
      .stationForecast(stationId, lead)
      .then((data) => active && setState({ status: "ready", data }))
      .catch(() => active && setState({ status: "error", data: null }));

    return () => {
      active = false;
    };
  }, [stationId, lead]);

  if (state.status === "idle") return null;

  if (state.status === "loading") {
    return (
      <div className="station-forecast is-loading">
        <span className="forecast-eyebrow">Dự báo khi tới nơi</span>
        <p>Đang tính…</p>
      </div>
    );
  }

  if (state.status === "error") {
    // Dự báo hỏng không được làm hỏng cả popup: mọi thông tin khác vẫn dùng được.
    return (
      <div className="station-forecast is-error">
        <span className="forecast-eyebrow">Dự báo khi tới nơi</span>
        <p>Chưa có dự báo cho trạm này.</p>
      </div>
    );
  }

  const data = state.data;
  const percent = Math.round(data.probability_free * 100);

  return (
    <div className={`station-forecast level-${data.level}`}>
      <span className="forecast-eyebrow">
        {estimated
          ? `Dự báo sau ${data.lead_minutes} phút`
          : `Dự báo khi tới nơi · ${data.lead_minutes} phút`}
      </span>
      <div className="forecast-headline">
        <strong>{percent}%</strong>
        <span>{data.label}</span>
      </div>
      <p className="forecast-detail">
        Ước tính {data.predicted_busy.toFixed(1)}/{data.capacity} cổng bận
        <span className="forecast-range">
          {" "}
          (khoảng {data.busy_low.toFixed(1)}–{data.busy_high.toFixed(1)})
        </span>
      </p>
      {estimated && (
        <p className="forecast-note">
          Chưa có tuyến đường nên dùng mốc {data.lead_minutes} phút. Bật định vị
          để dự báo theo đúng thời gian lái xe tới trạm.
        </p>
      )}
      {!data.trend_available && (
        <p className="forecast-note">
          Chưa đủ lịch sử để tính xu hướng — dự báo dựa trên trạng thái hiện tại
          và nhịp giờ trong tuần.
        </p>
      )}
    </div>
  );
}

export default StationForecast;
