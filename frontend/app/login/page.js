"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { LogoMark } from "@/components/Icons";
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
    <main className="auth-page">
      <Link href="/" className="brand auth-brand"><LogoMark /><span>SmartCharging</span></Link>
      <section className="auth-panel">
        <div className="auth-copy">
          <span className="eyebrow"><i /> SMARTCHARGING</span>
          <h1>Chào mừng<br/>bạn trở lại.</h1>
          <p>Đăng nhập để tiếp tục hành trình sạc thông minh và bền vững hơn.</p>
          <div className="auth-stat"><strong>24/7</strong><span>AI điều phối năng lượng<br/>luôn sẵn sàng</span></div>
        </div>
        <form className="auth-form" onSubmit={handleSubmit}>
          <div><span className="overline">ĐĂNG NHẬP</span><h2>Kết nối tài khoản</h2><p>Sử dụng tài khoản Smart City EV của bạn.</p></div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          <label>Email<input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="resident@example.com" required /></label>
          <PasswordField label="Mật khẩu" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" required />
          <button className="button button-primary button-full" disabled={submitting}>{submitting ? "Đang kết nối…" : "Đăng nhập"}<span>→</span></button>
          <p className="form-note">Chưa có tài khoản? <Link href="/register" className="text-link">Đăng ký cư dân</Link></p>
          <p className="form-note">Token được lưu trong phiên trình duyệt và xóa khi bạn đăng xuất.</p>
        </form>
      </section>
    </main>
  );
}
