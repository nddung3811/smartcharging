export function LoadingBlock({ label = "Đang tải dữ liệu…" }) {
  return <div className="empty-state"><span className="spinner"/><p>{label}</p></div>;
}

export function ErrorBlock({ error, onRetry }) {
  return <div className="empty-state"><span className="empty-icon">!</span><h3>Không tải được dữ liệu</h3><p>{error?.message || "Vui lòng thử lại."}</p>{onRetry && <button className="button button-secondary" onClick={onRetry}>Thử lại</button>}</div>;
}
