const { spawnSync } = require('node:child_process');
const { join, resolve } = require('node:path');
const { buildEnvironment } = require('../../packaging/build-env.cjs');
const { withMacSigning } = require('../../packaging/mac-signing.cjs');

const root = resolve(__dirname, '../..');
withMacSigning(buildEnvironment(), root, (env) => {
  const result = spawnSync(
    'uv',
    [
      'run',
      '--no-sync',
      'python',
      'packaging/package.py',
      'dist',
      ...process.argv.slice(2),
    ],
    { cwd: join(root, 'wordkeep-qt'), env, stdio: 'inherit' },
  );
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`Qt installer build failed (${result.signal ?? result.status}).`);
  }
}).catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
