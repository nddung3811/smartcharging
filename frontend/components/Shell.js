"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { statusLabel } from "../lib/copy";

export function Shell({ role, children, onRefresh, refreshDisabled = false }) {
  const pathname = usePathname();
  const operator = role === "operator";
  const links = operator ? [["/operator", "Tổng quan"], ["/operator/stations/station-c", "Trạm sạc"], ["/operator/requests/RQ-1042", "Yêu cầu"], ["/operator/events", "Sự kiện"]] : [["/driver", "Yêu cầu sạc"]];
  return <div className={`app ${operator ? "operator-app" : "driver-app"}`}>
    <a className="skip-link" href="#main-content">Bỏ qua điều hướng</a>
    <header className="topbar">
      <Link className="brand" href={operator ? "/operator" : "/driver"} aria-label={`P-036 · ${operator ? "Operator" : "Driver"}`}>
        <span className="brand-mark" aria-hidden="true">P</span><span>P-036</span>
      </Link>
      <span className="product-name">Điều phối vận hành năng lượng</span>
      <div className="top-actions">
        {onRefresh && <button type="button" className="quiet-button" onClick={onRefresh} disabled={refreshDisabled}>Làm mới</button>}
        <nav aria-label="Chuyển giao diện">
          <Link className="role-switch" href={operator ? "/driver" : "/operator"}>
            <span className="role-label-long">{operator ? "Giao diện tài xế" : "Giao diện vận hành"}</span>
            <span className="role-label-short" aria-hidden="true">{operator ? "Tài xế" : "Vận hành"}</span>
          </Link>
        </nav>
      </div>
    </header>
    <div className="layout">
      {operator && (
        <aside className="sidebar">
          <div className="sidebar-kicker">VẬN HÀNH NĂNG LƯỢNG</div>
          <nav aria-label="Điều hướng Operator">
            {links.map(([href, label]) => (
              <Link
                aria-current={pathname === href ? "page" : undefined}
                className={pathname === href ? "nav-item active" : "nav-item"}
                href={href}
                key={href}
              >
                {label}
              </Link>
            ))}
            <div className="sidebar-rule" />
            <Link className="nav-item" href="/operator?copilot=1">Trợ lý vận hành</Link>
          </nav>
        </aside>
      )}
      <main id="main-content" className="workspace" tabIndex="-1">{children}</main>
    </div>
  </div>;
}

export function Status({ value }) { const cls = String(value || "").toLowerCase().replaceAll("_", "-"); return <span className={`status status-${cls}`}><span className="status-dot" aria-hidden="true" />{statusLabel(value)}</span>; }
export function Section({ eyebrow, title, children, className = "" }) { return <section className={`section ${className}`}><div className="section-head">{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{children}</section>; }
