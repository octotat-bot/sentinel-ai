const hosted = process.env.NEXT_PUBLIC_SENTINEL_MODE === 'live';
if (hosted) {
  const api = new URL(process.env.NEXT_PUBLIC_SENTINEL_API);
  const local = ['localhost', '127.0.0.1'].includes(api.hostname);
  if (api.origin !== process.env.NEXT_PUBLIC_SENTINEL_API ||
      !(api.protocol === 'https:' || (local && api.protocol === 'http:'))) {
    throw Error('Set NEXT_PUBLIC_SENTINEL_API to the exact HTTPS Render origin.');
  }
}
module.exports = {
  ...(hosted && {output: 'export', trailingSlash: true}),
  turbopack: {root: __dirname},
  outputFileTracingRoot: __dirname,
};
