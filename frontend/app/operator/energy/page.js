import { redirect } from "next/navigation";

export default function LegacyEnergyPage() {
  redirect("/operator/stations");
}
