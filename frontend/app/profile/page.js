"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { useAuth } from "@/components/providers/AuthProvider";
import { PasswordField } from "@/components/PasswordField";

const emptyPasswords = {
  current_password: "",
  new_password: "",
  confirm_password: "",
};

export default function ProfilePage() {
  const { user, refresh } = useAuth();
  const [stations, setStations] = useState([]);
  const [form, setForm] = useState({
    full_name: "",
    preferred_station_id: "",
    max_search_radius_km: 10,
    ...emptyPasswords,
  });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setForm((current) => ({
      ...current,
      full_name: user?.full_name || "",
      preferred_station_id: user?.preferred_station_id || "",
      max_search_radius_km: Math.min(
        10,
        Number(user?.max_search_radius_km || 10),
      ),
    }));
  }, [user]);
  useEffect(() => {
    api.stations().then(setStations).catch(() => setStations([]));
  }, []);

  async function save(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (form.new_password && form.new_password !== form.confirm_password) {
      setError("Mật khẩu mới nhập lại chưa khớp.");
      return;
    }
    if ((form.current_password && !form.new_password) || (!form.current_password && form.new_password)) {
      setError("Hãy nhập cả mật khẩu hiện tại và mật khẩu mới.");
      return;
    }
    setBusy(true);
    try {
      const payload = {
        full_name: form.full_name || null,
        preferred_station_id: form.preferred_station_id || null,
        max_search_radius_km: Math.min(
          10,
          Math.max(1, Number(form.max_search_radius_km)),
        ),
      };
      if (form.new_password) {
        payload.current_password = form.current_password;
        payload.new_password = form.new_password;
      }
      await api.updateMe(payload);
      await refresh();
      setForm((current) => ({ ...current, ...emptyPasswords }));
      setMessage("Đã lưu thay đổi hồ sơ.");
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="profile-page">
      <header className="page-header">
        <div><span className="page-kicker">Tài khoản</span><h1>Hồ sơ cá nhân</h1><p>Cập nhật thông tin tài khoản và tùy chọn tìm trạm.</p></div>
      </header>
      <form className="card form-card profile-form" onSubmit={save}>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {message && <div className="alert alert-success">{message}</div>}
        <div className="form-section">
          <h2>Thông tin tài khoản</h2>
          <div className="form-grid">
            <label className="form-field">Email<input value={user?.email || ""} disabled /></label>
            <label className="form-field">Vai trò<input value={user?.role || ""} disabled /></label>
            <label className="form-field full">Họ tên<input value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></label>
          </div>
        </div>
        <div className="form-section">
          <h2>Đổi mật khẩu</h2>
          <div className="form-grid">
            <PasswordField className="form-field" label="Mật khẩu hiện tại" value={form.current_password} onChange={(event) => setForm({ ...form, current_password: event.target.value })} autoComplete="current-password" minLength="8" />
            <PasswordField className="form-field" label="Mật khẩu mới" value={form.new_password} onChange={(event) => setForm({ ...form, new_password: event.target.value })} autoComplete="new-password" minLength="8" />
            <PasswordField className="form-field full" label="Nhập lại mật khẩu mới" value={form.confirm_password} onChange={(event) => setForm({ ...form, confirm_password: event.target.value })} autoComplete="new-password" minLength="8" />
          </div>
        </div>
        <div className="form-section">
          <h2>Tùy chọn tìm trạm</h2>
          <div className="form-grid">
            <label className="form-field">Trạm ưu tiên<select value={form.preferred_station_id} onChange={(event) => setForm({ ...form, preferred_station_id: event.target.value })}><option value="">Không ưu tiên trạm nào</option>{stations.map((station) => <option key={station.id} value={station.id}>{station.name}</option>)}</select></label>
            <label className="form-field">Bán kính tìm kiếm tối đa<div className="range-field"><input type="range" min="1" max="10" step="1" value={form.max_search_radius_km} onChange={(event) => setForm({ ...form, max_search_radius_km: Number(event.target.value) })} /><strong>{form.max_search_radius_km} km</strong></div></label>
          </div>
        </div>
        <div className="form-actions"><button className="button button-primary" disabled={busy}>{busy ? "Đang lưu…" : "Lưu thay đổi"}</button></div>
      </form>
    </div>
  );
}
