# InkScriptio Claude Desktop extension (developer notes)

A thin stdio MCP server, packed as a Claude Desktop extension (`.mcpb`). It
forwards the tools of an InkScriptio server (`/mcp`) and adds two local tools:
`upload_recording` (send a file from an allowed folder) and `get_job` (state of
that upload's transcription).

User documentation: `user_manual/docs/user/mcp.en.md` (Czech: `mcp.md`).

## Requirements

- Node.js 22.6 or newer for development (the tests run the TypeScript sources
  with type stripping). The built bundle runs on Node.js 20.3 or newer
  (`AbortSignal.any`).

## Commands

Run in `mcp/desktop`:

```bash
npm ci                 # install (dev tools only; the bundle has no runtime node_modules)
npx tsc --noEmit       # type check
npm test               # builds dist/, then runs node --test
npm run build          # esbuild -> dist/server.mjs (one file, version stamped in),
                       # dist/THIRD_PARTY_LICENSES.txt and dist/metafile.json
npm run pack           # build, stage build/bundle/, pack inkscriptio.mcpb
npm run validate       # validate the staged manifest with the mcpb CLI
npm run smoke          # copy the staged bundle out of the repo, start it, expect the local tools
```

The version comes from `APP_VERSION`, the repository `VERSION` file or
`git describe`, like the web app (`core/version.py`), mapped to semver by
`scripts/version.mjs` (`v0.7.0-3-gabc1234` becomes `0.7.1-dev.3+gabc1234`;
`0.0.0-dev` when nothing is known). `manifest.json` in this folder keeps
`0.0.0-dev`; the packed copy carries the real version.

The bundle holds five files: `manifest.json`, `dist/server.mjs`, `icon.png`
(from `static/favicon.png`), `LICENSE` and `THIRD_PARTY_LICENSES.txt`. The last
one holds the licence notices of every package esbuild bundled into
`dist/server.mjs`, collected from `node_modules` by the build's metafile
(`scripts/licenses.mjs`); the build fails when a bundled package has no licence
file, and `npm run pack` fails when the notices do not name every bundled
package. The entry point is `.mjs` because the
bundle has no `package.json`: Node 20 before 20.19 would read an ESM `.js` file
as CommonJS. `manifest.json` lists the two local tools; a test in
`test/server.test.ts` fails when they differ from what the server registers.

## Running by hand

```bash
INK_SERVER=https://inkscriptio.example \
INK_API_KEY=<your key> \
INK_UPLOAD_DIRS="$HOME/Downloads:$HOME/Desktop" \
node dist/server.mjs
```

Upload folders may also be given as arguments after the script path (this is
how Claude Desktop passes them); `INK_UPLOAD_DIRS` uses the platform path
delimiter (`:` on macOS and Linux, `;` on Windows). stdout carries only MCP
frames; diagnostics go to stderr.
