"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { statusLabel } from "../lib/copy";
import { clearOperatorToken, getOperatorToken } from "../lib/api";
import { clearDriverSession, driverSessionApi, getDriverSession } from "../lib/driver-session";

const NAV_ITEMS = {
  operator: [
    ["/operator/requests", "Yêu cầu", "request"],
    ["/operator/stations", "Trạm sạc", "station"],
    ["/operator/events", "Sự kiện", "events"],
  ],
  driver: [["/driver", "Yêu cầu sạc", "charge"]],
};

function Icon({ name }) {
  const paths = {
    dashboard: <><path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" /></>,
    station: <><path d="M7 21V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v16" /><path d="M5 21h15M10 7h5v4h-5zM18 8h1.2a2 2 0 0 1 2 2v4.5a1.5 1.5 0 0 1-3 0V12" /></>,
    request: <><path d="M6 3h12a2 2 0 0 1 2 2v16l-4-2-4 2-4-2-4 2V5a2 2 0 0 1 2-2Z" /><path d="M8 8h8M8 12h6" /></>,
    events: <><path d="M12 22a9 9 0 1 0-9-9" /><path d="M3 4v6h6M12 7v6l4 2" /></>,
    charge: <><path d="M13 2 5 14h7l-1 8 8-12h-7z" /></>,
    assistant: <><path d="M12 3a8 8 0 0 0-8 8c0 2.3 1 4.4 2.7 5.9L6 21l4.1-2.2c.6.1 1.2.2 1.9.2a8 8 0 0 0 0-16Z" /><path d="M9 11h.01M12 11h.01M15 11h.01" /></>,
    refresh: <><path d="M20 6v5h-5" /><path d="M18.5 15a7 7 0 1 1 .8-7.8L20 11" /></>,
    switch: <><path d="M7 7h11l-3-3M17 17H6l3 3" /></>,
  };
  return <svg className="ui-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}

export function Shell({ role, children, onRefresh, refreshDisabled = false }) {
  const pathname = usePathname();
  const operator = role === "operator";
  const links = operator ? NAV_ITEMS.operator : NAV_ITEMS.driver;
  const [canLogout, setCanLogout] = useState(false);
  const [accountLabel, setAccountLabel] = useState("");
  useEffect(() => {
    const authenticated = operator ? Boolean(getOperatorToken()) : Boolean(getDriverSession());
    setCanLogout(authenticated);
    if (!authenticated) return;
    if (operator) {
      setAccountLabel("Người điều phối");
      return;
    }
    driverSessionApi("/api/product/v2/driver/me")
      .then((account) => setAccountLabel(account.display_name || account.email || "Tài xế"))
      .catch(() => setAccountLabel("Tài xế"));
  }, [operator]);
  return <div className={`app ${operator ? "operator-app" : "driver-app"}`}>
    <a className="skip-link" href="#main-content">Bỏ qua điều hướng</a>
    <header className="topbar">
      <Link className="brand" href={operator ? "/operator" : "/driver"} aria-label={`P-036 · ${operator ? "Người vận hành" : "Người lái"}`}>
        <span className="brand-mark" aria-hidden="true"><Icon name="charge" /></span>
        <span className="brand-copy"><strong>P-036</strong><small>EV ENERGY</small></span>
      </Link>
      <span className="product-name"><i aria-hidden="true" />Điều phối vận hành năng lượng</span>
      <div className="top-actions">
        <span className="live-indicator"><i aria-hidden="true" />Dữ liệu đã lưu</span>
        {canLogout && <span className="account-chip" title={accountLabel}>{accountLabel}</span>}
        {onRefresh && <button type="button" className="quiet-button" onClick={onRefresh} disabled={refreshDisabled}><Icon name="refresh" /><span>Làm mới</span></button>}
        {canLogout && <button type="button" className="quiet-button" onClick={() => { if (operator) clearOperatorToken(); else clearDriverSession(); window.location.assign(operator ? "/operator/login" : "/driver/login"); }}><span>Đăng xuất</span></button>}
        <nav aria-label="Chuyển giao diện">
          <Link className="role-switch" href={operator ? "/driver/login" : "/operator/login"}>
            <Icon name="switch" />
            <span className="role-label-long">{operator ? "Giao diện tài xế" : "Giao diện vận hành"}</span>
            <span className="role-label-short" aria-hidden="true">{operator ? "Tài xế" : "Vận hành"}</span>
          </Link>
        </nav>
      </div>
    </header>
    <div className="layout">
      {operator && (
        <aside className="sidebar">
          <div className="sidebar-kicker">TRUNG TÂM VẬN HÀNH</div>
          <nav aria-label="Điều hướng người vận hành">
            {links.map(([href, label, icon]) => (
              <Link
                aria-current={pathname === href || (href !== "/operator" && pathname.startsWith(`${href}/`)) ? "page" : undefined}
                className={pathname === href || (href !== "/operator" && pathname.startsWith(`${href}/`)) ? "nav-item active" : "nav-item"}
                href={href}
                key={href}
              >
                <Icon name={icon} /><span>{label}</span>
              </Link>
            ))}
          </nav>
          <div className="sidebar-foot"><span><i aria-hidden="true" />Dữ liệu vận hành đã lưu</span><small>So sánh chính sách dùng cùng dữ liệu của yêu cầu đang chọn</small></div>
        </aside>
      )}
      <main id="main-content" className="workspace" tabIndex="-1">{children}</main>
    </div>
  </div>;
}

export function Status({ value }) { const cls = String(value || "").toLowerCase().replaceAll("_", "-"); return <span className={`status status-${cls}`}><span className="status-dot" aria-hidden="true" />{statusLabel(value)}</span>; }
export function Section({ eyebrow, title, children, className = "" }) { return <section className={`section ${className}`}><div className="section-head">{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{children}</section>; }
