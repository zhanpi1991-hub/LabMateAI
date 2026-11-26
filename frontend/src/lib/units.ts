// Mirrors infer_unit() in backend/app/services/model_service.py: a reading aid, never a conversion.
const SUFFIXES: Record<string, string> = {
  seconds: 's', second: 's', sec: 's', s: 's', ms: 'ms', minutes: 'min', min: 'min', hours: 'h', h: 'h', days: 'd',
  celsius: '°C', kelvin: 'K', fahrenheit: '°F', m: 'm', cm: 'cm', mm: 'mm', km: 'km', kg: 'kg', g: 'g', grams: 'g',
  mg: 'mg', ml: 'mL', pa: 'Pa', kpa: 'kPa', volts: 'V', ph: 'pH',
}

/** "temperature_celsius" -> "Temperature (°C)". Names without a recognised unit suffix are left unchanged. */
export function axisTitle(column: string): string {
  const parts = column.split(/[_\s]+/).filter(Boolean)
  const unit = parts.length > 1 ? SUFFIXES[parts[parts.length - 1].toLowerCase()] : undefined
  if (!unit) return column
  const name = parts.slice(0, -1).join(' ')
  return `${name.charAt(0).toUpperCase()}${name.slice(1)} (${unit})`
}
