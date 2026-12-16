// Entry point of the bundle (dist/server.mjs): src/server.ts holds the parts the
// tests drive in-process, this file only starts them on stdio.
import { main } from './server.ts';

main().catch(() => {
  process.stderr.write('inkscriptio-desktop: stopped after an internal error.\n');
  process.exit(1);
});
