const LICENSE_PLATE_PATTERN = /^\d{2}[A-Z]-\d{3}\.\d{2}$/;

export function formatLicensePlateInput(value = "") {
  const source = String(value).toUpperCase().replace(/[^0-9A-Z]/g, "");
  let compact = "";
  for (const character of source) {
    const position = compact.length;
    const acceptsCharacter = position === 2
      ? /[A-Z]/.test(character)
      : /\d/.test(character);
    if (!acceptsCharacter) continue;
    compact += character;
    if (compact.length === 8) break;
  }
  if (compact.length <= 2) return compact;
  if (compact.length <= 5) return `${compact.slice(0, 3)}-${compact.slice(3)}`;
  return `${compact.slice(0, 3)}-${compact.slice(3, 6)}.${compact.slice(6)}`;
}

export function licensePlateHint(value = "") {
  const compact = String(value).replace(/[-.]/g, "");
  if (compact.length === 2) return "Ký tự tiếp theo cần là chữ cái.";
  return "";
}

export function isValidLicensePlate(value = "") {
  return LICENSE_PLATE_PATTERN.test(String(value));
}
