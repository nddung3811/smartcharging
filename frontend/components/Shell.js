"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { statusLabel } from "../lib/copy";

export function Shell({ role, children, onRefresh }) {
  const pathname = usePathname();
  const operator = role === "operator";
  const links = operator ? [["/operator", "Tổng quan"], ["/operator/stations/station-c", "Trạm sạc"], ["/operator/requests/RQ-1042", "Yêu cầu"], ["/operator/events", "Sự kiện"]] : [["/driver", "Yêu cầu sạc"]];
  return <div className={`app ${operator ? "operator-app" : "driver-app"}`}>
    <header className="topbar"><Link className="brand" href={operator ? "/operator" : "/driver"}><span className="brand-mark">P</span><span>P-036</span></Link><span className="product-name">Điều phối vận hành năng lượng</span><div className="top-actions"><button className="quiet-button" onClick={onRefresh}>Làm mới</button><Link className="role-switch" href={operator ? "/driver" : "/operator"}>{operator ? "Giao diện tài xế" : "Giao diện vận hành"}</Link></div></header>
    <div className="layout">{operator && <aside className="sidebar"><div className="sidebar-kicker">VẬN HÀNH NĂNG LƯỢNG</div>{links.map(([href, label]) => <Link className={pathname === href ? "nav-item active" : "nav-item"} href={href} key={href}>{label}</Link>)}<div className="sidebar-rule" /><Link className="nav-item" href="/operator?copilot=1">Trợ lý vận hành</Link></aside>}<main className="workspace">{children}</main></div>
  </div>;
}

export function Status({ value }) { const cls = String(value || "").toLowerCase().replaceAll("_", "-"); return <span className={`status status-${cls}`}><span className="status-dot" />{statusLabel(value)}</span>; }
export function Section({ eyebrow, title, children, className = "" }) { return <section className={`section ${className}`}><div className="section-head">{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{children}</section>; }
