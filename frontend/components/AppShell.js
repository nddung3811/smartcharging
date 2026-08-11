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
  ["/notifications", "Thông báo", "●"],
  ["/profile", "Hồ sơ", "○"],
  ["/approvals", "Phê duyệt", "✓"],
];

const operatorNav = [
  ["/operator", "Điều hành", "⌂"],
  ["/operator/schedules", "Hàng đợi lịch", "◫"],
  ["/operator/chargers", "Bộ sạc", "↯"],
  ["/operator/sessions", "Phiên sạc", "◉"],
  ["/operator/energy", "Biểu giá & lưới", "≋"],
  ["/operator/telemetry", "Telemetry", "⌁"],
  ["/approvals", "Phê duyệt", "✓"],
];
const adminNav = [["/admin/users","Người dùng","♙"],["/admin/audit-logs","Audit logs","≡"]];

export function AppShell({ children, operator = false, admin = false }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const operatorView = operator === true || (operator === "auto" && ["operator", "admin"].includes(user?.role));

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (admin && user.role !== "admin") {
      router.replace(["operator"].includes(user.role) ? "/operator" : "/dashboard");
    } else if (operator === true && !["operator", "admin"].includes(user.role)) {
      router.replace("/dashboard");
    }
  }, [admin, loading, operator, router, user]);

  if (loading || !user) {
    return <div className="page-loader"><span className="spinner" />Đang tải không gian làm việc…</div>;
  }

  const nav = operatorView ? [...operatorNav, ...(user.role === "admin" ? adminNav : [])] : residentNav;
  return (
    <div className="app-shell">
      <aside className={`sidebar ${open ? "is-open" : ""}`}>
        <Link href={operatorView ? "/operator" : "/dashboard"} className="brand brand-sidebar">
          <span className="brand-mark">V</span>
          <span>VOLT<span>FLOW</span></span>
        </Link>
        <div className="side-label">{operatorView ? "TRUNG TÂM ĐIỀU HÀNH" : "KHÔNG GIAN CỦA BẠN"}</div>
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
          {operatorView && <Link className="switch-space" href="/dashboard">Chuyển sang Resident view →</Link>}
          {!operatorView && ["operator", "admin"].includes(user.role) && <Link className="switch-space" href="/operator">Mở Operator view →</Link>}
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
