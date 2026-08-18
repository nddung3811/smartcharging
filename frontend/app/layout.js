import "./globals.css";
import "./fixes.css";
import "./smartcharging.css";
import "mapbox-gl/dist/mapbox-gl.css";
import { AuthProvider } from "@/components/providers/AuthProvider";

export const metadata = {
  title: "SmartCharging",
  description: "Tìm trạm, lập lịch và theo dõi sạc xe điện thông minh.",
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
