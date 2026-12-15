import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readingState} from '../static/dashboard-state.mjs';

const now = Date.parse('2026-11-29T14:00:30Z');
const device = {
  enabled: true, last_sensor_status: 'ok', warning: true,
  last_received_at: '2026-11-29T14:00:01Z'
};

test('verouderde meting kan geen actuele waarschuwing tonen', () => {
  assert.equal(readingState(device, now), 'warning');
  assert.equal(readingState({...device, last_received_at: '2026-11-29T14:00:00Z'}, now), 'stale');
});

test('onderscheidt sensorfout, uitgeschakelde meter en ontbrekende meting', () => {
  assert.equal(readingState({...device, last_sensor_status: 'error', last_sensor_at: '2026-11-29T14:00:25Z'}, now), 'sensor-error');
  assert.equal(readingState({...device, last_sensor_status: 'error', last_sensor_at: '2026-11-29T14:00:00Z'}, now), 'stale');
  assert.equal(readingState({...device, enabled: false}, now), 'disabled');
  assert.equal(readingState({...device, last_received_at: null}, now), 'waiting');
  assert.equal(readingState({...device, warning: false}, now), 'live');
});
