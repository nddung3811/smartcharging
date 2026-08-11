"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";

const residentNav = [
  ["/dashboard", "Tổng quan", "⌂"],
  ["/dashboard/vehicles", "Xe của tôi", "◇"],
  ["/dashboard/charging", "Yêu cầu & lịch", "↯"],
  ["/chat", "AI Assistant", "✦"],
  ["/approvals", "Phê duyệt", "✓"],
];

const operatorNav = [
  ["/operator", "Điều hành", "⌂"],
  ["/operator/chargers", "Bộ sạc", "↯"],
  ["/operator/sessions", "Phiên sạc", "◉"],
  ["/approvals", "Phê duyệt", "✓"],
];

export function AppShell({ children, operator = false }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, signOut } = useAuth();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (operator && !["operator", "admin"].includes(user.role)) {
      router.replace("/dashboard");
    }
  }, [loading, operator, router, user]);

  if (loading || !user) {
    return <div className="page-loader"><span className="spinner" />Đang tải không gian làm việc…</div>;
  }

  const nav = operator ? operatorNav : residentNav;
  return (
    <div className="app-shell">
      <aside className={`sidebar ${open ? "is-open" : ""}`}>
        <Link href={operator ? "/operator" : "/dashboard"} className="brand brand-sidebar">
          <span className="brand-mark">V</span>
          <span>VOLT<span>FLOW</span></span>
        </Link>
        <div className="side-label">{operator ? "TRUNG TÂM ĐIỀU HÀNH" : "KHÔNG GIAN CỦA BẠN"}</div>
        <nav aria-label="Điều hướng chính">
          {nav.map(([href, label, icon]) => {
            const active = href === pathname || (href !== "/dashboard" && href !== "/operator" && pathname.startsWith(href));
            return (
              <Link key={href} href={href} className={`nav-link ${active ? "active" : ""}`} onClick={() => setOpen(false)}>
                <span className="nav-icon">{icon}</span>{label}
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          {operator && <Link className="switch-space" href="/dashboard">Chuyển sang Resident view →</Link>}
          {!operator && ["operator", "admin"].includes(user.role) && <Link className="switch-space" href="/operator">Mở Operator view →</Link>}
          <div className="user-card">
            <span className="avatar">{(user.full_name || user.email)[0].toUpperCase()}</span>
            <span><strong>{user.full_name || "EV User"}</strong><small>{user.role}</small></span>
            <button className="icon-button" onClick={signOut} title="Đăng xuất" aria-label="Đăng xuất">↗</button>
          </div>
        </div>
      </aside>
      <div className="app-main">
        <header className="mobile-header">
          <button className="icon-button" onClick={() => setOpen((value) => !value)} aria-label="Mở menu">☰</button>
          <span className="brand"><span className="brand-mark">V</span> VOLTFLOW</span>
        </header>
        <main>{children}</main>
      </div>
      {open && <button className="scrim" onClick={() => setOpen(false)} aria-label="Đóng menu" />}
    </div>
  );
}
