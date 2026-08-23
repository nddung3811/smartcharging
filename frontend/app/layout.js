import "./globals.css";
import "./details.css";
import "leaflet/dist/leaflet.css";

export const metadata = { title: "P-036 | Điều phối vận hành năng lượng", description: "Demo điều phối sạc xe điện" };

export default function RootLayout({ children }) {
  return <html lang="vi"><body>{children}</body></html>;
}
