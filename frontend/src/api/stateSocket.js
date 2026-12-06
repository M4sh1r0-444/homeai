export function stateSocket() {
  const url = new URL('/ws/state', location.href);
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return new WebSocket(url);
}
