"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { ChatWidget } from "@/components/chat/ChatWidget";
import { NotificationCenter } from "@/components/NotificationCenter";
import { BrandLogo } from "@/components/BrandLogo";
import { NavIcon } from "@/components/Icons";
import { VehicleSwitcher } from "@/components/VehicleSwitcher";
import { MobileBottomNav } from "@/components/MobileBottomNav";
import { locationFromPosition, preferLocation } from "@/lib/location";
import { userRoleLabel } from "@/lib/format";

const residentNav = [
  { href: "/dashboard", label: "Bản đồ", icon: "map" },
  { href: "/dashboard/vehicles", label: "Xe", icon: "car" },
  { href: "/dashboard/charging", label: "Sạc", icon: "bolt" },
  { href: "/notifications", label: "Thông báo", icon: "bell", notification: true },
  { href: "/profile", label: "Hồ sơ", icon: "user" },
];

const operatorNav = [
  { href: "/operator", label: "Điều hành", icon: "dashboard" },
  { href: "/operator/stations", label: "Trạm", icon: "map" },
  { href: "/operator/sessions", label: "Phiên sạc", icon: "bolt" },
  { href: "/operator/telemetry", label: "Telemetry", icon: "activity" },
];

const adminNav = [
  { href: "/admin/users", label: "Người dùng", icon: "users" },
  { href: "/admin/audit-logs", label: "Nhật ký", icon: "list" },
];

