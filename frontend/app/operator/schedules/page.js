import { redirect } from "next/navigation";

export default function LegacySchedulesPage() {
  redirect("/operator/sessions");
}
