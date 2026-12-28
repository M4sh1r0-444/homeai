const numberFormat = new Intl.NumberFormat('zh-CN', {
  maximumFractionDigits: 2,
  useGrouping: false,
  signDisplay: 'negative',
});

// Display only. Keep the original numbers for inputs, chart positions and API calls.
export function formatValue(value) {
  if (value == null) return '—';
  return typeof value === 'number' ? numberFormat.format(value) : String(value);
}
