"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api/domain";
import { useAuth } from "@/components/providers/AuthProvider";
import { PasswordField } from "@/components/PasswordField";
import { NavIcon } from "@/components/Icons";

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
  const [activeSection, setActiveSection] = useState(null);
  const dialogRef = useRef(null);
  const previousFocusRef = useRef(null);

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

  useEffect(() => {
    if (!activeSection) return undefined;
    previousFocusRef.current = document.activeElement;
    const dialog = dialogRef.current;
    const focusableSelector = "button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex='-1'])";
    dialog?.querySelector(focusableSelector)?.focus();

    function onKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        setActiveSection(null);
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusable = [...dialogRef.current.querySelectorAll(focusableSelector)];
      if (!focusable.length) {
        event.preventDefault();
        dialogRef.current.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus?.();
    };
  }, [activeSection]);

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
      setActiveSection(null);
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setBusy(false);
    }
  }

  const preferredStation = stations.find(
    (station) => String(station.id) === String(form.preferred_station_id),
  );
  const sectionTitles = {
    account: "Thông tin tài khoản",
    password: "Đổi mật khẩu",
    prefs: "Tùy chọn tìm trạm",
  };
  const rows = [
    { key: "account", icon: "user", title: sectionTitles.account, subtitle: `${user?.email || ""} · ${form.full_name || "Chưa cập nhật họ tên"}` },
    { key: "password", icon: "lock", title: sectionTitles.password, subtitle: "Cập nhật mật khẩu đăng nhập" },
    { key: "prefs", icon: "pin", title: sectionTitles.prefs, subtitle: `${preferredStation?.name || "Không ưu tiên trạm nào"} · Bán kính ${form.max_search_radius_km} km` },
  ];

  return (
    <div className="profile-page">
      <header className="page-header">
        <div><span className="page-kicker">Tài khoản</span><h1>Hồ sơ cá nhân</h1><p>Cập nhật thông tin tài khoản và tùy chọn tìm trạm.</p></div>
      </header>
      <div className="card profile-section-list">
        {rows.map((row) => <button key={row.key} type="button" className="profile-section-row" onClick={() => { setError(""); setMessage(""); setActiveSection(row.key); }}>
          <span className="profile-section-icon"><NavIcon name={row.icon} /></span>
          <span className="profile-section-copy"><strong>{row.title}</strong><small>{row.subtitle}</small></span>
          <span className="profile-section-chevron"><NavIcon name="chevron-right" /></span>
        </button>)}
      </div>
      {activeSection && <div className="profile-popup-backdrop" role="presentation" onMouseDown={(event) => {
        if (event.target === event.currentTarget) setActiveSection(null);
      }}>
        <section ref={dialogRef} className="profile-popup-dialog" role="dialog" aria-modal="true" aria-labelledby="profile-popup-title" tabIndex="-1">
          <header><h2 id="profile-popup-title">{sectionTitles[activeSection]}</h2><button type="button" className="icon-button profile-popup-close" aria-label="Đóng" onClick={() => setActiveSection(null)}>×</button></header>
          <form onSubmit={save}>
            {activeSection === "account" && <>
              <label className="profile-popup-field">Email<input value={user?.email || ""} disabled /></label>
              <label className="profile-popup-field">Vai trò<input value={user?.role || ""} disabled /></label>
              <label className="profile-popup-field">Họ tên<input value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></label>
            </>}
            {activeSection === "password" && <>
              <PasswordField className="profile-popup-field" label="Mật khẩu hiện tại" value={form.current_password} onChange={(event) => setForm({ ...form, current_password: event.target.value })} autoComplete="current-password" minLength="8" />
              <PasswordField className="profile-popup-field" label="Mật khẩu mới" value={form.new_password} onChange={(event) => setForm({ ...form, new_password: event.target.value })} autoComplete="new-password" minLength="8" />
              <PasswordField className="profile-popup-field" label="Nhập lại mật khẩu mới" value={form.confirm_password} onChange={(event) => setForm({ ...form, confirm_password: event.target.value })} autoComplete="new-password" minLength="8" />
            </>}
            {activeSection === "prefs" && <>
              <label className="profile-popup-field">Trạm ưu tiên<select value={form.preferred_station_id} onChange={(event) => setForm({ ...form, preferred_station_id: event.target.value })}><option value="">Không ưu tiên trạm nào</option>{stations.map((station) => <option key={station.id} value={station.id}>{station.name}</option>)}</select></label>
              <label className="profile-popup-field">Bán kính tìm kiếm tối đa<div className="range-field"><input type="range" min="1" max="10" step="1" value={form.max_search_radius_km} onChange={(event) => setForm({ ...form, max_search_radius_km: Number(event.target.value) })} /><strong>{form.max_search_radius_km} km</strong></div></label>
            </>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}
            {message && <div className="alert alert-success">{message}</div>}
            <div className="form-actions"><button className="button button-primary" disabled={busy}>{busy ? "Đang lưu…" : "Lưu thay đổi"}</button></div>
          </form>
        </section>
      </div>}
    </div>
  );
}
