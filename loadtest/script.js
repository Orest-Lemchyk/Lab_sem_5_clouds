
import http from 'k6/http';
import { check, sleep, fail } from 'k6';

const BASE_URL = (__ENV.BASE_URL || 'http://localhost:8000').replace(/\/$/, '');
const VUS = parseInt(__ENV.VUS || '60', 10);
const RAMP_UP = __ENV.RAMP_UP || '3m';
const HOLD = __ENV.HOLD || '5m';
const RAMP_DOWN = __ENV.RAMP_DOWN || '2m';
const THINK_TIME = parseFloat(__ENV.THINK_TIME || '0.2');
const PROFILE = __ENV.PROFILE || 'full';

const STAGES = {
  full: [
    { duration: RAMP_UP, target: VUS },
    { duration: HOLD, target: VUS },
    { duration: RAMP_DOWN, target: 0 },
  ],
  smoke: [
    { duration: '10s', target: 2 },
    { duration: '10s', target: 2 },
    { duration: '5s', target: 0 },
  ],
};

export const options = {
  scenarios: {
    users: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: STAGES[PROFILE] || STAGES.full,
      gracefulRampDown: '30s',
      gracefulStop: '30s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
    'http_req_duration{name:POST_songs}': ['p(95)<2000'],
    'http_req_duration{name:GET_songs}': ['p(95)<2000'],
    'http_req_duration{name:GET_song}': ['p(95)<2000'],
    'http_req_duration{name:GET_artist}': ['p(95)<2000'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

const JSON_HEADERS = { headers: { 'Content-Type': 'application/json' } };

function rnd(n) {
  return Math.floor(Math.random() * n);
}

function pause() {
  sleep(THINK_TIME * (0.5 + Math.random()));
}

export function setup() {
  const artistIds = [];
  for (let i = 0; i < 5; i++) {
    const res = http.post(
      `${BASE_URL}/artists`,
      JSON.stringify({ name: `LoadTest Artist ${i}`, nickname: `lt${i}` }),
      { ...JSON_HEADERS, tags: { name: 'SETUP_artist' } },
    );
    if (res.status !== 201) {
      fail(`setup: не вдалося створити артиста (${res.status}) — перевірте BASE_URL=${BASE_URL}`);
    }
    artistIds.push(res.json('artist_id'));
  }
  return { artistIds };
}

export default function (data) {
  const artistId = data.artistIds[rnd(data.artistIds.length)];

  const created = http.post(
    `${BASE_URL}/songs`,
    JSON.stringify({
      title: `Song ${__VU}-${__ITER}`,
      duration_sec: 120 + rnd(240),
      release_year: 2000 + rnd(25),
      artist_ids: [artistId],
    }),
    { ...JSON_HEADERS, tags: { name: 'POST_songs' } },
  );
  const createdOk = check(created, { 'POST /songs -> 201': (r) => r.status === 201 });
  if (!createdOk) {
    sleep(1);
    return;
  }
  const songId = created.json('song_id');
  pause();

  for (let i = 0; i < 3; i++) {
    const list = http.get(`${BASE_URL}/songs?limit=20&offset=${i * 20}`, {
      tags: { name: 'GET_songs' },
    });
    check(list, { 'GET /songs -> 200': (r) => r.status === 200 });
    pause();

    const song = http.get(`${BASE_URL}/songs/${songId}`, { tags: { name: 'GET_song' } });
    check(song, {
      'GET /songs/{id} -> 200': (r) => r.status === 200,
      'щойно створена пісня читається': (r) => r.status === 200 && r.json('song_id') === songId,
    });
    pause();

    const artist = http.get(`${BASE_URL}/artists/${artistId}`, { tags: { name: 'GET_artist' } });
    check(artist, { 'GET /artists/{id} -> 200': (r) => r.status === 200 });
    pause();
  }
}

function ms(v) {
  return v === undefined ? 'n/a' : `${v.toFixed(1)} ms`;
}

function trendRow(label, m) {
  if (!m) return `| ${label} | — | — | — | — |`;
  const v = m.values;
  return `| ${label} | ${ms(v.med)} | ${ms(v['p(95)'])} | ${ms(v['p(99)'])} | ${ms(v.max)} |`;
}

export function handleSummary(data) {
  const m = data.metrics;
  const total = m.http_reqs.values.count;
  const rps = m.http_reqs.values.rate;
  const failedRate = m.http_req_failed ? m.http_req_failed.values.rate : 0;
  const checks = m.checks ? m.checks.values : { passes: 0, fails: 0 };
  const testSec = data.state.testRunDurationMs / 1000;

  const text = [
    `# Підсумок навантажувального тесту`,
    ``,
    `- Адреса: ${BASE_URL}`,
    `- Профіль: ${PROFILE}, N = ${VUS} VU, think time ${THINK_TIME} с`,
    `- Тривалість: ${(testSec / 60).toFixed(1)} хв`,
    `- Усього HTTP-запитів: ${total}`,
    `- Середня пропускна здатність: ${rps.toFixed(1)} запитів/с`,
    `- Частка помилок (http_req_failed): ${(failedRate * 100).toFixed(2)} %`,
    `- Перевірок пройдено / провалено: ${checks.passes} / ${checks.fails}`,
    ``,
    `| Операція | p50 | p95 | p99 | max |`,
    `|----------|-----|-----|-----|-----|`,
    trendRow('**Усі запити**', m.http_req_duration),
    trendRow('POST /songs', m['http_req_duration{name:POST_songs}']),
    trendRow('GET /songs', m['http_req_duration{name:GET_songs}']),
    trendRow('GET /songs/{id}', m['http_req_duration{name:GET_song}']),
    trendRow('GET /artists/{id}', m['http_req_duration{name:GET_artist}']),
    ``,
  ].join('\n');

  return {
    stdout: text,
    'loadtest/results/summary.md': text,
    'loadtest/results/summary.json': JSON.stringify(data, null, 2),
  };
}
