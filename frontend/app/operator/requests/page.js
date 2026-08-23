"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { productApi } from "../../../lib/api";

const STATUS_LABELS = {
  REQUESTED: "Đã tiếp nhận",
  SUBMITTED: "Đã tiếp nhận",
  OPTIMIZING: "Đang tìm phương án",
  REVALIDATING: "Đang xác minh lại",
  SELECTION_REVALIDATED: "Lựa chọn đã được xác minh lại",
  SELECTION_REQUIRES_REVIEW: "Cần xem lại lựa chọn",
  OPTIONS_AVAILABLE: "Đã có phương án",
  CLARIFICATION_REQUIRED: "Cần bổ sung thông tin",
  NO_FEASIBLE_OPTION: "Chưa có phương án khả thi",
  OPTIMIZATION_FAILED: "Dịch vụ tối ưu chưa phản hồi",
  ACTION_PROPOSAL_READY: "Chờ tài xế thực hiện",
};

export default function OperatorRequestsPage() {
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    if (!silent) setError("");
    try {
      const payload = await productApi("/api/product/v2/operator/requests");
      setRequests(Array.isArray(payload?.requests) ? payload.requests : []);
    } catch (loadError) {
      if (!silent) setError(loadError instanceof Error ? loadError.message : "Không thể tải hàng chờ yêu cầu.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = globalThis.setInterval(() => load({ silent: true }), 2_000);
    return () => globalThis.clearInterval(timer);
  }, [load]);

  return (
    <Shell role="operator" onRefresh={() => load()} refreshDisabled={loading}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">HÀNG CHỜ ĐIỀU PHỐI</span>
          <h1>Yêu cầu sạc đã tiếp nhận</h1>
          <p>Dữ liệu được lưu theo phiên tài xế và vẫn còn sau khi tải lại trang.</p>
        </div>
      </div>
      {error && <div className="panel error" role="alert">{error}</div>}
      <Section eyebrow="YÊU CẦU HIỆN CÓ" title={`${requests.length} yêu cầu`}>
        <div className="panel data-list">
          {loading && !requests.length ? <div className="muted">Đang tải hàng chờ…</div> : null}
          {!loading && !requests.length ? <div className="muted">Chưa có yêu cầu sạc nào từ tài xế.</div> : null}
          {[...requests].reverse().map((request) => (
            <Link className="data-row" href={`/operator/requests/${request.request_id}`} key={request.request_id}>
              <div>
                <strong>{request.utterance}</strong>
                <small>Mã {request.request_id} · phiên bản {request.version}</small>
              </div>
              <span className="status status-requested">
                <span className="status-dot" aria-hidden="true" />
                {STATUS_LABELS[request.status] || "Đang cập nhật"}
              </span>
            </Link>
          ))}
        </div>
      </Section>
    </Shell>
  );
}