export function AppShell({ children, operator = false, admin = false }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, signOut } = useAuth();
  const [chatOpen, setChatOpen] = useState(false);
  const [chatConversationId, setChatConversationId] = useState(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const accountMenuRef = useRef(null);
  const accountTriggerRef = useRef(null);
  const operatorView = operator === true || (
    operator === "auto" && ["operator", "admin"].includes(user?.role)
  );
  const mapMode = !operatorView && pathname === "/dashboard";
  const homeMode = !operatorView && pathname === "/dashboard/home";
  const chargingMode = !operatorView && pathname === "/dashboard/charging";

  useEffect(() => {
    setSidebarCollapsed(localStorage.getItem("smartcharging:sidebar-collapsed") === "1");
  }, []);

  useEffect(() => {
    if (!accountMenuOpen) return undefined;
    const closeOnOutsidePress = (event) => {
      if (!accountMenuRef.current?.contains(event.target)) setAccountMenuOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key !== "Escape") return;
      setAccountMenuOpen(false);
      accountTriggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", closeOnOutsidePress);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsidePress);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [accountMenuOpen]);

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (admin && user.role !== "admin") {
      router.replace(user.role === "operator" ? "/operator" : "/dashboard");
    } else if (operator === true && !["operator", "admin"].includes(user.role)) {
      router.replace("/dashboard");
    }
  }, [admin, loading, operator, router, user]);

  const openChat = useCallback((conversationId = null) => {
    setChatConversationId(conversationId);
    setChatOpen(true);
  }, []);

  useEffect(() => {
    if (operatorView) return undefined;
    const params = new URLSearchParams(window.location.search);
    if (params.get("chat") === "1") {
      openChat(params.get("conversation_id"));
    }
    const handler = (event) => openChat(event.detail?.conversationId || null);
    window.addEventListener("smartcharging:open-chat", handler);
    return () => window.removeEventListener("smartcharging:open-chat", handler);
  }, [openChat, operatorView, pathname]);

  useEffect(() => {
    if (operatorView) return undefined;
    const handler = () => setChatOpen(true);
    window.addEventListener("smartcharging:station-confirmed", handler);
    return () => window.removeEventListener("smartcharging:station-confirmed", handler);
  }, [operatorView]);

  useEffect(() => {
    if (operatorView || !user?.id) return undefined;
    let cancelled = false;
    const markLocationUnavailable = () => {
      localStorage.removeItem("smartcharging:last-location");
      localStorage.setItem("smartcharging:location-denied", "1");
      window.dispatchEvent(new Event("smartcharging:location-denied"));
    };
    if (!navigator.geolocation) {
      markLocationUnavailable();
      return undefined;
    }

    async function locateResident() {
      const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
      if (stored?.latitude != null && stored?.longitude != null) {
        window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: stored }));
      }
      try {
        if (navigator.permissions?.query) {
          const permission = await navigator.permissions.query({ name: "geolocation" });
          if (cancelled) return;
          if (permission.state === "denied") {
            markLocationUnavailable();
            return;
          }
        }
      } catch {
        // Fall back to getCurrentPosition when Permissions API is unavailable.
      }
      navigator.geolocation.getCurrentPosition(
        (position) => {
          if (cancelled) return;
          const location = preferLocation(stored, locationFromPosition(position));
          if (!location) return;
          localStorage.setItem("smartcharging:last-location", JSON.stringify(location));
          localStorage.removeItem("smartcharging:location-denied");
          window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: location }));
        },
        (error) => {
          if (!cancelled && error.code === error.PERMISSION_DENIED) markLocationUnavailable();
        },
        { enableHighAccuracy: true, maximumAge: 30_000, timeout: 12_000 },
      );
    }

    locateResident();
    return () => { cancelled = true; };
  }, [operatorView, user?.id]);

  const nav = useMemo(
    () => operatorView
      ? [...operatorNav, ...(user?.role === "admin" ? adminNav : [])]
      : residentNav,
    [operatorView, user?.role],
  );

  if (loading || !user) {
    return <div className="page-loader"><span className="spinner" />Đang tải…</div>;
  }

  return (
    <div className={`app-shell${sidebarCollapsed ? " sidebar-collapsed" : ""}${mapMode ? " map-mode" : ""}${homeMode ? " home-mode" : ""}${chargingMode ? " charging-mode" : ""}`}>
      <aside className="sidebar">
        <div className="sidebar-head">
          <Link href={operatorView ? "/operator" : "/dashboard"} className="brand brand-sidebar">
            <BrandLogo className="app-brand-logo" /><span>SmartCharging</span>
          </Link>
          <button
            type="button"
            className={`sidebar-collapse-button${sidebarCollapsed ? " is-logo" : ""}`}
            aria-label={sidebarCollapsed ? "Mở rộng thanh điều hướng" : "Thu gọn thanh điều hướng"}
            title={sidebarCollapsed ? "Mở rộng" : "Thu gọn"}
            onClick={() => setSidebarCollapsed((current) => {
              const next = !current;
              localStorage.setItem("smartcharging:sidebar-collapsed", next ? "1" : "0");
              return next;
            })}
          >
            {sidebarCollapsed ? <BrandLogo className="app-brand-logo" /> : <NavIcon name="panelCollapse" />}
          </button>
        </div>
        <div className="side-label">{operatorView ? "VẬN HÀNH HỆ THỐNG" : "DÀNH CHO CƯ DÂN"}</div>
        <nav aria-label="Điều hướng chính">
          {nav.map((item) => <NavLink key={item.href} item={item} pathname={pathname} unreadCount={unreadCount} />)}
        </nav>
        <div className="sidebar-bottom">
          {operatorView && <Link className="switch-space" href="/dashboard">Chuyển sang giao diện cư dân</Link>}
          {!operatorView && ["operator", "admin"].includes(user.role) && <Link className="switch-space" href="/operator">Mở trung tâm điều hành</Link>}
          <div className="user-card">
            <span className="avatar">{(user.full_name || user.email)[0].toUpperCase()}</span>
            <span><strong>{user.full_name || "Người dùng"}</strong><small>{userRoleLabel(user.role)}</small></span>
            <button className="icon-button" onClick={signOut} title="Đăng xuất" aria-label="Đăng xuất"><NavIcon name="logout" /></button>
          </div>
        </div>
      </aside>

      <div className="app-main">
        <header className="mobile-header">
          <Link href={operatorView ? "/operator" : "/dashboard/home"} className="brand"><BrandLogo className="app-brand-logo" /><span>SmartCharging</span></Link>
          <div className="mobile-header-actions">
            {!operatorView && (
              <Link href="/notifications" className="mobile-notification-button" aria-label={unreadCount > 0 ? `Thông báo, ${unreadCount} chưa đọc` : "Thông báo"}>
                <span aria-hidden="true" />
                {unreadCount > 0 && <i>{unreadCount > 9 ? "9+" : unreadCount}</i>}
              </Link>
            )}
            <div className="mobile-account" ref={accountMenuRef}>
            <button
              ref={accountTriggerRef}
              type="button"
              className="mobile-avatar mobile-account-trigger"
              aria-label={accountMenuOpen ? "Đóng menu tài khoản" : "Mở menu tài khoản"}
              aria-expanded={accountMenuOpen}
              aria-controls="mobile-account-menu"
              onClick={() => setAccountMenuOpen((open) => !open)}
            >
              {(user.full_name || user.email)[0].toUpperCase()}
            </button>
            {accountMenuOpen && (
              <div id="mobile-account-menu" className="mobile-account-menu" aria-label="Tài khoản">
                <div className="mobile-account-summary">
                  <span className="avatar">{(user.full_name || user.email)[0].toUpperCase()}</span>
                  <span><strong>{user.full_name || "Người dùng"}</strong><small>{userRoleLabel(user.role)}</small></span>
                </div>
                <nav aria-label="Tùy chọn tài khoản">
                  <Link href="/profile" onClick={() => setAccountMenuOpen(false)}><NavIcon name="user" /><span>Hồ sơ</span></Link>
                  {operatorView && (
                    <Link href="/dashboard/home" onClick={() => setAccountMenuOpen(false)}><NavIcon name="map" /><span>Chuyển sang giao diện cư dân</span></Link>
                  )}
                  {!operatorView && ["operator", "admin"].includes(user.role) && (
                    <Link href="/operator" onClick={() => setAccountMenuOpen(false)}><NavIcon name="dashboard" /><span>Mở trung tâm điều hành</span></Link>
                  )}
                </nav>
                <button type="button" className="mobile-account-signout" onClick={() => {
                  setAccountMenuOpen(false);
                  signOut();
                }}>
                  <NavIcon name="logout" /><span>Đăng xuất</span>
                </button>
              </div>
            )}
            </div>
          </div>
        </header>
        <main>{children}</main>
      </div>

      {operatorView ? (
        <nav className="mobile-bottom-nav operator-mobile-bottom-nav" aria-label="Điều hướng di động">
          {nav.map((item) => <NavLink key={item.href} item={item} pathname={pathname} unreadCount={unreadCount} mobile />)}
        </nav>
      ) : (
        <MobileBottomNav
          pathname={pathname}
          assistantOpen={chatOpen}
          onAssistant={() => setChatOpen((value) => !value)}
        />
      )}

      {!operatorView && (
        <>
          <VehicleSwitcher enabled={Boolean(user?.id)} />
          <button type="button" className={`chat-fab${chatOpen ? " is-open" : ""}`} onClick={() => {
            if (chatOpen) {
              localStorage.removeItem("smartcharging:agent-stations");
              window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: { stationIds: [], focusId: null } }));
            }
            setChatOpen((value) => !value);
          }} aria-label={chatOpen ? "Thu nhỏ trợ lý" : "Mở trợ lý sạc"}>
            <NavIcon name={chatOpen ? "close" : "chat"} />
          </button>
          <ChatWidget open={chatOpen} conversationId={chatConversationId} onClose={() => setChatOpen(false)} />
          <NotificationCenter onUnreadChange={setUnreadCount} onOpenChat={openChat} />
        </>
      )}
    </div>
  );
}

function NavLink({ item, pathname, unreadCount, mobile = false }) {
  const active = item.href === pathname || (
    !["/dashboard", "/operator"].includes(item.href) && pathname.startsWith(item.href)
  );
  return (
    <Link href={item.href} className={`nav-link${active ? " active" : ""}${mobile ? " mobile-nav-link" : ""}`}>
      <span className="nav-icon-wrap"><NavIcon name={item.icon} />{item.notification && unreadCount > 0 && <i className="notification-dot" />}</span>
      <span>{item.label}</span>
    </Link>
  );
}
