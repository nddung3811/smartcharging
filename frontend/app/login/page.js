"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { BrandLogo } from "@/components/BrandLogo";
import { PasswordField } from "@/components/PasswordField";

export default function LoginPage() {
  const router = useRouter();
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true); setError("");
    try {
      const user = await signIn(email, password);
      router.replace(["operator", "admin"].includes(user.role) ? "/operator" : "/dashboard");
    } catch (exception) {
      setError(exception.message || "Đăng nhập không thành công");
    } finally { setSubmitting(false); }
  }

  return (
    <main className="auth-page login-page">
      <Link href="/" className="brand auth-brand login-desktop-brand"><BrandLogo className="auth-brand-logo" /><span>SmartCharging</span></Link>
      <header className="login-mobile-header">
        <Link href="/" className="login-back-button" aria-label="Quay lại trang chủ">
          <Image src="/mobile-login/icon-back.svg" width={24} height={24} alt="" aria-hidden="true" />
        </Link>
        <span className="brand login-mobile-brand">
          <BrandLogo className="auth-brand-logo" size={40} />
          <span>SmartCharging</span>
        </span>
        <span className="login-header-balance" aria-hidden="true" />
      </header>
      <section className="auth-panel login-panel">
        <div className="auth-copy">
          <span className="eyebrow"><i /> SMARTCHARGING</span>
          <h1>Chào mừng<br/>bạn trở lại.</h1>
          <p>Đăng nhập để tiếp tục hành trình sạc thông minh và bền vững hơn.</p>
          <div className="auth-stat"><strong>24/7</strong><span>AI điều phối năng lượng<br/>luôn sẵn sàng</span></div>
        </div>
        <form className="auth-form login-form" onSubmit={handleSubmit}>
          <div className="login-form-heading">
            <span className="login-welcome register-kicker"><Image src="/mobile-register/icon-user.svg" width={24} height={24} alt="" aria-hidden="true" />CHÀO MỪNG TRỞ LẠI</span>
            <span className="overline login-desktop-overline">ĐĂNG NHẬP</span>
            <h2><span className="login-title-desktop">Kết nối tài khoản</span><span className="login-title-mobile">Đăng nhập</span></h2>
            <p className="login-description-desktop">Sử dụng tài khoản Smart City EV của bạn.</p>
            <p className="login-description-mobile">Tiếp tục hành trình sạc thông minh của bạn.</p>
          </div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          <label className="login-field">Email<span className="login-input-wrap"><Image className="login-field-icon" src="/mobile-login/icon-email.svg" width={24} height={24} alt="" aria-hidden="true" /><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="resident@example.com" required /></span></label>
          <PasswordField className="login-field" label="Mật khẩu" leadingIconSrc="/mobile-login/icon-lock.svg" visibilityIconSrc="/mobile-login/icon-eye.svg" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" required />
          <button className="button button-primary button-full" disabled={submitting}>{submitting ? "Đang kết nối…" : "Đăng nhập"}<span>→</span></button>
          <div className="login-divider"><span>HOẶC</span></div>
          <p className="form-note login-register-note">Chưa có tài khoản? <Link href="/register" className="text-link">Đăng ký cư dân <span className="login-mobile-only" aria-hidden="true">›</span></Link></p>
          <p className="form-note login-security-note"><Image src="/mobile-login/icon-shield.svg" width={24} height={24} alt="" aria-hidden="true" /><span>Token được lưu trong phiên trình duyệt và xóa khi bạn đăng xuất.</span></p>
        </form>
      </section>
    </main>
  );
}
