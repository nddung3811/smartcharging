const chargingRequestFormFlag = process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM;

export function isChargingRequestFormEnabled(value) {
  return value === "true";
}

export const chargingRequestFormEnabled = isChargingRequestFormEnabled(chargingRequestFormFlag);
