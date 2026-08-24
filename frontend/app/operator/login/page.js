"use client";

import { useSearchParams, useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { productApi, setOperatorToken } from "../../../lib/api";
import styles from "./page.module.css";

function OperatorLoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [username, setUsername] = useState("operator@p036.local");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    if (!username || !password || busy) return;
    setBusy(true);
    setError("");
    try {
      const session = await productApi("/api/product/v2/operator/session", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      setOperatorToken(session.access_token);
      const requested = searchParams.get("next") || "/operator/requests";
      router.replace(requested.startsWith("/operator/") && !requested.startsWith("/operator/login") ? requested : "/operator/requests");
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : "Không thể đăng nhập lúc này.");
    } finally {
      setBusy(false);
    }
  }

  return <main className={styles.page}>
    <section className={styles.card} aria-labelledby="operator-login-title">
      <div className={styles.mark} aria-hidden="true">⚡</div>
      <span className={styles.eyebrow}>P-036 · TRUNG TÂM VẬN HÀNH</span>
      <h1 id="operator-login-title">Đăng nhập điều phối</h1>
      <p>Dùng mật khẩu vận hành do quản trị viên cung cấp. Phiên đăng nhập chỉ được giữ trong tab trình duyệt này.</p>
      <form onSubmit={submit}>
        <label htmlFor="operator-username">Tài khoản vận hành</label>
        <input id="operator-username" type="email" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} autoFocus />
        <label htmlFor="operator-password">Mật khẩu vận hành</label>
        <input id="operator-password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
        {error && <div className={styles.error} role="alert">Thông tin đăng nhập chưa đúng hoặc dịch vụ đang gián đoạn.</div>}
        <button type="submit" disabled={busy || !username || !password}>{busy ? "Đang xác thực…" : "Vào trung tâm điều phối"}</button>
      </form>
      <a href="/driver/login">Quay lại đăng nhập tài xế</a>
    </section>
  </main>;
}

export default function OperatorLoginPage() {
  return <Suspense fallback={<main className={styles.page}><section className={styles.card}>Đang mở trang đăng nhập…</section></main>}><OperatorLoginForm /></Suspense>;
}
