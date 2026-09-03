import Link from "next/link";
import { NavIcon } from "@/components/Icons";

const items = [
  { href: "/dashboard/home", label: "Trang chủ", icon: "home" },
  { href: "/dashboard", label: "Bản đồ", icon: "map", exact: true },
  { href: "/dashboard/vehicles", label: "Xe", icon: "car" },
  { href: "/dashboard/charging", label: "Sạc", icon: "bolt" },
];

function isActive(item, pathname) {
  if (item.exact) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

export function MobileBottomNav({ pathname, keyboardOpen = false }) {
  return (
    <nav
      className="mobile-bottom-nav"
      data-keyboard-open={keyboardOpen ? "true" : "false"}
      aria-hidden={keyboardOpen ? "true" : undefined}
      inert={keyboardOpen ? "" : undefined}
      aria-label="Điều hướng chính trên di động"
    >
      {items.map((item) => {
        const active = isActive(item, pathname);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`nav-link${active ? " active" : ""}`}
            aria-current={active ? "page" : undefined}
          >
            <span className="nav-icon-wrap"><NavIcon name={item.icon} /></span>
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
