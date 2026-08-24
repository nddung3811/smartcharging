"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { productApi } from "../../../lib/api";
import { getDriverSession, setDriverSession } from "../../../lib/driver-session";
import styles from "../../operator/login/page.module.css";

function DriverLoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [mode, setMode] = useState("login");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    if (!email || !password || (mode === "register" && !displayName) || busy) return;
    setBusy(true);
    setError("");
    try {
      const legacySession = mode === "register" ? getDriverSession() : null;
      const session = await productApi(mode === "register" ? "/api/product/v2/driver/accounts" : "/api/product/v2/driver/session", {
        method: "POST",
        timeoutMs: 15_000,
        body: JSON.stringify({
          email,
          password,
          ...(mode === "register" ? {
            display_name: displayName,
            ...(legacySession ? {
              legacy_session_id: legacySession.session_id,
              legacy_session_token: legacySession.session_token,
            } : {}),
          } : {}),
        }),
      });
      setDriverSession(session);
      const requested = searchParams.get("next") || "/driver";
      router.replace(requested.startsWith("/driver") && !requested.startsWith("/driver/login") ? requested : "/driver");
    } catch (submitError) {
      const fallback = mode === "register"
        ? "Chưa thể tạo tài khoản. Email có thể đã được dùng hoặc mật khẩu chưa đủ 10 ký tự."
        : "Email hoặc mật khẩu chưa đúng.";
      setError(submitError instanceof Error ? submitError.message : fallback);
    } finally {
      setBusy(false);
    }
  }

  return <main className={styles.page}>
    <section className={styles.card} aria-labelledby="driver-login-title">
      <div className={styles.mark} aria-hidden="true">⚡</div>
      <span className={styles.eyebrow}>P-036 · DÀNH CHO NGƯỜI LÁI</span>
      <h1 id="driver-login-title">{mode === "login" ? "Đăng nhập tài xế" : "Tạo tài khoản tài xế"}</h1>
      <p>Lưu lịch sử yêu cầu, lựa chọn trạm và cuộc hội thoại của bạn trên cùng một tài khoản.</p>
      <div className={styles.tabs} role="tablist" aria-label="Chọn hình thức xác thực">
        <button type="button" role="tab" aria-selected={mode === "login"} onClick={() => { setMode("login"); setError(""); }}>Đăng nhập</button>
        <button type="button" role="tab" aria-selected={mode === "register"} onClick={() => { setMode("register"); setError(""); }}>Đăng ký</button>
      </div>
      <form onSubmit={submit}>
        {mode === "register" && <><label htmlFor="driver-name">Tên hiển thị</label><input id="driver-name" autoComplete="name" value={displayName} onChange={(event) => setDisplayName(event.target.value)} autoFocus /></>}
        <label htmlFor="driver-email">Email</label>
        <input id="driver-email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} autoFocus={mode === "login"} />
        <label htmlFor="driver-password">Mật khẩu</label>
        <input id="driver-password" type="password" minLength={mode === "register" ? 10 : 1} autoComplete={mode === "register" ? "new-password" : "current-password"} value={password} onChange={(event) => setPassword(event.target.value)} />
        {mode === "register" && <small className={styles.help}>Tối thiểu 10 ký tự. Mật khẩu chỉ được lưu dưới dạng băm bảo mật.</small>}
        {error && <div className={styles.error} role="alert">{error}</div>}
        <button type="submit" disabled={busy || !email || !password || (mode === "register" && !displayName)}>{busy ? "Đang xử lý…" : mode === "login" ? "Vào giao diện tài xế" : "Tạo tài khoản và tiếp tục"}</button>
      </form>
      <a href="/operator/login">Đăng nhập dành cho người điều phối</a>
    </section>
  </main>;
}

export default function DriverLoginPage() {
  return <Suspense fallback={<main className={styles.page}><section className={styles.card}>Đang mở trang đăng nhập…</section></main>}><DriverLoginForm /></Suspense>;
}
