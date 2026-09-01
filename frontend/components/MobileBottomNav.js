import Link from "next/link";

const items = [
  { href: "/dashboard/home", label: "Trang chủ", icon: "home" },
  { href: "/dashboard", label: "Trạm", icon: "station", exact: true },
  { href: "/chat", label: "Trợ lý", icon: "assistant", assistant: true },
  { href: "/dashboard/charging", label: "Sạc", icon: "charge" },
  { href: "/profile", label: "Hồ sơ", icon: "profile" },
];

function isActive(item, pathname, assistantOpen) {
  if (item.assistant) return assistantOpen || pathname === "/chat";
  if (item.exact) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

export function MobileBottomNav({ pathname, assistantOpen, onAssistant }) {
  return (
    <nav className="mobile-bottom-nav" aria-label="Điều hướng chính trên di động">
      {items.map((item) => {
        const active = isActive(item, pathname, assistantOpen);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`mobile-nav-item${active ? " active" : ""}${item.assistant ? " mobile-nav-assistant" : ""}`}
            aria-current={active ? "page" : undefined}
            onClick={item.assistant ? (event) => {
              event.preventDefault();
              onAssistant();
            } : undefined}
          >
            <span className={`mobile-nav-symbol mobile-nav-symbol-${item.icon}`} aria-hidden="true" />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
