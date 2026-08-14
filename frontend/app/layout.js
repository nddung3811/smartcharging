import "./globals.css";
import "./fixes.css";
import "mapbox-gl/dist/mapbox-gl.css";
import { AuthProvider } from "@/components/providers/AuthProvider";

export const metadata = {
  title: "VoltFlow — Smart EV Charging",
  description: "Điều phối sạc xe điện thông minh cho đô thị hiện đại.",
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
