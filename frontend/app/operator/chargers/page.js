import { redirect } from "next/navigation";

export default function LegacyChargersPage() {
  redirect("/operator/stations");
}
