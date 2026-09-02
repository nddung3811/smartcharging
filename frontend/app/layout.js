import "./globals.css";
import "./fixes.css";
import "./smartcharging.css";
import "mapbox-gl/dist/mapbox-gl.css";
import { AuthProvider } from "@/components/providers/AuthProvider";

export const metadata = {
  title: "SmartCharging",
  description: "Tìm trạm, lập lịch và theo dõi sạc xe điện thông minh.",
  icons: {
    icon: [
      {
        url: "/favicon_logo.svg",
        type: "image/svg+xml",
      },
    ],
    shortcut: "/favicon_logo.svg",
  },
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }) {
  return (
    <html lang="vi">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
