import { AppShell } from "@/components/AppShell";

export default function ApprovalLayout({ children }) {
  return <AppShell operator="auto">{children}</AppShell>;
}
