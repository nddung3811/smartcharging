"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { useAuth } from "@/components/providers/AuthProvider";

export default function ProfilePage() {
  const { user, refresh } = useAuth();
  const [stations, setStations] = useState([]);
  const [form, setForm] = useState({ full_name: "", preferred_station_id: "", max_search_radius_km: 10 });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setForm({
      full_name: user?.full_name || "",
      preferred_station_id: user?.preferred_station_id || "",
      max_search_radius_km: Math.min(10, Number(user?.max_search_radius_km || 10)),
    });
  }, [user]);
  useEffect(() => { api.stations().then(setStations).catch(() => setStations([])); }, []);

  async function save(event) {
    event.preventDefault();
    setBusy(true); setError(""); setMessage("");
    try {
      await api.updateMe({
        full_name: form.full_name || null,
        preferred_station_id: form.preferred_station_id || null,
        max_search_radius_km: Math.min(10, Math.max(1, Number(form.max_search_radius_km))),
      });
      await refresh();
      setMessage("Đã lưu hồ sơ và tùy chọn tìm trạm.");
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="profile-page"><header className="page-header"><div><span className="page-kicker">Tài khoản</span><h1>Hồ sơ cá nhân</h1><p>Thông tin này được dùng chung cho bản đồ và trợ lý sạc.</p></div></header><form className="card form-card profile-form" onSubmit={save}>{error && <div className="alert alert-error">{error}</div>}{message && <div className="alert alert-success">{message}</div>}<div className="form-section"><h2>Thông tin tài khoản</h2><div className="form-grid"><label className="form-field">Email<input value={user?.email || ""} disabled /></label><label className="form-field">Vai trò<input value={user?.role || ""} disabled /></label><label className="form-field full">Họ tên<input value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></label></div></div><div className="form-section"><h2>Tùy chọn tìm trạm</h2><p>Trợ lý sẽ ưu tiên lựa chọn này nhưng vẫn kiểm tra tình trạng cổng và khả năng đáp ứng lịch sạc.</p><div className="form-grid"><label className="form-field">Trạm ưu tiên<select value={form.preferred_station_id} onChange={(event) => setForm({ ...form, preferred_station_id: event.target.value })}><option value="">Không ưu tiên trạm nào</option>{stations.map((station) => <option key={station.id} value={station.id}>{station.name}</option>)}</select></label><label className="form-field">Bán kính tìm kiếm tối đa<div className="range-field"><input type="range" min="1" max="10" step="1" value={form.max_search_radius_km} onChange={(event) => setForm({ ...form, max_search_radius_km: Number(event.target.value) })} /><strong>{form.max_search_radius_km} km</strong></div><small>Tối đa 10 km để ưu tiên các trạm thực sự thuận tiện.</small></label></div></div><div className="form-actions"><button className="button button-primary" disabled={busy}>{busy ? "Đang lưu…" : "Lưu thay đổi"}</button></div></form></div>;
}
