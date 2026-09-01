"use client";

import Image from "next/image";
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
    <main className="auth-page login-page register-page">
      <Link href="/" className="brand auth-brand login-desktop-brand"><BrandLogo className="auth-brand-logo" /><span>SmartCharging</span></Link>
      <header className="login-mobile-header register-mobile-header">
        <Link href="/" className="login-back-button" aria-label="Quay lại trang chủ">
          <Image src="/mobile-login/icon-back.svg" width={24} height={24} alt="" aria-hidden="true" />
        </Link>
        <span className="brand login-mobile-brand">
          <BrandLogo className="auth-brand-logo" size={40} />
          <span>SmartCharging</span>
        </span>
        <span className="login-header-balance" aria-hidden="true" />
      </header>
      <section className="auth-panel login-panel register-panel">
        <div className="auth-copy">
          <span className="eyebrow"><i /> SMARTCHARGING</span>
          <h1>Bắt đầu<br />hành trình mới.</h1>
          <p>Tạo tài khoản cư dân để quản lý xe và sử dụng trợ lý sạc.</p>
        </div>
        <form className="auth-form auth-form-register login-form register-form" onSubmit={submit}>
          <div className="login-form-heading">
            <span className="login-welcome register-kicker"><Image src="/mobile-register/icon-user.svg" width={24} height={24} alt="" aria-hidden="true" />ĐĂNG KÝ</span>
            <span className="overline login-desktop-overline">ĐĂNG KÝ</span>
            <h2><span className="login-title-desktop">Tạo tài khoản cư dân</span><span className="login-title-mobile">Tạo tài khoản</span></h2>
            <p className="register-mobile-copy">Bắt đầu hành trình sạc thông minh của bạn.</p>
          </div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          <label className="login-field">Họ tên<span className="login-input-wrap"><Image className="login-field-icon register-user-icon" src="/mobile-register/icon-user.svg" width={24} height={24} alt="" aria-hidden="true" /><input value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} autoComplete="name" placeholder="Nhập họ và tên của bạn" /></span></label>
          <label className="login-field">Email<span className="login-input-wrap"><Image className="login-field-icon" src="/mobile-login/icon-email.svg" width={24} height={24} alt="" aria-hidden="true" /><input type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} autoComplete="email" placeholder="Nhập email của bạn" required /></span></label>
          <PasswordField className="login-field" label="Mật khẩu" leadingIconSrc="/mobile-login/icon-lock.svg" visibilityIconSrc="/mobile-login/icon-eye.svg" minLength="8" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} autoComplete="new-password" placeholder="Tạo mật khẩu" required />
          <PasswordField className="login-field" label="Nhập lại mật khẩu" leadingIconSrc="/mobile-login/icon-lock.svg" visibilityIconSrc="/mobile-login/icon-eye.svg" minLength="8" value={form.confirm_password} onChange={(event) => setForm({ ...form, confirm_password: event.target.value })} autoComplete="new-password" placeholder="Nhập lại mật khẩu" required />
          <button className="button button-primary button-full" disabled={busy}>{busy ? "Đang tạo…" : "Đăng ký →"}</button>
          <div className="login-divider"><span>HOẶC</span></div>
          <p className="form-note login-register-note">Đã có tài khoản? <Link href="/login" className="text-link">Đăng nhập <span className="login-mobile-only" aria-hidden="true">›</span></Link></p>
          <p className="form-note login-security-note register-security-note"><Image src="/mobile-login/icon-shield.svg" width={24} height={24} alt="" aria-hidden="true" /><span>Thông tin của bạn được bảo mật và chỉ sử dụng cho mục đích tạo tài khoản.</span></p>
        </form>
      </section>
    </main>
  );
}
