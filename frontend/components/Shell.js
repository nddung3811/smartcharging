"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function Shell({ role, children, onRefresh }) {
  const pathname = usePathname();
  const operator = role === "operator";
  const links = operator ? [["/operator", "Overview"], ["/operator/stations/station-c", "Stations"], ["/operator/requests/RQ-1042", "Requests"], ["/operator/events", "Events"]] : [["/driver", "Charging request"]];
  return <div className={`app ${operator ? "operator-app" : "driver-app"}`}>
    <header className="topbar"><Link className="brand" href={operator ? "/operator" : "/driver"}><span className="brand-mark">P</span><span>P-036</span></Link><span className="product-name">Precision Energy Operations</span><div className="top-actions"><button className="quiet-button" onClick={onRefresh}>Refresh</button><Link className="role-switch" href={operator ? "/driver" : "/operator"}>{operator ? "Driver view" : "Operator view"}</Link></div></header>
    <div className="layout">{operator && <aside className="sidebar"><div className="sidebar-kicker">ENERGY OPERATIONS</div>{links.map(([href, label]) => <Link className={pathname === href ? "nav-item active" : "nav-item"} href={href} key={href}>{label}</Link>)}<div className="sidebar-rule" /><Link className="nav-item" href="/operator?copilot=1">Operations Copilot</Link></aside>}<main className="workspace">{children}</main></div>
  </div>;
}

export function Status({ value }) { const cls = String(value || "").toLowerCase().replaceAll("_", "-"); return <span className={`status status-${cls}`}><span className="status-dot" />{value}</span>; }
export function Section({ eyebrow, title, children, className = "" }) { return <section className={`section ${className}`}><div className="section-head">{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{children}</section>; }
