"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { BrandLogo } from "@/components/BrandLogo";
import { PasswordField } from "@/components/PasswordField";

export default function RegisterPage() {
  const router = useRouter();
  const { signUp } = useAuth();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    confirm_password: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    if (form.password !== form.confirm_password) {
      setError("Mật khẩu nhập lại chưa khớp.");
      return;
    }
    setBusy(true);
    try {
      await signUp({
        full_name: form.full_name || null,
        email: form.email,
        password: form.password,
      });
      router.replace("/dashboard");
    } catch (exception) {
      setError(exception.message || "Không thể đăng ký");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <Link href="/" className="brand auth-brand"><BrandLogo className="auth-brand-logo" /><span>SmartCharging</span></Link>
      <section className="auth-panel">
        <div className="auth-copy">
          <span className="eyebrow"><i /> SMARTCHARGING</span>
          <h1>Bắt đầu<br />hành trình mới.</h1>
          <p>Tạo tài khoản cư dân để quản lý xe và sử dụng trợ lý sạc.</p>
        </div>
        <form className="auth-form auth-form-register" onSubmit={submit}>
          <div><span className="overline">ĐĂNG KÝ</span><h2>Tạo tài khoản cư dân</h2></div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          <label>Họ tên<input value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} autoComplete="name" /></label>
          <label>Email<input type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} autoComplete="email" required /></label>
          <PasswordField label="Mật khẩu" minLength="8" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} autoComplete="new-password" required />
          <PasswordField label="Nhập lại mật khẩu" minLength="8" value={form.confirm_password} onChange={(event) => setForm({ ...form, confirm_password: event.target.value })} autoComplete="new-password" required />
          <button className="button button-primary button-full" disabled={busy}>{busy ? "Đang tạo…" : "Đăng ký →"}</button>
          <p className="form-note">Đã có tài khoản? <Link href="/login" className="text-link">Đăng nhập</Link></p>
        </form>
      </section>
    </main>
  );
}
