export function readingState(device, now = Date.now()) {
  if (!device.enabled) return 'disabled';
  const failed = device.last_sensor_status === 'error';
  const signal = failed ? device.last_sensor_at : device.last_received_at;
  if (!signal) return 'waiting';
  const age = now - Date.parse(signal);
  if (!Number.isFinite(age) || age >= 30_000) return 'stale';
  if (failed) return 'sensor-error';
  return device.warning ? 'warning' : 'live';
}
